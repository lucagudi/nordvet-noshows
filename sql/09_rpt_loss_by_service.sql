-- Where the money goes over the trailing 28 days: no-shows and late cancellations by service.
CREATE OR REPLACE VIEW rpt_loss_by_service AS
SELECT
    o.service,
    count(*) FILTER (WHERE o.outcome = 'no_show')                                  AS no_shows,
    count(*) FILTER (WHERE o.outcome = 'late_cancellation')                        AS late_cancellations,
    coalesce(sum(o.duration_minutes) FILTER (WHERE o.outcome = 'no_show'), 0)      AS no_show_minutes,
    coalesce(sum(p.assumed_price_dkk) FILTER (WHERE o.outcome = 'no_show'), 0)     AS no_show_value_dkk,
    coalesce(sum(p.assumed_price_dkk) FILTER (WHERE o.outcome = 'late_cancellation'), 0) AS late_cancellation_value_dkk,
    count(*) FILTER (WHERE o.outcome = 'no_show')
        / nullif(count(*) FILTER (WHERE o.outcome IN ('attended', 'no_show')), 0)  AS no_show_rate
FROM int_appointment_outcomes AS o
LEFT JOIN seed_service_prices AS p USING (service)
CROSS JOIN rpt_context AS ctx
WHERE o.scheduled_date BETWEEN ctx.window_start AND ctx.report_date
GROUP BY o.service;
