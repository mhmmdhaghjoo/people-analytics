"""Tests for the cleaning step and the analysis helpers. No database needed: run with  python -m pytest"""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analysis import attrition, pay_gap
from pipeline.clean import clean_exports, read_export, validate

HEADER_EN = "EmployeeID,Gender,BirthYear,HireDate,Department,Site,JobLevel,ContractType,FTE,MonthlySalary\n"
HEADER_DE = "Personalnummer;Geschlecht;Geburtsjahr;Eintrittsdatum;Abteilung;Standort;Stufe;Vertragsart;FTE;Monatsgehalt\n"


@pytest.fixture
def exports(tmp_path: Path) -> Path:
    (tmp_path / "hr_export_2024-12.csv").write_text(
        HEADER_EN
        + "1,F,1990,2020-03-01, Logistics ,Plant,L2,Part-time,0.5,1850.00\n"
        + "2,M,1985,2018-01-15,i.t.,Headquarters,L3,Full-time,1.0,5100.00\n"
        + "2,M,1985,2018-01-15,i.t.,Headquarters,L3,Full-time,1.0,5100.00\n",
        encoding="utf-8")
    (tmp_path / "hr_export_2025-01.csv").write_text(
        HEADER_DE + "1;w;1990;01.03.2020;Logistics;Plant;L2;Teilzeit;0,5;1850,00\n", encoding="utf-8")
    return tmp_path


def test_both_formats_read_the_same(exports: Path):
    en, fmt_en = read_export(exports / "hr_export_2024-12.csv")
    de, fmt_de = read_export(exports / "hr_export_2025-01.csv")
    assert fmt_en.startswith("English") and fmt_de.startswith("German")
    assert list(en.columns) == list(de.columns)
    assert de.loc[0, "hire_date"] == pd.Timestamp("2020-03-01")
    assert de.loc[0, "fte"] == 0.5 and de.loc[0, "monthly_salary"] == 1850.0
    assert de.loc[0, "snapshot_date"] == pd.Timestamp("2025-01-31")


def test_cleaning_fixes_codes_names_and_duplicates(exports: Path):
    clean, log = clean_exports(exports)
    assert len(clean) == 3                                   # one duplicate dropped
    assert set(clean["department"]) == {"Logistics", "IT"}
    assert set(clean["gender"]) == {"F", "M"}                # "w" mapped to F
    assert set(clean["contract_type"]) == {"Part-time", "Full-time"}
    log_df = log.to_frame()
    assert log_df.query("check_name == 'duplicate rows removed'")["row_count"].sum() == 1
    assert log_df.query("check_name == 'department names fixed'")["row_count"].sum() == 3


def test_validate_flags_unknown_department(exports: Path):
    clean, _ = clean_exports(exports)
    assert validate(clean, pd.DataFrame({"department": ["Logistics", "IT"]})) == []
    assert validate(clean, pd.DataFrame({"department": ["Logistics"]}))


def test_unknown_gender_code_stops_the_load(tmp_path: Path):
    (tmp_path / "hr_export_2025-02.csv").write_text(
        HEADER_DE + "1;x;1990;01.03.2020;Logistics;Plant;L2;Teilzeit;0,5;1850,00\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown gender"):
        clean_exports(tmp_path)


def test_top_share_captured():
    y = np.array([1, 0, 0, 1, 0, 0, 0, 0, 0, 0])
    score = np.array([0.9, 0.8, 0.1, 0.2, 0.3, 0.1, 0.1, 0.1, 0.1, 0.1])
    assert attrition.top_share_captured(y, score, 0.2) == 0.5   # top 2 holds one of the two leavers


def test_pay_gap_recovers_a_known_gap():
    rng = np.random.default_rng(0)
    n = 4000
    df = pd.DataFrame({
        "employee_id": range(n), "gender": rng.choice(["F", "M"], n),
        "job_level": rng.choice(["L1", "L2", "L3"], n), "department": rng.choice(["A", "B"], n),
        "tenure_years": rng.uniform(0, 20, n), "age": rng.integers(20, 64, n),
    })
    base = df["job_level"].map({"L1": 3000, "L2": 3700, "L3": 4700})
    df["salary_fte"] = base * np.where(df["gender"] == "F", 0.95, 1.0) * rng.normal(1, 0.03, n)
    models = pay_gap.gap_models(pay_gap.prepare(df))
    adjusted = models.set_index("step").loc["4 Adjusted gap"]
    assert adjusted["ci_low"] < 0.05 < adjusted["ci_high"]
