-- Network totals per day, for the headline numbers and the trend line.
CREATE OR REPLACE VIEW rpt_network_daily AS
SELECT
    scheduled_date,
    sum(attended)                    AS attended,
    sum(no_shows)                    AS no_shows,
    sum(no_shows_cancelled_after_start) AS no_shows_cancelled_after_start,
    sum(late_cancellations)          AS late_cancellations,
    sum(unresolved)                  AS unresolved,
    sum(no_show_minutes)             AS no_show_minutes,
    sum(no_show_value_dkk)           AS no_show_value_dkk,
    sum(late_cancellation_value_dkk) AS late_cancellation_value_dkk,
    sum(no_shows) / nullif(sum(attended + no_shows), 0) AS no_show_rate
FROM fct_clinic_day
WHERE scheduled_date <= (SELECT report_date FROM rpt_context)
GROUP BY scheduled_date;
