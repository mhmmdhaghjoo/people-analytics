"""Compare the database with the results reported in the README and the notebook.

Run after the pipeline:  python -m pipeline.verify
"""
from __future__ import annotations

import sys

from pipeline import db

ROW_COUNTS = {
    "stg.hr_snapshot": 18961, "stg.leavers": 256, "stg.absence": 18961, "stg.departments": 8, "stg.load_log": 96,
    "core.dim_date": 24, "core.fact_headcount": 18961, "core.fact_exit": 256, "core.fact_absence": 18961,
    "mart.attrition_drivers": 17, "mart.attrition_model_metrics": 3, "mart.attrition_fairness": 8,
    "mart.attrition_risk": 808,
}
TURNOVER = {(2024, "turnover"): 0.181, (2024, "resignations"): 0.135, (2025, "turnover"): 0.143, (2025, "resignations"): 0.099}
AUC = {"Logistic regression": 0.6908, "Gradient boosting": 0.7417, "Baseline: department resignation rate": 0.6166}
TOP20 = {"Logistic regression": 0.3846, "Gradient boosting": 0.4308, "Baseline: department resignation rate": 0.2769}
PAY_GAP = {"1 Raw gap": 0.0480, "2 + job level": 0.0120, "3 + department": 0.0221, "4 Adjusted gap": 0.0187}


def main() -> int:
    results = []

    def compare(name: str, expected: float, actual: float) -> None:
        results.append((abs(float(actual) - expected) < 0.00005, name, expected, float(actual)))

    for table, expected in ROW_COUNTS.items():
        compare(f"rows in {table}", expected, db.query(f"SELECT COUNT(*) AS n FROM {table}")["n"].iloc[0])

    first_year = db.query("SELECT COUNT(*) AS n FROM core.fact_exit WHERE exit_reason = 'Voluntary' AND first_year_leaver = 1")
    compare("resignations in the first year", 63, first_year["n"].iloc[0])

    turnover = db.query("""
        SELECT year, CAST(SUM(leavers) / SUM(avg_headcount) AS decimal(6,3)) AS turnover,
               CAST(SUM(voluntary_leavers) / SUM(avg_headcount) AS decimal(6,3)) AS resignations
        FROM mart.v_turnover_year GROUP BY year""").set_index("year")
    for (year, column), expected in TURNOVER.items():
        compare(f"{column} rate {year}", expected, turnover.loc[year, column])

    metrics = db.query("SELECT model, auc, top20_capture FROM mart.attrition_model_metrics").set_index("model")
    for model in AUC:
        compare(f"AUC, {model}", AUC[model], metrics.loc[model, "auc"])
        compare(f"top 20 %, {model}", TOP20[model], metrics.loc[model, "top20_capture"])

    gaps = db.query("SELECT step, gap_pct, ci_low, ci_high FROM mart.pay_gap_models").set_index("step")
    for step, expected in PAY_GAP.items():
        compare(f"pay gap, {step}", expected, gaps.loc[step, "gap_pct"])
    compare("adjusted pay gap, lower bound", 0.0063, gaps.loc["4 Adjusted gap", "ci_low"])
    compare("adjusted pay gap, upper bound", 0.0308, gaps.loc["4 Adjusted gap", "ci_high"])

    for ok, name, expected, actual in results:
        print(f"{'ok  ' if ok else 'DIFF'} {name}: expected {expected}, got {actual}")
    differences = sum(not r[0] for r in results)
    print(f"{len(results) - differences} of {len(results)} results match")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
