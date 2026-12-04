-- The day the morning report is about: the last day with appointments before
-- today (Copenhagen time). On a Monday that is Saturday, as clinics close on Sundays.
CREATE OR REPLACE VIEW rpt_context AS
WITH sync AS (
    SELECT max(finished_at) AS synced_at FROM sync_runs WHERE status = 'success'
),

today AS (
    SELECT synced_at, CAST(timezone('Europe/Copenhagen', synced_at) AS DATE) AS today FROM sync
)

SELECT
    t.synced_at,
    t.today,
    d.report_date,
    d.report_date - 27 AS window_start
FROM today AS t
CROSS JOIN LATERAL (
    SELECT max(scheduled_date) AS report_date
    FROM fct_clinic_day
    WHERE scheduled_date < t.today
      AND attended + no_shows + unresolved > 0
) AS d;
