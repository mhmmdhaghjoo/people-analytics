-- Star schema. Grain of every fact: one employee in one month (headcount, absence) or one event (hire, exit).

-- Months covered by the exports
CREATE TABLE core.dim_date AS
SELECT (date_trunc('month', d) + interval '1 month - 1 day')::date AS month_end,
       extract(year FROM d)::int                                  AS year,
       extract(month FROM d)::int                                 AS month_no,
       to_char(d, 'YYYY-MM')                                      AS year_month,
       'Q' || extract(quarter FROM d)::int                        AS quarter
FROM generate_series((SELECT date_trunc('month', min(snapshot_date)) FROM stg.hr_snapshot),
                     (SELECT max(snapshot_date) FROM stg.hr_snapshot), interval '1 month') AS d;
ALTER TABLE core.dim_date ADD PRIMARY KEY (month_end);

CREATE TABLE core.dim_department AS SELECT * FROM stg.departments;
ALTER TABLE core.dim_department ADD PRIMARY KEY (department);

-- One row per employee: attributes from the latest export they appear in
CREATE TABLE core.dim_employee AS
SELECT DISTINCT ON (employee_id)
       employee_id, gender, birth_year, hire_date, site
FROM stg.hr_snapshot
ORDER BY employee_id, snapshot_date DESC;
ALTER TABLE core.dim_employee ADD PRIMARY KEY (employee_id);

-- Month-end headcount
CREATE TABLE core.fact_headcount AS
SELECT s.snapshot_date                                              AS month_end,
       s.employee_id,
       s.department,
       s.job_level,
       s.contract_type,
       s.fte,
       s.monthly_salary,
       round(s.monthly_salary / s.fte, 2)                           AS salary_fte,
       extract(year FROM s.snapshot_date)::int - s.birth_year       AS age,
       CASE WHEN extract(year FROM s.snapshot_date)::int - s.birth_year < 30 THEN 'under 30'
            WHEN extract(year FROM s.snapshot_date)::int - s.birth_year < 40 THEN '30-39'
            WHEN extract(year FROM s.snapshot_date)::int - s.birth_year < 50 THEN '40-49'
            WHEN extract(year FROM s.snapshot_date)::int - s.birth_year < 55 THEN '50-54'
            ELSE '55+' END                                          AS age_band,
       round(((s.snapshot_date - s.hire_date) / 365.25)::numeric, 2) AS tenure_years
FROM stg.hr_snapshot s;
ALTER TABLE core.fact_headcount ADD PRIMARY KEY (employee_id, month_end);

-- Hires in the period: department of the first export after joining
CREATE TABLE core.fact_hire AS
SELECT DISTINCT ON (employee_id)
       employee_id,
       hire_date,
       (date_trunc('month', hire_date) + interval '1 month - 1 day')::date AS month_end,
       department
FROM stg.hr_snapshot
WHERE hire_date >= (SELECT date_trunc('month', min(month_end)) FROM core.dim_date)
ORDER BY employee_id, snapshot_date;

-- Exits with tenure at exit. People who left in January 2024, before the first export, appear in no export:
-- they are kept (they count as leavers) with tenure unknown. 04_checks.sql makes sure no one else is missing.
CREATE TABLE core.fact_exit AS
SELECT l.employee_id,
       l.exit_date,
       (date_trunc('month', l.exit_date) + interval '1 month - 1 day')::date AS month_end,
       l.exit_reason,
       l.department,
       round(((l.exit_date - e.hire_date) / 365.25)::numeric, 2)       AS tenure_years,
       (l.exit_date - e.hire_date) < 365                                AS first_year_leaver
FROM stg.leavers l
LEFT JOIN core.dim_employee e USING (employee_id);

-- Absence, with the department the employee was in that month
CREATE TABLE core.fact_absence AS
SELECT a.employee_id,
       (to_date(a.month, 'YYYY-MM') + interval '1 month - 1 day')::date AS month_end,
       h.department,
       a.sick_days,
       a.planned_days
FROM stg.absence a
JOIN core.fact_headcount h
  ON h.employee_id = a.employee_id
 AND h.month_end = (to_date(a.month, 'YYYY-MM') + interval '1 month - 1 day')::date;

CREATE INDEX ON core.fact_headcount (month_end);
CREATE INDEX ON core.fact_absence (month_end);
