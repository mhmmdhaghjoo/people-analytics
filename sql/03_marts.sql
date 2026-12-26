-- Views for checking results in SQL and for the Python analysis. The Power BI model imports the core tables
-- and the mart tables written by Python; these views give the same numbers in plain SQL.
GO

-- Monthly KPIs per department
CREATE VIEW mart.v_kpi_monthly AS
WITH hc AS (
    SELECT month_end, department, COUNT(*) AS headcount, SUM(fte) AS fte
    FROM core.fact_headcount GROUP BY month_end, department
), hires AS (
    SELECT month_end, department, COUNT(*) AS hires FROM core.fact_hire GROUP BY month_end, department
), exits AS (
    SELECT month_end, department, COUNT(*) AS leavers,
           SUM(CASE WHEN exit_reason = 'Voluntary' THEN 1 ELSE 0 END) AS voluntary_leavers
    FROM core.fact_exit GROUP BY month_end, department
), absence AS (
    SELECT month_end, department, SUM(sick_days) AS sick_days, SUM(planned_days) AS planned_days
    FROM core.fact_absence GROUP BY month_end, department
)
SELECT hc.month_end, hc.department, hc.headcount, hc.fte,
       COALESCE(hires.hires, 0)             AS hires,
       COALESCE(exits.leavers, 0)           AS leavers,
       COALESCE(exits.voluntary_leavers, 0) AS voluntary_leavers,
       absence.sick_days, absence.planned_days
FROM hc
LEFT JOIN hires   ON hires.month_end = hc.month_end AND hires.department = hc.department
LEFT JOIN exits   ON exits.month_end = hc.month_end AND exits.department = hc.department
LEFT JOIN absence ON absence.month_end = hc.month_end AND absence.department = hc.department;
GO

-- Yearly turnover per department: leavers / average month-end headcount
-- (T-SQL cuts the decimals off when it averages whole numbers, so headcount is cast first)
CREATE VIEW mart.v_turnover_year AS
SELECT t.year, t.department,
       CAST(t.avg_headcount AS decimal(8,1))                                  AS avg_headcount,
       t.leavers, t.voluntary_leavers,
       CAST(t.leavers / t.avg_headcount AS decimal(6,3))                      AS turnover_rate,
       CAST(t.voluntary_leavers / t.avg_headcount AS decimal(6,3))            AS voluntary_turnover_rate,
       CAST(CAST(t.sick_days AS decimal(12,2)) / t.planned_days AS decimal(6,4)) AS absence_rate
FROM (
    SELECT YEAR(month_end) AS year, department,
           AVG(CAST(headcount AS decimal(12,6))) AS avg_headcount,
           SUM(leavers) AS leavers, SUM(voluntary_leavers) AS voluntary_leavers,
           SUM(sick_days) AS sick_days, SUM(planned_days) AS planned_days
    FROM mart.v_kpi_monthly
    GROUP BY YEAR(month_end), department
) t;
GO

-- Pay by job level and gender at each year end (full-time equivalent monthly base pay)
CREATE VIEW mart.v_pay_level_gender AS
SELECT d.year, h.job_level, e.gender,
       COUNT(*)                                 AS employees,
       CAST(AVG(h.salary_fte) AS decimal(10,0)) AS avg_salary_fte
FROM core.fact_headcount h
JOIN core.dim_employee e ON e.employee_id = h.employee_id
JOIN core.dim_date d ON d.month_end = h.month_end
WHERE d.month_no = 12
GROUP BY d.year, h.job_level, e.gender;
GO

-- Features for the attrition model, as they were known on a cutoff date (an inline table-valued function).
-- label: resigned (voluntary exit) within the 12 months after the cutoff; NULL if that period isn't over yet.
CREATE FUNCTION mart.attrition_features (@cutoff date)
RETURNS TABLE
AS
RETURN (
    WITH now_ AS (
        SELECT * FROM core.fact_headcount WHERE month_end = @cutoff
    ), level_median AS (
        -- compa-ratio: pay relative to the median of the same job level on the cutoff date
        SELECT DISTINCT job_level,
               PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY salary_fte) OVER (PARTITION BY job_level) AS median_pay
        FROM now_
    ), sick AS (
        SELECT employee_id, CAST(SUM(sick_days) AS decimal(12,2)) / NULLIF(SUM(planned_days), 0) AS sick_rate
        FROM core.fact_absence
        WHERE month_end > DATEADD(month, -12, @cutoff) AND month_end <= @cutoff
        GROUP BY employee_id
    )
    SELECT n.employee_id, n.department, n.job_level, n.contract_type, e.site, e.gender,
           n.age, n.tenure_years, n.fte,
           CAST(CAST(n.salary_fte / m.median_pay AS decimal(18,12)) AS decimal(6,3)) AS compa_ratio,
           CAST(COALESCE(s.sick_rate, 0) AS decimal(6,4))                            AS sick_rate_12m,
           CASE WHEN DATEADD(month, 12, @cutoff) > (SELECT MAX(month_end) FROM core.dim_date) THEN NULL
                WHEN EXISTS (SELECT 1 FROM core.fact_exit x
                             WHERE x.employee_id = n.employee_id AND x.exit_reason = 'Voluntary'
                               AND x.exit_date > @cutoff AND x.exit_date <= DATEADD(month, 12, @cutoff)) THEN 1
                ELSE 0 END                                                           AS resigned_next_12m
    FROM now_ n
    JOIN core.dim_employee e ON e.employee_id = n.employee_id
    JOIN level_median m ON m.job_level = n.job_level
    LEFT JOIN sick s ON s.employee_id = n.employee_id
);
GO
