"""Synthetic HR data for a fictional manufacturing company (about 800 employees, two sites).

Writes, from the repository root:  python data/generate_data.py
  data/source/hr_export_YYYY-MM.csv   one month-end headcount export per month, Jan 2024 - Dec 2025
  data/source/leavers.csv             every exit with date and reason
  data/source/absence.csv             sick days and planned working days per employee and month
  data/ref/departments.csv            department reference (division, cost centre)

Nothing here is real: no real company, no real people, no names. The patterns below are built in on purpose,
so the workbook has something to find (the README lists them):
  - logistics and production lose many people in their first year; IT loses experienced people to the market
  - sick days peak in January-February and are higher in shift work
  - production has the oldest workforce (retirement wave ahead)
  - women are fewer at higher job levels and more often part-time, so the unadjusted pay gap is much larger
    than the gap within the same job level

The exports are deliberately inconsistent, like real exports after a system change:
  - 2024 files: comma-separated, English headers, ISO dates, M/F/D, decimal point
  - 2025 files: semicolon-separated, German headers, dd.mm.yyyy dates, m/w/d, decimal comma
  - stray spaces and spelling variants in department names; the July 2024 file was exported twice
"""
from __future__ import annotations

import calendar
from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
ROOT = Path(__file__).resolve().parent
SRC, REF = ROOT / "source", ROOT / "ref"

DEPARTMENTS = pd.DataFrame([
    # name, division, cost centre, start headcount, share female, shift work, monthly voluntary exit base, growth per year
    ("Production",            "Operations", "CC-110", 300, 0.18, True,  0.0090, 0.00),
    ("Logistics",             "Operations", "CC-120", 120, 0.22, True,  0.0120, 0.02),
    ("Quality",               "Operations", "CC-130",  55, 0.40, False, 0.0050, 0.00),
    ("Engineering",           "Technology", "CC-210", 110, 0.20, False, 0.0055, 0.05),
    ("IT",                    "Technology", "CC-220",  45, 0.25, False, 0.0110, 0.08),
    ("Sales",                 "Commercial", "CC-310",  70, 0.45, False, 0.0080, 0.03),
    ("Finance & Controlling", "Corporate",  "CC-410",  40, 0.60, False, 0.0050, 0.00),
    ("HR & Administration",   "Corporate",  "CC-420",  35, 0.75, False, 0.0050, 0.00),
], columns=["department", "division", "cost_centre", "start_hc", "female_share", "shift", "vol_exit", "growth"])

SITE = {"Production": "Plant", "Logistics": "Plant", "Quality": "Plant"}  # others: mostly headquarters
LEVEL_PAY = {1: 3000, 2: 3700, 3: 4700, 4: 6100, 5: 8300}
DEPT_PAY = {"Production": 0.96, "Logistics": 0.93, "Quality": 1.0, "Engineering": 1.07, "IT": 1.09,
            "Sales": 1.03, "Finance & Controlling": 1.02, "HR & Administration": 0.97}
MONTHS = pd.date_range("2024-01-31", "2025-12-31", freq="ME")

next_id = 10001


def new_employee(dept: pd.Series, hire_date: pd.Timestamp, experienced: bool) -> dict:
    global next_id
    female = rng.random() < dept.female_share
    gender = "F" if female else "M"
    if rng.random() < 0.006:
        gender = "D"
    level_p = np.array([0.30, 0.35, 0.22, 0.10, 0.03]) if experienced else np.array([0.45, 0.35, 0.15, 0.05, 0.0])
    if dept.department in ("Engineering", "IT", "Finance & Controlling"):
        level_p = np.array([0.08, 0.30, 0.37, 0.18, 0.07]) if experienced else np.array([0.15, 0.45, 0.30, 0.10, 0.0])
    if female:  # fewer women promoted to the upper levels
        level_p = level_p * np.array([1.15, 1.1, 0.95, 0.7, 0.5])
    level = int(rng.choice([1, 2, 3, 4, 5], p=level_p / level_p.sum()))
    age_at_hire = rng.integers(19, 30) if not experienced else rng.integers(24, 58)
    if dept.department == "Production" and experienced:
        age_at_hire = rng.integers(28, 62)
    part_time = rng.random() < (0.32 if female else 0.05)
    fte = float(rng.choice([0.5, 0.6, 0.75, 0.8])) if part_time else 1.0
    pay = LEVEL_PAY[level] * DEPT_PAY[dept.department] * rng.normal(1, 0.06) * (0.98 if female else 1.0)
    emp = {
        "EmployeeID": next_id, "Gender": gender, "BirthYear": int(hire_date.year - age_at_hire),
        "HireDate": hire_date, "Department": dept.department,
        "Site": SITE.get(dept.department, "Headquarters" if rng.random() < 0.9 else "Plant"),
        "JobLevel": f"L{level}", "ContractType": "Part-time" if part_time else "Full-time",
        "FTE": fte, "SalaryFT": round(pay, 0),
    }
    next_id += 1
    return emp


