"""Gender pay gap on the last export date: raw and adjusted.

Pay is full-time-equivalent monthly base pay (salary / FTE), so part-time work does not count as a pay gap.
OLS on log pay, adding controls step by step. The gap is 1 - exp(coefficient for women), i.e. how much less
women earn than men in percent, holding the listed controls equal. People with gender "D" are left out of the
regression: there are too few for an estimate, and grouping them with either category would be wrong.

The adjusted gap is not proof of discrimination, and the raw gap is not "explained away" by the controls:
if women are promoted less often, controlling for job level hides that part. Both numbers are reported.

Results go to mart.pay_gap_models and mart.pay_gap_by_level.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

STEPS = [
    ("1 Raw gap", "no controls", ""),
    ("2 + job level", "job level", " + C(job_level)"),
    ("3 + department", "job level, department", " + C(job_level) + C(department)"),
    ("4 Adjusted gap", "job level, department, tenure, age",
     " + C(job_level) + C(department) + tenure_years + I(tenure_years**2) + age"),
]

SQL = """
SELECT h.employee_id, e.gender, h.department, h.job_level, h.salary_fte, h.tenure_years, h.age
FROM core.fact_headcount h
JOIN core.dim_employee e ON e.employee_id = h.employee_id
WHERE h.month_end = (SELECT max(month_end) FROM core.dim_date)
"""


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    df = df[df["gender"].isin(["F", "M"])].copy()
    df["salary_fte"] = df["salary_fte"].astype(float)
    df["tenure_years"] = df["tenure_years"].astype(float)
    df["log_pay"] = np.log(df["salary_fte"])
    df["female"] = (df["gender"] == "F").astype(int)
    return df


def gap_models(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for step, controls, terms in STEPS:
        fit = smf.ols("log_pay ~ female" + terms, df).fit(cov_type="HC3")
        b, (lo, hi) = fit.params["female"], fit.conf_int().loc["female"]
        rows.append({"step": step, "controls": controls, "employees": int(fit.nobs),
                     "gap_pct": 1 - np.exp(b), "ci_low": 1 - np.exp(hi), "ci_high": 1 - np.exp(lo),
                     "p_value": fit.pvalues["female"], "r_squared": fit.rsquared})
    return pd.DataFrame(rows).round(4)


def by_level(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(["job_level", "gender"])["salary_fte"].agg(["size", "median"]).unstack("gender")
    out = pd.DataFrame({
        "job_level": g.index,
        "women": g[("size", "F")].fillna(0).astype(int).values,
        "men": g[("size", "M")].fillna(0).astype(int).values,
        "median_pay_women": g[("median", "F")].values,
        "median_pay_men": g[("median", "M")].values,
    })
    out["share_women"] = out["women"] / (out["women"] + out["men"])
    out["median_gap_pct"] = 1 - out["median_pay_women"] / out["median_pay_men"]
    return out.round(4)


def run() -> dict:
    from pipeline import db

    df = prepare(db.query(SQL))
    models_, levels = gap_models(df), by_level(df)
    eng = db.engine()
    models_.to_sql("pay_gap_models", eng, schema="mart", if_exists="replace", index=False)
    levels.to_sql("pay_gap_by_level", eng, schema="mart", if_exists="replace", index=False)
    print(f"    mart.pay_gap_models: {len(models_)} rows, mart.pay_gap_by_level: {len(levels)} rows")
    print(models_[["step", "gap_pct", "ci_low", "ci_high"]].to_string(index=False))
    return {"models": models_, "by_level": levels}
