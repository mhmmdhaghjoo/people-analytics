-- Three layers:
--   stg   cleaned files, loaded by pipeline/run_all.py (Python does the cleaning)
--   core  star schema: month-grain date dimension, departments, employees and four fact tables
--   mart  views for the report and tables written back by the Python analysis
DROP SCHEMA IF EXISTS mart CASCADE;
DROP SCHEMA IF EXISTS core CASCADE;
DROP SCHEMA IF EXISTS stg CASCADE;
CREATE SCHEMA stg;
CREATE SCHEMA core;
CREATE SCHEMA mart;

CREATE TABLE stg.hr_snapshot (
    snapshot_date   date        NOT NULL,
    employee_id     integer     NOT NULL,
    gender          char(1)     NOT NULL CHECK (gender IN ('M', 'F', 'D')),
    birth_year      integer     NOT NULL,
    hire_date       date        NOT NULL,
    department      text        NOT NULL,
    site            text        NOT NULL,
    job_level       text        NOT NULL,
    contract_type   text        NOT NULL,
    fte             numeric(4,2) NOT NULL,
    monthly_salary  numeric(10,2) NOT NULL,
    PRIMARY KEY (employee_id, snapshot_date)
);

CREATE TABLE stg.leavers (
    employee_id integer PRIMARY KEY,
    exit_date   date    NOT NULL,
    exit_reason text    NOT NULL,
    department  text    NOT NULL
);

CREATE TABLE stg.absence (
    employee_id  integer NOT NULL,
    month        text    NOT NULL,
    sick_days    integer NOT NULL,
    planned_days integer NOT NULL,
    PRIMARY KEY (employee_id, month)
);

CREATE TABLE stg.departments (
    department  text PRIMARY KEY,
    division    text NOT NULL,
    cost_centre text NOT NULL
);

CREATE TABLE stg.load_log (
    file       text    NOT NULL,
    check_name text    NOT NULL,
    row_count  integer NOT NULL,
    loaded_at  timestamptz NOT NULL DEFAULT now()
);
