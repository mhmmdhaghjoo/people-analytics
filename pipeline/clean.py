"""Extract and clean the monthly HR exports.

The HR system changed in January 2025, so the exports come in two formats:
  2024: comma-separated, English headers, ISO dates, M/F/D, Full-time/Part-time, decimal point
  2025: semicolon-separated, German headers, dd.mm.yyyy dates, m/w/d, Vollzeit/Teilzeit, decimal comma
Department names also carry stray spaces and spelling variants, and the July 2024 file was partly exported twice.
Every fix is counted in a log, which is loaded to the database next to the data.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

GERMAN_HEADERS = {
    "Personalnummer": "employee_id", "Geschlecht": "gender", "Geburtsjahr": "birth_year",
    "Eintrittsdatum": "hire_date", "Abteilung": "department", "Standort": "site", "Stufe": "job_level",
    "Vertragsart": "contract_type", "FTE": "fte", "Monatsgehalt": "monthly_salary",
}
ENGLISH_HEADERS = {
    "EmployeeID": "employee_id", "Gender": "gender", "BirthYear": "birth_year", "HireDate": "hire_date",
    "Department": "department", "Site": "site", "JobLevel": "job_level", "ContractType": "contract_type",
    "FTE": "fte", "MonthlySalary": "monthly_salary",
}
GENDER = {"m": "M", "M": "M", "w": "F", "F": "F", "d": "D", "D": "D"}
CONTRACT = {"Vollzeit": "Full-time", "Teilzeit": "Part-time", "Full-time": "Full-time", "Part-time": "Part-time"}
DEPARTMENT_FIXES = {"i.t.": "IT", "logistics": "Logistics"}


@dataclass
class QualityLog:
    rows: list[dict] = field(default_factory=list)

    def add(self, file: str, check: str, count: int) -> None:
        self.rows.append({"file": file, "check_name": check, "row_count": int(count)})

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=["file", "check_name", "row_count"])


def snapshot_date(path: Path) -> pd.Timestamp:
    m = re.search(r"hr_export_(\d{4})-(\d{2})\.csv$", path.name)
    if not m:
        raise ValueError(f"unexpected file name: {path.name}")
    return pd.Timestamp(int(m.group(1)), int(m.group(2)), 1) + pd.offsets.MonthEnd(0)


def read_export(path: Path) -> tuple[pd.DataFrame, str]:
    """Read one export in either format and return it with English column names and proper types."""
    first_line = path.open(encoding="utf-8").readline()
    if ";" in first_line:
        df = pd.read_csv(path, sep=";", decimal=",", dtype=str).rename(columns=GERMAN_HEADERS)
        df["hire_date"] = pd.to_datetime(df["hire_date"], format="%d.%m.%Y")
        fmt = "German (2025 system)"
        for c in ("fte", "monthly_salary"):
            df[c] = df[c].str.replace(",", ".", regex=False)
    else:
        df = pd.read_csv(path, dtype=str).rename(columns=ENGLISH_HEADERS)
        df["hire_date"] = pd.to_datetime(df["hire_date"], format="%Y-%m-%d")
        fmt = "English (2024 system)"
    missing = set(ENGLISH_HEADERS.values()) - set(df.columns)
    if missing:
        raise ValueError(f"{path.name}: missing columns {sorted(missing)}")
    df = df.astype({"employee_id": int, "birth_year": int, "fte": float, "monthly_salary": float})
    df["snapshot_date"] = snapshot_date(path)
    return df, fmt


def clean_exports(folder: Path) -> tuple[pd.DataFrame, QualityLog]:
    log = QualityLog()
    frames = []
    for path in sorted(folder.glob("hr_export_*.csv")):
        df, fmt = read_export(path)
        log.add(path.name, f"rows read ({fmt})", len(df))

        raw_dept = df["department"]
        df["department"] = raw_dept.str.strip()
        lower = df["department"].str.lower()
        df["department"] = lower.map(DEPARTMENT_FIXES).fillna(df["department"])
        log.add(path.name, "department names fixed", (df["department"] != raw_dept).sum())

        df["gender"] = df["gender"].map(GENDER)
        df["contract_type"] = df["contract_type"].map(CONTRACT)
        unmapped = df["gender"].isna().sum() + df["contract_type"].isna().sum()
        if unmapped:
            raise ValueError(f"{path.name}: {unmapped} unknown gender or contract codes")

        before = len(df)
        df = df.drop_duplicates(subset=["employee_id", "snapshot_date"])
        log.add(path.name, "duplicate rows removed", before - len(df))
        log.add(path.name, "rows kept", len(df))
        frames.append(df)

    clean = pd.concat(frames, ignore_index=True)
    clean = clean[["snapshot_date", "employee_id", "gender", "birth_year", "hire_date", "department", "site",
                   "job_level", "contract_type", "fte", "monthly_salary"]]
    return clean, log


def validate(clean: pd.DataFrame, departments: pd.DataFrame) -> list[str]:
    """Rules the cleaned data must meet before it is loaded. Returns a list of problems (empty = fine)."""
    problems = []
    unknown = set(clean["department"]) - set(departments["department"])
    if unknown:
        problems.append(f"departments not in the reference list: {sorted(unknown)}")
    if not clean["fte"].between(0.1, 1.0).all():
        problems.append("FTE outside 0.1-1.0")
    if (clean["monthly_salary"] <= 0).any():
        problems.append("non-positive salary")
    if (clean["hire_date"] > clean["snapshot_date"]).any():
        problems.append("hire date after the export date")
    if clean.duplicated(["employee_id", "snapshot_date"]).any():
        problems.append("duplicate employee in one month")
    return problems
