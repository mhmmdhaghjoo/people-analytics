-- T-SQL for SQL Server 2022 or later. GO separates the batches; pipeline/db.py runs them one by one.
-- Three layers:
--   stg   cleaned files, loaded by pipeline/run_all.py (Python does the cleaning)
--   core  star schema: month-grain date dimension, departments, employees and four fact tables
--   mart  views for the report and tables written back by the Python analysis

-- T-SQL has no DROP SCHEMA ... CASCADE, so a rebuild drops the objects first.
DROP FUNCTION IF EXISTS mart.attrition_features;
DROP VIEW IF EXISTS mart.v_turnover_year, mart.v_pay_level_gender, mart.v_kpi_monthly;
DROP TABLE IF EXISTS mart.attrition_drivers, mart.attrition_model_metrics, mart.attrition_fairness,
                     mart.attrition_risk, mart.pay_gap_models, mart.pay_gap_by_level;
DROP TABLE IF EXISTS core.fact_absence, core.fact_exit, core.fact_hire, core.fact_headcount,
                     core.dim_employee, core.dim_department, core.dim_date;
DROP TABLE IF EXISTS stg.hr_snapshot, stg.leavers, stg.absence, stg.departments, stg.load_log;
DROP SCHEMA IF EXISTS mart;
DROP SCHEMA IF EXISTS core;
DROP SCHEMA IF EXISTS stg;
GO
CREATE SCHEMA stg;
GO
CREATE SCHEMA core;
GO
CREATE SCHEMA mart;
GO

CREATE TABLE stg.hr_snapshot (
    snapshot_date   date          NOT NULL,
    employee_id     int           NOT NULL,
    gender          char(1)       NOT NULL CHECK (gender IN ('M', 'F', 'D')),
    birth_year      int           NOT NULL,
    hire_date       date          NOT NULL,
    department      nvarchar(50)  NOT NULL,
    site            nvarchar(50)  NOT NULL,
    job_level       nvarchar(10)  NOT NULL,
    contract_type   nvarchar(20)  NOT NULL,
    fte             decimal(4,2)  NOT NULL,
    monthly_salary  decimal(10,2) NOT NULL,
    PRIMARY KEY (employee_id, snapshot_date)
);

CREATE TABLE stg.leavers (
    employee_id int          NOT NULL PRIMARY KEY,
    exit_date   date         NOT NULL,
    exit_reason nvarchar(50) NOT NULL,
    department  nvarchar(50) NOT NULL
);

CREATE TABLE stg.absence (
    employee_id  int     NOT NULL,
    month        char(7) NOT NULL,                       -- '2024-01'
    sick_days    int     NOT NULL,
    planned_days int     NOT NULL,
    PRIMARY KEY (employee_id, month)
);

CREATE TABLE stg.departments (
    department  nvarchar(50) NOT NULL PRIMARY KEY,
    division    nvarchar(50) NOT NULL,
    cost_centre nvarchar(50) NOT NULL
);

CREATE TABLE stg.load_log (
    [file]     nvarchar(100) NOT NULL,
    check_name nvarchar(100) NOT NULL,
    row_count  int           NOT NULL,
    loaded_at  datetime2(0)  NOT NULL DEFAULT SYSUTCDATETIME()
);
GO
