-- Star schema. Grain of every fact: one employee in one month (headcount, absence) or one event (hire, exit).

-- Months covered by the exports
CREATE TABLE core.dim_date (
    month_end  date       NOT NULL PRIMARY KEY,
    year       int        NOT NULL,
    month_no   int        NOT NULL,
    year_month char(7)    NOT NULL,
    quarter    varchar(2) NOT NULL
);
INSERT INTO core.dim_date (month_end, year, month_no, year_month, quarter)
SELECT m.month_end, YEAR(m.month_end), MONTH(m.month_end), CONVERT(char(7), m.month_end, 23),
       CONCAT('Q', DATEPART(quarter, m.month_end))
FROM (SELECT MIN(snapshot_date) AS first_day, MAX(snapshot_date) AS last_day FROM stg.hr_snapshot) r
CROSS APPLY GENERATE_SERIES(0, DATEDIFF(month, r.first_day, r.last_day)) n
CROSS APPLY (SELECT EOMONTH(r.first_day, n.value) AS month_end) m;

CREATE TABLE core.dim_department (
    department  nvarchar(50) NOT NULL PRIMARY KEY,
    division    nvarchar(50) NOT NULL,
    cost_centre nvarchar(50) NOT NULL
);
INSERT INTO core.dim_department (department, division, cost_centre)
SELECT department, division, cost_centre FROM stg.departments;

-- One row per employee: attributes from the latest export they appear in
CREATE TABLE core.dim_employee (
    employee_id int          NOT NULL PRIMARY KEY,
    gender      char(1)      NOT NULL,
    birth_year  int          NOT NULL,
    hire_date   date         NOT NULL,
    site        nvarchar(50) NOT NULL
);
WITH ranked AS (
    SELECT employee_id, gender, birth_year, hire_date, site,
           ROW_NUMBER() OVER (PARTITION BY employee_id ORDER BY snapshot_date DESC) AS rn
    FROM stg.hr_snapshot
)
INSERT INTO core.dim_employee (employee_id, gender, birth_year, hire_date, site)
SELECT employee_id, gender, birth_year, hire_date, site FROM ranked WHERE rn = 1;

-- Month-end headcount
CREATE TABLE core.fact_headcount (
    month_end      date          NOT NULL,
    employee_id    int           NOT NULL,
    department     nvarchar(50)  NOT NULL,
    job_level      nvarchar(10)  NOT NULL,
    contract_type  nvarchar(20)  NOT NULL,
    fte            decimal(4,2)  NOT NULL,
    monthly_salary decimal(10,2) NOT NULL,
    salary_fte     decimal(10,2) NOT NULL,
    age            int           NOT NULL,
    age_band       varchar(10)   NOT NULL,
    tenure_years   decimal(5,2)  NOT NULL,
    PRIMARY KEY (employee_id, month_end)
);
INSERT INTO core.fact_headcount (month_end, employee_id, department, job_level, contract_type, fte,
                                 monthly_salary, salary_fte, age, age_band, tenure_years)
SELECT s.snapshot_date, s.employee_id, s.department, s.job_level, s.contract_type, s.fte, s.monthly_salary,
       ROUND(s.monthly_salary / s.fte, 2),
       a.age,
       CASE WHEN a.age < 30 THEN 'under 30'
            WHEN a.age < 40 THEN '30-39'
            WHEN a.age < 50 THEN '40-49'
            WHEN a.age < 55 THEN '50-54'
            ELSE '55+' END,
       ROUND(DATEDIFF(day, s.hire_date, s.snapshot_date) / 365.25, 2)
FROM stg.hr_snapshot s
CROSS APPLY (SELECT YEAR(s.snapshot_date) - s.birth_year AS age) a;

-- Hires in the period: department of the first export after joining
CREATE TABLE core.fact_hire (
    employee_id int          NOT NULL PRIMARY KEY,
    hire_date   date         NOT NULL,
    month_end   date         NOT NULL,
    department  nvarchar(50) NOT NULL
);
WITH ranked AS (
    SELECT employee_id, hire_date, department,
           ROW_NUMBER() OVER (PARTITION BY employee_id ORDER BY snapshot_date) AS rn
    FROM stg.hr_snapshot
    WHERE hire_date >= (SELECT DATETRUNC(month, MIN(month_end)) FROM core.dim_date)
)
INSERT INTO core.fact_hire (employee_id, hire_date, month_end, department)
SELECT employee_id, hire_date, EOMONTH(hire_date), department FROM ranked WHERE rn = 1;

-- Exits with tenure at exit. People who left in January 2024, before the first export, appear in no export:
-- they are kept (they count as leavers) with tenure unknown. 04_checks.sql makes sure no one else is missing.
CREATE TABLE core.fact_exit (
    employee_id       int          NOT NULL PRIMARY KEY,
    exit_date         date         NOT NULL,
    month_end         date         NOT NULL,
    exit_reason       nvarchar(50) NOT NULL,
    department        nvarchar(50) NOT NULL,
    tenure_years      decimal(5,2) NULL,
    first_year_leaver bit          NULL
);
INSERT INTO core.fact_exit (employee_id, exit_date, month_end, exit_reason, department, tenure_years, first_year_leaver)
SELECT l.employee_id, l.exit_date, EOMONTH(l.exit_date), l.exit_reason, l.department,
       ROUND(DATEDIFF(day, e.hire_date, l.exit_date) / 365.25, 2),
       CASE WHEN DATEDIFF(day, e.hire_date, l.exit_date) < 365 THEN 1
            WHEN DATEDIFF(day, e.hire_date, l.exit_date) >= 365 THEN 0 END
FROM stg.leavers l
LEFT JOIN core.dim_employee e ON e.employee_id = l.employee_id;

-- Absence, with the department the employee was in that month
CREATE TABLE core.fact_absence (
    employee_id  int          NOT NULL,
    month_end    date         NOT NULL,
    department   nvarchar(50) NOT NULL,
    sick_days    int          NOT NULL,
    planned_days int          NOT NULL,
    PRIMARY KEY (employee_id, month_end)
);
INSERT INTO core.fact_absence (employee_id, month_end, department, sick_days, planned_days)
SELECT a.employee_id, m.month_end, h.department, a.sick_days, a.planned_days
FROM stg.absence a
CROSS APPLY (SELECT EOMONTH(CONVERT(date, CONCAT(a.month, '-01'), 23)) AS month_end) m
JOIN core.fact_headcount h ON h.employee_id = a.employee_id AND h.month_end = m.month_end;

CREATE INDEX ix_fact_headcount_month ON core.fact_headcount (month_end);
CREATE INDEX ix_fact_absence_month ON core.fact_absence (month_end);
GO