def month_end(d: pd.Timestamp) -> pd.Timestamp:
    return d + pd.offsets.MonthEnd(0)


# ---------- starting workforce on 1 Jan 2024 with realistic tenure ----------
staff = []
for _, d in DEPARTMENTS.iterrows():
    for _ in range(d.start_hc):
        years_back = rng.exponential(7.0)
        hire = pd.Timestamp("2024-01-01") - pd.Timedelta(days=int(min(years_back, 35) * 365))
        e = new_employee(d, hire, experienced=rng.random() < 0.6)
        e["BirthYear"] = min(e["BirthYear"], 2005)
        if 2024 - e["BirthYear"] > 64:                                 # keep everyone of working age
            e["BirthYear"] = int(2024 - rng.integers(40, 64))
        if 2024 - e["BirthYear"] - (2024 - hire.year) < 16:            # nobody hired before age 16
            e["BirthYear"] = int(hire.year - rng.integers(18, 30))
        if d.department == "Production" and rng.random() < 0.30:   # older core team in production
            e["BirthYear"] = int(rng.integers(1960, 1970))
        staff.append(e)
active = pd.DataFrame(staff)

exports, leavers, absence = [], [], []
for me in MONTHS:
    year, month = me.year, me.month
    # ---------- exits during the month ----------
    tenure_m = (me - active["HireDate"]).dt.days / 30.4
    age = year - active["BirthYear"]
    dept = active["Department"].map(DEPARTMENTS.set_index("department")["vol_exit"])
    p_vol = dept * np.where(tenure_m < 12, 2.6, 1.0) * np.where(age > 55, 0.4, 1.0)
    p_vol = p_vol * np.where((active["Department"] == "IT") & (tenure_m.between(24, 96)), 1.8, 1.0)
    p_inv = np.full(len(active), 0.0015)
    p_ret = np.where(age >= 64, 0.09, np.where(age >= 62, 0.02, 0.0))
    u = rng.random(len(active))
    reason = np.select([u < p_ret, u < p_ret + p_vol, u < p_ret + p_vol + p_inv],
                       ["Retirement", "Voluntary", "Involuntary"], default="")
    fixed_end = (tenure_m.between(11.5, 12.5)) & (rng.random(len(active)) < 0.03)
    reason = np.where((reason == "") & fixed_end, "End of fixed-term contract", reason)
    leaving = active[reason != ""].copy()
    if len(leaving):
        days = rng.integers(1, calendar.monthrange(year, month)[1] + 1, len(leaving))
        leaving["ExitDate"] = [pd.Timestamp(year, month, int(dd)) for dd in days]
        leaving["ExitReason"] = reason[reason != ""]
        leavers.append(leaving[["EmployeeID", "ExitDate", "ExitReason", "Department"]])
    active = active[reason == ""]

    # ---------- hires: replace leavers, plus growth ----------
    hires = []
    for _, d in DEPARTMENTS.iterrows():
        current = (active["Department"] == d.department).sum()
        target = d.start_hc * (1 + d.growth) ** ((me - MONTHS[0]).days / 365)
        gap = max(0, int(round(target - current + rng.normal(0, 1.2))))
        for _ in range(gap):
            day = int(rng.integers(1, calendar.monthrange(year, month)[1] + 1))
            hires.append(new_employee(d, pd.Timestamp(year, month, day), experienced=rng.random() < 0.45))
    if hires:
        active = pd.concat([active, pd.DataFrame(hires)], ignore_index=True)

    # ---------- yearly pay rise in April, promotions now and then ----------
    if month == 4:
        active["SalaryFT"] = (active["SalaryFT"] * rng.normal(1.035, 0.01, len(active))).round(0)
    promote = rng.random(len(active)) < np.where(active["Gender"] == "F", 0.0035, 0.0055)
    lv = active["JobLevel"].str[1].astype(int)
    can = promote & (lv < 5)
    active.loc[can, "JobLevel"] = "L" + (lv[can] + 1).astype(str)
    active.loc[can, "SalaryFT"] = (active.loc[can, "SalaryFT"] * 1.12).round(0)

    # ---------- month-end export ----------
    snap = active.copy()
    snap["MonthlySalary"] = (snap["SalaryFT"] * snap["FTE"]).round(2)
    exports.append((me, snap))

    # ---------- absence ----------
    workdays = int(np.busday_count(me.replace(day=1).date(), (me + pd.Timedelta(days=1)).date()))
    season = {1: 1.55, 2: 1.45, 3: 1.15, 4: 0.95, 5: 0.85, 6: 0.8, 7: 0.75, 8: 0.7, 9: 0.9, 10: 1.05, 11: 1.2, 12: 1.25}[month]
    shift = active["Department"].map(DEPARTMENTS.set_index("department")["shift"]).astype(float)
    hire_month = active["HireDate"].dt.to_period("M") == me.to_period("M")
    planned = np.round(workdays * active["FTE"] * np.where(hire_month, 0.5, 1.0)).astype(int)
    lam = 0.95 * season * (1 + 0.45 * shift) * planned / 21
    sick = rng.poisson(lam)
    long_term = rng.random(len(active)) < 0.004
    sick = np.where(long_term, planned, np.minimum(sick, planned))
    absence.append(pd.DataFrame({"EmployeeID": active["EmployeeID"].values, "Month": me.strftime("%Y-%m"),
                                 "SickDays": sick, "PlannedDays": planned}))

