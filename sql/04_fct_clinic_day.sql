-- One row per clinic per local day. Counts only, so any period or group can be
-- aggregated correctly (rates are computed after summing, never averaged).
CREATE OR REPLACE TABLE fct_clinic_day AS
SELECT
    o.clinic_id,
    o.scheduled_date,
    count(*) FILTER (WHERE o.outcome = 'attended')                                  AS attended,
    count(*) FILTER (WHERE o.outcome = 'no_show')                                   AS no_shows,
    count(*) FILTER (WHERE o.outcome = 'no_show' AND o.is_cancelled_after_start)    AS no_shows_cancelled_after_start,
    count(*) FILTER (WHERE o.outcome = 'late_cancellation')                         AS late_cancellations,
    count(*) FILTER (WHERE o.outcome = 'cancelled')                                 AS early_cancellations,
    count(*) FILTER (WHERE o.outcome = 'unresolved')                                AS unresolved,
    count(*) FILTER (WHERE o.outcome = 'upcoming')                                  AS upcoming,
    count(*) FILTER (WHERE o.outcome = 'unknown')                                   AS unknown,
    coalesce(sum(o.duration_minutes) FILTER (WHERE o.outcome = 'no_show'), 0)       AS no_show_minutes,
    coalesce(sum(o.duration_minutes) FILTER (WHERE o.outcome = 'late_cancellation'), 0) AS late_cancellation_minutes,
    -- Prices are assumptions (config/service_prices.csv); VetOne has no billing data.
    coalesce(sum(p.assumed_price_dkk) FILTER (WHERE o.outcome = 'no_show'), 0)      AS no_show_value_dkk,
    coalesce(sum(p.assumed_price_dkk) FILTER (WHERE o.outcome = 'late_cancellation'), 0) AS late_cancellation_value_dkk
FROM int_appointment_outcomes AS o
LEFT JOIN seed_service_prices AS p USING (service)
WHERE o.outcome <> 'superseded'
GROUP BY o.clinic_id, o.scheduled_date;
