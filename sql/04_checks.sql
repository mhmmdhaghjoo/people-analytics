-- Data-quality checks. Every row should show status = 'ok'.
WITH flows AS (
    SELECT month_end,
           sum(headcount) AS headcount,
           sum(hires)     AS hires,
           sum(leavers)   AS leavers
    FROM mart.v_kpi_monthly GROUP BY month_end
), reconciliation AS (
    -- stock and flow must agree: end of month = end of last month + hires - leavers
    SELECT month_end,
           headcount - (lag(headcount) OVER (ORDER BY month_end) + hires - leavers) AS difference
    FROM flows
)
SELECT 'headcount = last month + hires - leavers (every month)' AS check_name,
       coalesce(sum(abs(difference)), 0) AS problems,
       CASE WHEN coalesce(sum(abs(difference)), 0) = 0 THEN 'ok' ELSE 'CHECK' END AS status
FROM reconciliation
UNION ALL
SELECT 'departments missing from the reference list',
       count(*), CASE WHEN count(*) = 0 THEN 'ok' ELSE 'CHECK' END
FROM (SELECT DISTINCT department FROM core.fact_headcount
      EXCEPT SELECT department FROM core.dim_department) x
UNION ALL
SELECT 'leavers still in a later export',
       count(*), CASE WHEN count(*) = 0 THEN 'ok' ELSE 'CHECK' END
FROM core.fact_exit x
JOIN core.fact_headcount h ON h.employee_id = x.employee_id AND h.month_end >= x.month_end
UNION ALL
SELECT 'leavers in no export, other than before the first export',
       count(*), CASE WHEN count(*) = 0 THEN 'ok' ELSE 'CHECK' END
FROM core.fact_exit x
WHERE NOT EXISTS (SELECT 1 FROM core.dim_employee e WHERE e.employee_id = x.employee_id)
  AND x.exit_date > (SELECT min(month_end) FROM core.dim_date)
UNION ALL
SELECT 'every leaver in the source file is in the exit table',
       (SELECT count(*) FROM stg.leavers) - (SELECT count(*) FROM core.fact_exit),
       CASE WHEN (SELECT count(*) FROM stg.leavers) = (SELECT count(*) FROM core.fact_exit) THEN 'ok' ELSE 'CHECK' END
UNION ALL
SELECT 'absence rows without a matching export',
       (SELECT count(*) FROM stg.absence) - (SELECT count(*) FROM core.fact_absence),
       CASE WHEN (SELECT count(*) FROM stg.absence) = (SELECT count(*) FROM core.fact_absence) THEN 'ok' ELSE 'CHECK' END
UNION ALL
SELECT 'sick days above planned days',
       count(*), CASE WHEN count(*) = 0 THEN 'ok' ELSE 'CHECK' END
FROM core.fact_absence WHERE sick_days > planned_days
UNION ALL
SELECT 'employees with more than one gender or birth year',
       count(*), CASE WHEN count(*) = 0 THEN 'ok' ELSE 'CHECK' END
FROM (SELECT employee_id FROM stg.hr_snapshot GROUP BY employee_id
      HAVING count(DISTINCT gender) > 1 OR count(DISTINCT birth_year) > 1) x;
