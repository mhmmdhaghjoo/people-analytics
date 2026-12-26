# People analytics: Python, SQL and Power BI

**English** · [Deutsch](README.de.md) · [![tests](https://github.com/mhmmdhaghjoo/people-analytics/actions/workflows/tests.yml/badge.svg)](https://github.com/mhmmdhaghjoo/people-analytics/actions/workflows/tests.yml)

> Case study: [mhmmdhaghjoo.github.io/people-analytics](https://mhmmdhaghjoo.github.io/people-analytics/) · Author: [Mohammad Haghjoo](https://www.linkedin.com/in/mhmmdhaghjoo/) on LinkedIn

An HR reporting pipeline for a fictional manufacturer with about 800 employees, built the way it would run in
a company:

1. **Python** cleans 24 monthly HR exports that come in two formats, because the HR system changed in January 2025.
2. **SQL Server** (T-SQL) holds a star schema. Eight data-quality checks must pass before anything is reported.
3. **Python** reads from the database, runs a resignation-risk model and a gender pay-gap analysis, and writes the results back.
4. **Power BI** reports on all of it: five pages for HR and managers.

**Tools:** Python (pandas, statsmodels, scikit-learn, matplotlib, seaborn, pymssql, SQLAlchemy, pytest) · SQL Server 2022 (T-SQL) · Power BI (DAX, PBIP)

![Power BI overview page](reports/powerbi/1_overview.jpg)

## Key findings
| Question | Finding |
|---|---|
| How many people leave? | **Turnover fell from 18.1 % in 2024 to 14.3 % in 2025.** Resignations fell from 13.5 % to 9.9 % of average headcount. |
| Where? | **IT lost 35 % of its average headcount to resignations in 2024**; the rate halved in 2025. Logistics stays high in both years (18 % and 15 %). |
| When? | **A third of resignations (63 of 185) happen in the first year.** That points to hiring and onboarding, the cheapest place to act. |
| Absence? | **6.3 % of planned days overall, 7.1 % in shift work** vs about 5 % elsewhere. January is about twice August, so the plant needs winter cover, not a flat buffer. |
| Can we see resignations coming? | **Partly.** On a later date than it was trained on, the model has an AUC of 0.74. The 20 % it rates highest include 43 % of the people who resigned, against 28 % for a department average. |
| Is the model fair? | **Not to everyone.** It leaves age out, and so rates people over 55 about four times too high (8.7 % predicted, 2.4 % actual). This is shown in the report, not hidden. |
| Gender pay gap? | **4.8 % raw, 1.9 % adjusted** (95 % interval 0.6-3.1 %) for the same job level, department, tenure and age. Most of the raw gap comes from fewer women at the top levels: 29 % of L1, 12 % of L5. |

The data is synthetic, so the numbers describe this fictional company only. What the project shows is the method.

## How it works
```
data/source/*.csv ──► pipeline/clean.py ──► stg.* ──► sql/02_core.sql ──► core.* (star schema)
  24 monthly exports    detect format,                  dim_date, dim_department, dim_employee,
  2 formats             fix codes and names,            fact_headcount, fact_hire, fact_exit, fact_absence
  + leavers, absence    log every fix                          │
                                                               ▼
                                     sql/04_checks.sql: 8 checks, the run stops if one fails
                                                               │
                         analysis/attrition.py, analysis/pay_gap.py ──► mart.* ──► Power BI
```

One command runs it all: `python -m pipeline.run_all` (about 5 seconds).

### What the cleaning step handles
| Problem in the exports | Fix |
|---|---|
| 2024: comma, English headers, ISO dates. 2025: semicolon, German headers, `dd.mm.yyyy`, decimal comma | The format is detected per file and mapped to one schema |
| Gender `m/w/d` vs `M/F/D`, contract `Vollzeit/Teilzeit` vs `Full-time/Part-time` | Mapped. An unknown code stops the load instead of becoming blank |
| 659 department names with stray spaces, `i.t.`, lower case | Trimmed and mapped to the reference list |
| July 2024 exported partly twice (31 rows) | Removed |

Every fix is counted in `stg.load_log`, so the numbers can be checked in SQL.

### Data-quality checks
`sql/04_checks.sql` runs after every load. The most useful check compares stock and flow: the headcount at
the end of each month must equal last month's headcount plus hires minus leavers, for every month. Another check
compares the number of leavers in the exit table with the source file. It caught a real bug while I was
building this: nine people who left in January 2024, before the first export, were silently dropped by an inner
join. They are now kept and counted.

## The analysis
The full write-up, with all tables and charts, is in
[notebooks/01_people_analytics.ipynb](notebooks/01_people_analytics.ipynb). It is saved with its outputs, so
GitHub shows everything without running it.

**Resignation risk** ([analysis/attrition.py](analysis/attrition.py))
- Features come from a SQL function, `mart.attrition_features(cutoff)`. It returns only what was known on the cutoff date, plus whether the person resigned in the next 12 months.
- The model is trained on three quarter-end dates in 2024 and tested on 31 Dec 2024, which is later in time. A random split would put the same person on both sides. The time split is not fully independent either: the 12-month outcome windows of the last training date and the test date overlap by nine months, and the better model was chosen on this test, so the AUC of 0.74 is an upper estimate.
- Logistic regression is compared with gradient boosting and with a department-average baseline. The model with the better test AUC scores current employees.
- Drivers come from a logit with standard errors clustered by employee. Only one effect is clear: people over 55 resign less. The notebook says plainly that about 100 resignations a year are too few to pin down the rest.
- Gender and age are not used for scoring, and the model is checked against both. Leaving age out makes it wrong for older employees; the notebook explains why this is a decision for HR and the works council, not for the analyst alone.

| Fairness check | Model test on a later date |
|---|---|
| ![Fairness](reports/figures/attrition_fairness.png) | ![Gains](reports/figures/attrition_gains.png) |

**Pay gap** ([analysis/pay_gap.py](analysis/pay_gap.py)): OLS on log pay per full-time equivalent, adding
controls step by step, with robust standard errors. Both the raw and the adjusted gap are reported, because
controlling for job level also hides any difference in promotions.

![Pay gap](reports/figures/pay_gap.png)

## Power BI report
`powerbi/people-analytics.pbip` is a Power BI project (PBIP): the model and every page are plain text files,
so changes show up in Git. The model imports the core tables and the mart tables from SQL Server, with 24 DAX
measures. For example, headcount is taken at the last month of any selection, and turnover is annualised so
that a single year and the full two years can be compared.

| Page | Content |
|---|---|
| Overview | Headcount, turnover, absence; hires and leavers by month; department scorecard |
| Turnover | Leavers by reason, resignations by tenure, departments by year |
| Absence | Seasonality by division, departments, month-by-month trend |
| Pay & diversity | Pay-gap models, gender mix by level, pay by level |
| Retention risk | High-risk list, model quality, fairness check, drivers |

| | |
|---|---|
| ![Turnover](reports/powerbi/2_turnover.jpg) | ![Absence](reports/powerbi/3_absence.jpg) |
| ![Pay and diversity](reports/powerbi/4_pay_diversity.jpg) | ![Retention risk](reports/powerbi/5_retention_risk.jpg) |

## Run it
Requirements: Python 3.12, SQL Server 2022 (the free Developer edition is enough; turn on mixed-mode sign-in and TCP/IP on port 1433), and Power BI Desktop for the report.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt          # or: conda env create -f environment.yml
```

Create a login and a database used only for this project:
1. Copy `setup/create_role.example.sql` to `setup/create_role.local.sql` and choose a password.
2. Run it as a SQL Server administrator:
   ```powershell
   sqlcmd -S localhost -E -C -b -i setup/create_role.local.sql
   ```
3. Copy `.env.example` to `.env` and put the same password there.

Both `.local.sql` and `.env` are ignored by Git.

```powershell
python data/generate_data.py      # optional: the files in data/source are already committed
python -m pipeline.run_all        # clean -> load -> star schema -> checks -> analysis
python -m pipeline.verify         # compare the database with the results above
python -m pytest -q               # tests for cleaning and analysis helpers (no database needed)
```
GitHub Actions runs all of this on every push against a temporary SQL Server 2022 container.

The notebook opens in VS Code or Jupyter with the `.venv` kernel. Then open `powerbi/people-analytics.pbip` and click Refresh. Sign in with the project login when Power BI asks.

## Repository layout
| Path | Content |
|---|---|
| `data/generate_data.py`, `data/source/` | Synthetic data generator (seed 42) and its output: 24 exports, leavers, absence |
| `pipeline/` | Cleaning, database helpers, the one-command run |
| `sql/` | Schema, star schema, views and the feature function, data-quality checks |
| `analysis/` | Resignation-risk model, pay-gap analysis, chart style |
| `notebooks/` | The narrative analysis, saved with outputs |
| `powerbi/` | The Power BI project (PBIP) |
| `reports/` | Figures from the notebook and screenshots of the report |
| `tests/` | pytest tests |

## About the data
Everything in `data/` is generated by `data/generate_data.py`: no real company, no real people, no names. The
generator builds in patterns on purpose: higher resignation in the first year and in IT, lower over 55, winter
absence peaks, fewer women at upper job levels and a small pay difference within levels. The analysis does not
read those settings. It has to find the patterns in the data, and where it cannot (the drivers table), the write-up
says so.

## Licence
Code and report files: [MIT](LICENSE). The generated data is covered by the same licence.