# ---------- write files ----------
SRC.mkdir(parents=True, exist_ok=True)
REF.mkdir(parents=True, exist_ok=True)
for f in SRC.glob("*.csv"):
    f.unlink()

EN_COLS = ["EmployeeID", "Gender", "BirthYear", "HireDate", "Department", "Site", "JobLevel", "ContractType", "FTE", "MonthlySalary"]
DE_COLS = ["Personalnummer", "Geschlecht", "Geburtsjahr", "Eintrittsdatum", "Abteilung", "Standort", "Stufe", "Vertragsart", "FTE", "Monatsgehalt"]
for me, snap in exports:
    out = snap[EN_COLS].copy()
    messy = rng.random(len(out))
    out.loc[messy < 0.03, "Department"] = out.loc[messy < 0.03, "Department"] + " "            # trailing space
    out.loc[(messy > 0.97) & (out["Department"] == "IT"), "Department"] = "I.T."              # spelling variant
    out.loc[(messy > 0.98) & (out["Department"] == "Logistics"), "Department"] = "logistics"  # case variant
    name = SRC / f"hr_export_{me:%Y-%m}.csv"
    if me.year == 2024:
        out["HireDate"] = out["HireDate"].dt.strftime("%Y-%m-%d")
        if me.month == 7:
            out = pd.concat([out, out.sample(frac=0.04, random_state=7)])                    # exported twice in part
        out.to_csv(name, index=False, encoding="utf-8")
    else:
        out["HireDate"] = out["HireDate"].dt.strftime("%d.%m.%Y")
        out["Gender"] = out["Gender"].map({"M": "m", "F": "w", "D": "d"})
        out["ContractType"] = out["ContractType"].map({"Full-time": "Vollzeit", "Part-time": "Teilzeit"})
        out.columns = DE_COLS
        out.to_csv(name, index=False, sep=";", decimal=",", encoding="utf-8")

lv = pd.concat(leavers, ignore_index=True)
lv["ExitDate"] = lv["ExitDate"].dt.strftime("%Y-%m-%d")
lv.to_csv(SRC / "leavers.csv", index=False)
pd.concat(absence, ignore_index=True).to_csv(SRC / "absence.csv", index=False)
DEPARTMENTS[["department", "division", "cost_centre"]].rename(
    columns={"department": "Department", "division": "Division", "cost_centre": "CostCentre"}).to_csv(REF / "departments.csv", index=False)

print(f"{len(MONTHS)} monthly exports, {len(lv)} leavers, final headcount {len(active)}")
