-- No-show rate by possible driver over the last 12 weeks, split into flagged
-- clinics and the rest, to show whether the outliers behave differently.
CREATE OR REPLACE VIEW rpt_drivers AS
WITH base AS (
    SELECT
        o.*,
        coalesce(s.is_flagged, false) AS is_flagged_clinic
    FROM int_appointment_outcomes AS o
    LEFT JOIN rpt_clinic_scorecard AS s USING (clinic_id)
    CROSS JOIN rpt_context AS ctx
    WHERE o.outcome IN ('attended', 'no_show')
      AND o.scheduled_date > ctx.report_date - 84
      AND o.scheduled_date <= ctx.report_date
),

long AS (
    SELECT 'lead_time' AS dimension, lead_time_bucket AS bucket,
           min(lead_days) AS sort_key, is_flagged_clinic,
           count(*) AS appointments, count(*) FILTER (WHERE outcome = 'no_show') AS no_shows
    FROM base GROUP BY ALL
    UNION ALL
    SELECT 'service', service, NULL, is_flagged_clinic, count(*), count(*) FILTER (WHERE outcome = 'no_show')
    FROM base GROUP BY ALL
    UNION ALL
    SELECT 'weekday', strftime(scheduled_local, '%a'), isodow(scheduled_local), is_flagged_clinic,
           count(*), count(*) FILTER (WHERE outcome = 'no_show')
    FROM base GROUP BY ALL
    UNION ALL
    SELECT 'hour', strftime(scheduled_local, '%H:00'), hour(scheduled_local), is_flagged_clinic,
           count(*), count(*) FILTER (WHERE outcome = 'no_show')
    FROM base GROUP BY ALL
)

SELECT *, no_shows / appointments AS no_show_rate
FROM long;
