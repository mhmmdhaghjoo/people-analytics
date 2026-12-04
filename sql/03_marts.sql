-- Views for checking results in SQL and for the Python analysis. The Power BI model imports the core tables
-- and the mart tables written by Python; these views give the same numbers in plain SQL.

-- Monthly KPIs per department
CREATE VIEW mart.v_kpi_monthly AS
WITH hc AS (
    SELECT month_end, department, count(*) AS headcount, sum(fte) AS fte
    FROM core.fact_headcount GROUP BY 1, 2
), hires AS (
    SELECT month_end, department, count(*) AS hires FROM core.fact_hire GROUP BY 1, 2
), exits AS (
    SELECT month_end, department, count(*) AS leavers,
           count(*) FILTER (WHERE exit_reason = 'Voluntary') AS voluntary_leavers
    FROM core.fact_exit GROUP BY 1, 2
), absence AS (
    SELECT month_end, department, sum(sick_days) AS sick_days, sum(planned_days) AS planned_days
    FROM core.fact_absence GROUP BY 1, 2
)
SELECT hc.month_end, hc.department, hc.headcount, hc.fte,
       coalesce(hires.hires, 0)                    AS hires,
       coalesce(exits.leavers, 0)                  AS leavers,
       coalesce(exits.voluntary_leavers, 0)        AS voluntary_leavers,
       absence.sick_days, absence.planned_days
FROM hc
LEFT JOIN hires   USING (month_end, department)
LEFT JOIN exits   USING (month_end, department)
LEFT JOIN absence USING (month_end, department);

-- Yearly turnover per department: leavers / average month-end headcount
CREATE VIEW mart.v_turnover_year AS
SELECT extract(year FROM month_end)::int                                   AS year,
       department,
       round(avg(headcount), 1)                                            AS avg_headcount,
       sum(leavers)                                                        AS leavers,
       sum(voluntary_leavers)                                              AS voluntary_leavers,
       round(sum(leavers) / avg(headcount), 3)                             AS turnover_rate,
       round(sum(voluntary_leavers) / avg(headcount), 3)                   AS voluntary_turnover_rate,
       round(sum(sick_days)::numeric / sum(planned_days), 4)               AS absence_rate
FROM mart.v_kpi_monthly
GROUP BY 1, 2;

-- Pay by job level and gender at each year end (full-time equivalent monthly base pay)
CREATE VIEW mart.v_pay_level_gender AS
SELECT d.year, h.job_level, e.gender,
       count(*)                     AS employees,
       round(avg(h.salary_fte), 0)  AS avg_salary_fte
FROM core.fact_headcount h
JOIN core.dim_employee e USING (employee_id)
JOIN core.dim_date d ON d.month_end = h.month_end
WHERE d.month_no = 12
GROUP BY 1, 2, 3;

-- Features for the attrition model, as they were known on a cutoff date.
-- label: resigned (voluntary exit) within the 12 months after the cutoff; NULL if that period isn't over yet.
CREATE FUNCTION mart.attrition_features(cutoff date)
RETURNS TABLE (
    employee_id integer, department text, job_level text, contract_type text, site text, gender char(1),
    age integer, tenure_years numeric, fte numeric, compa_ratio numeric, sick_rate_12m numeric,
    resigned_next_12m integer
)
LANGUAGE sql STABLE AS $$
    WITH now_ AS (
        SELECT * FROM core.fact_headcount WHERE month_end = cutoff
    ), level_median AS (
        -- compa-ratio: pay relative to the median of the same job level on the cutoff date
        SELECT job_level, percentile_cont(0.5) WITHIN GROUP (ORDER BY salary_fte) AS median_pay
        FROM now_ GROUP BY job_level
    ), sick AS (
        SELECT employee_id, sum(sick_days)::numeric / nullif(sum(planned_days), 0) AS sick_rate
        FROM core.fact_absence
        WHERE month_end > cutoff - interval '12 months' AND month_end <= cutoff
        GROUP BY employee_id
    )
    SELECT n.employee_id, n.department, n.job_level, n.contract_type, e.site, e.gender,
           n.age, n.tenure_years, n.fte,
           round((n.salary_fte / m.median_pay)::numeric, 3),
           round(coalesce(s.sick_rate, 0), 4),
           CASE WHEN cutoff + interval '12 months' > (SELECT max(month_end) FROM core.dim_date) THEN NULL
                WHEN EXISTS (SELECT 1 FROM core.fact_exit x
                             WHERE x.employee_id = n.employee_id AND x.exit_reason = 'Voluntary'
                               AND x.exit_date > cutoff AND x.exit_date <= cutoff + interval '12 months') THEN 1
                ELSE 0 END
    FROM now_ n
    JOIN core.dim_employee e USING (employee_id)
    JOIN level_median m USING (job_level)
    LEFT JOIN sick s USING (employee_id)
$$;
