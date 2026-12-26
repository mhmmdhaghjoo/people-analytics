"""Who is likely to resign in the next 12 months?

Features come from the SQL function mart.attrition_features(cutoff), which returns what was known on a cutoff
date and whether the person resigned in the 12 months after it. Four quarterly cutoffs in 2024 have a complete
12-month outcome window (the exports end in December 2025).

1. Drivers: logistic regression (statsmodels) on all four cutoffs, standard errors clustered by employee because
   the same person appears up to four times. Reported as odds ratios with 95 % intervals.
2. Honest test: train on the first three cutoffs, test on the last one (later in time; its 12-month outcome window still overlaps the last training cutoff by nine months).
   Logistic regression vs gradient boosting.
3. Fairness: the scoring model does not use gender or age. On the test cutoff we compare predicted with actual
   resignation rates by gender and age band, to see whether the model systematically over- or under-rates a group.
4. Scoring: the model with the better test AUC is refit on all four cutoffs and scores everyone employed on the
   last export date. Top 10 % = High, next 20 % = Medium.

Results go to mart.attrition_drivers, mart.attrition_model_metrics, mart.attrition_fairness and mart.attrition_risk.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sqlalchemy import text

TRAIN_CUTOFFS = ["2024-03-31", "2024-06-30", "2024-09-30"]
TEST_CUTOFF = "2024-12-31"
CATEGORICAL = ["department", "job_level", "contract_type"]
NUMERIC = ["first_year", "log_tenure", "compa_ratio", "sick_rate_12m"]

DRIVER_LABELS = {
    "first_year": "In the first year of employment",
    "log_tenure": "Tenure (per doubling of years + 1)",
    "age_55_plus": "Aged over 55",
    "compa_ratio": "Pay vs level median (+0.1)",
    "sick_rate_12m": "Sick-day rate, last 12 months (+10 points)",
    "part_time": "Part-time contract",
}


def load_features(cutoffs: list[str]) -> pd.DataFrame:
    from pipeline import db

    sql = text("SELECT * FROM mart.attrition_features(CAST(:cutoff AS date)) ORDER BY employee_id")
    with db.engine().connect() as conn:
        frames = [pd.read_sql_query(sql, conn, params={"cutoff": c}).assign(cutoff=pd.Timestamp(c)) for c in cutoffs]
    return prepare(pd.concat(frames, ignore_index=True))


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in ["tenure_years", "fte", "compa_ratio", "sick_rate_12m"]:
        df[col] = df[col].astype(float)
    df["first_year"] = (df["tenure_years"] < 1).astype(int)
    df["log_tenure"] = np.log1p(df["tenure_years"])
    df["age_55_plus"] = (df["age"] > 55).astype(int)
    df["part_time"] = (df["contract_type"] == "Part-time").astype(int)
    df["age_band"] = pd.cut(df["age"], [0, 29, 39, 49, 55, 99], labels=["under 30", "30-39", "40-49", "50-55", "over 55"])
    return df


def drivers(df: pd.DataFrame) -> pd.DataFrame:
    """Odds ratios from a logit with employee-clustered standard errors."""
    d = df.assign(compa_ratio=df["compa_ratio"] * 10, sick_rate_12m=df["sick_rate_12m"] * 10)  # per +0.1 / +10 points
    formula = ('resigned_next_12m ~ C(department, Treatment("Production")) + C(job_level, Treatment("L1"))'
               " + part_time + first_year + log_tenure + age_55_plus + compa_ratio + sick_rate_12m")
    fit = smf.logit(formula, d).fit(disp=0, cov_type="cluster", cov_kwds={"groups": d["employee_id"]})
    ci = fit.conf_int()
    out = pd.DataFrame({"term": fit.params.index, "odds_ratio": np.exp(fit.params.values),
                        "ci_low": np.exp(ci[0].values), "ci_high": np.exp(ci[1].values), "p_value": fit.pvalues.values})
    out = out[out["term"] != "Intercept"].copy()

    def label(t: str) -> tuple[str, str]:
        if t.startswith("C(department"):
            return "Department (vs Production)", t.split("[T.")[1].rstrip("]")
        if t.startswith("C(job_level"):
            return "Job level (vs L1)", t.split("[T.")[1].rstrip("]")
        return "Employee", DRIVER_LABELS.get(t, t)

    out[["driver_group", "driver"]] = [label(t) for t in out["term"]]
    out["significant"] = out["p_value"] < 0.05
    return out[["driver_group", "driver", "odds_ratio", "ci_low", "ci_high", "p_value", "significant"]].round(4)


def models() -> dict:
    pre = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL),
        ("num", StandardScaler(), NUMERIC),
    ])
    return {
        "Logistic regression": make_pipeline(pre, LogisticRegression(max_iter=2000, C=0.5)),
        "Gradient boosting": make_pipeline(pre, HistGradientBoostingClassifier(
            max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=40, random_state=42)),
    }


def top_share_captured(y: np.ndarray, score: np.ndarray, share: float = 0.2) -> float:
    """Share of actual resignations found in the top `share` of scores."""
    n = int(round(len(score) * share))
    top = np.argsort(-score, kind="stable")[:n]
    return float(np.asarray(y)[top].sum() / max(np.asarray(y).sum(), 1))


def evaluate(train: pd.DataFrame, test: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    X = CATEGORICAL + NUMERIC
    rows, fitted = [], {}
    for name, model in models().items():
        model.fit(train[X], train["resigned_next_12m"])
        p = model.predict_proba(test[X])[:, 1]
        fitted[name] = (model, p)
        rows.append({"model": name, "train_cutoffs": ", ".join(TRAIN_CUTOFFS), "test_cutoff": TEST_CUTOFF,
                     "test_employees": len(test), "test_resignations": int(test["resigned_next_12m"].sum()),
                     "auc": roc_auc_score(test["resigned_next_12m"], p),
                     "top20_capture": top_share_captured(test["resigned_next_12m"].values, p)})
    rows.append({"model": "Baseline: department resignation rate", "train_cutoffs": ", ".join(TRAIN_CUTOFFS),
                 "test_cutoff": TEST_CUTOFF, "test_employees": len(test),
                 "test_resignations": int(test["resigned_next_12m"].sum()),
                 **_baseline(train, test)})
    return pd.DataFrame(rows).round(4), fitted


def _baseline(train: pd.DataFrame, test: pd.DataFrame) -> dict:
    rate = train.groupby("department")["resigned_next_12m"].mean()
    p = test["department"].map(rate).fillna(train["resigned_next_12m"].mean()).values
    return {"auc": roc_auc_score(test["resigned_next_12m"], p),
            "top20_capture": top_share_captured(test["resigned_next_12m"].values, p)}


def fairness(test: pd.DataFrame, p: np.ndarray) -> pd.DataFrame:
    t = test.assign(predicted=p)
    out = []
    for col, label in [("gender", "Gender"), ("age_band", "Age band")]:
        g = t.groupby(col, observed=True).agg(employees=("employee_id", "size"),
                                              actual_rate=("resigned_next_12m", "mean"),
                                              predicted_rate=("predicted", "mean")).reset_index()
        g = g.rename(columns={col: "group_value"}).assign(group_type=label)
        out.append(g)
    out = pd.concat(out, ignore_index=True)
    out["group_value"] = out["group_value"].astype(str)
    out["note"] = np.where(out["employees"] < 30, "fewer than 30 people: not interpreted", "")
    return out[["group_type", "group_value", "employees", "actual_rate", "predicted_rate", "note"]].round(4)


def best_model(metrics: pd.DataFrame) -> str:
    candidates = metrics[metrics["model"].isin(models().keys())]
    return candidates.sort_values("auc", ascending=False)["model"].iloc[0]


def score(train: pd.DataFrame, current: pd.DataFrame, model_name: str) -> pd.DataFrame:
    model = models()[model_name]
    model.fit(train[CATEGORICAL + NUMERIC], train["resigned_next_12m"])
    cur = current.assign(risk_score=model.predict_proba(current[CATEGORICAL + NUMERIC])[:, 1])
    rank = cur["risk_score"].rank(ascending=False, method="first") / len(cur)
    cur["risk_band"] = np.select([rank <= 0.10, rank <= 0.30], ["High", "Medium"], default="Low")
    cur["scored_on"] = cur["cutoff"].dt.date
    cur["model"] = model_name
    return cur[["employee_id", "department", "job_level", "contract_type", "tenure_years", "risk_score",
                "risk_band", "scored_on", "model"]].round({"risk_score": 4, "tenure_years": 2})


def run() -> dict:
    from pipeline import db

    labelled = load_features(TRAIN_CUTOFFS + [TEST_CUTOFF])
    current_date = db.query("SELECT CONVERT(char(10), MAX(month_end), 23) AS d FROM core.dim_date")["d"].iloc[0]
    current = load_features([current_date])

    drv = drivers(labelled)
    train, test = labelled[labelled["cutoff"] < TEST_CUTOFF], labelled[labelled["cutoff"] == TEST_CUTOFF]
    metrics, fitted = evaluate(train, test)
    chosen = best_model(metrics)
    metrics["used_for_scoring"] = metrics["model"] == chosen
    fair = fairness(test, fitted[chosen][1])
    risk = score(labelled, current, chosen)

    eng = db.engine()
    for name, frame in [("attrition_drivers", drv), ("attrition_model_metrics", metrics),
                        ("attrition_fairness", fair), ("attrition_risk", risk)]:
        frame.to_sql(name, eng, schema="mart", if_exists="replace", index=False)
        print(f"    mart.{name}: {len(frame):,} rows")
    print(metrics[["model", "auc", "top20_capture"]].to_string(index=False))
    return {"drivers": drv, "metrics": metrics, "fairness": fair, "risk": risk}
