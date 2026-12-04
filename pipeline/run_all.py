"""Run the whole pipeline: clean files -> PostgreSQL staging -> star schema -> checks -> analysis tables.

From the repository root:  python -m pipeline.run_all
"""
from __future__ import annotations

import sys
import time

import pandas as pd

from pipeline import db
from pipeline.clean import clean_exports, validate

ROOT = db.ROOT
SQL = ROOT / "sql"
DATA = ROOT / "data"


def step(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> int:
    step("cleaning the monthly exports")
    snapshots, log = clean_exports(DATA / "source")
    departments = pd.read_csv(DATA / "ref" / "departments.csv").rename(
        columns={"Department": "department", "Division": "division", "CostCentre": "cost_centre"})
    problems = validate(snapshots, departments)
    if problems:
        print("Validation failed:\n  " + "\n  ".join(problems))
        return 1
    leavers = pd.read_csv(DATA / "source" / "leavers.csv", parse_dates=["ExitDate"]).rename(columns={
        "EmployeeID": "employee_id", "ExitDate": "exit_date", "ExitReason": "exit_reason", "Department": "department"})
    absence = pd.read_csv(DATA / "source" / "absence.csv").rename(columns={
        "EmployeeID": "employee_id", "Month": "month", "SickDays": "sick_days", "PlannedDays": "planned_days"})

    with db.connect() as conn:
        step("creating schemas (sql/01_schema.sql)")
        db.run_sql_file(conn, SQL / "01_schema.sql")
        step("loading staging tables")
        for table, df in [("stg.hr_snapshot", snapshots), ("stg.leavers", leavers), ("stg.absence", absence),
                          ("stg.departments", departments), ("stg.load_log", log.to_frame())]:
            print(f"    {table}: {db.copy_frame(conn, table, df):,} rows")
        for f in ("02_core.sql", "03_marts.sql"):
            step(f"running sql/{f}")
            db.run_sql_file(conn, SQL / f)
        step("data-quality checks (sql/04_checks.sql)")
        checks = db.fetch(conn, (SQL / "04_checks.sql").read_text(encoding="utf-8"))
        print(checks.to_string(index=False))
        if (checks["status"] != "ok").any():
            print("At least one check failed; stopping before the analysis.")
            return 1

    step("attrition model and pay-gap analysis")
    from analysis import attrition, pay_gap  # imported here so the load works without the analysis libraries

    attrition.run()
    pay_gap.run()
    step("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
