-- One row per active clinic: the report day, the trailing 28 days and an 8-week trend.
-- Clinics are ranked and flagged on 28 days: a single day is only 20-60 appointments
-- per clinic, too few to judge a clinic on.
CREATE OR REPLACE VIEW rpt_clinic_scorecard AS
WITH ctx AS (
    SELECT report_date, window_start FROM rpt_context
),

report_day AS (
    SELECT f.*
    FROM fct_clinic_day AS f, ctx
    WHERE f.scheduled_date = ctx.report_date
),

last_28d AS (
    SELECT
        f.clinic_id,
        sum(f.attended)                        AS attended,
        sum(f.no_shows)                        AS no_shows,
        sum(f.no_shows_cancelled_after_start)  AS no_shows_cancelled_after_start,
        sum(f.late_cancellations)              AS late_cancellations,
        sum(f.unresolved)                      AS unresolved,
        sum(f.no_show_minutes)                 AS no_show_minutes,
        sum(f.no_show_value_dkk)               AS no_show_value_dkk
    FROM fct_clinic_day AS f, ctx
    WHERE f.scheduled_date BETWEEN ctx.window_start AND ctx.report_date
    GROUP BY f.clinic_id
),

weekly AS (
    SELECT
        f.clinic_id,
        (ctx.report_date - f.scheduled_date) // 7 AS weeks_ago,
        sum(f.no_shows) / nullif(sum(f.attended + f.no_shows), 0) AS no_show_rate
    FROM fct_clinic_day AS f, ctx
    WHERE f.scheduled_date > ctx.report_date - 56 AND f.scheduled_date <= ctx.report_date
    GROUP BY ALL
),

trend AS (
    SELECT clinic_id, list(no_show_rate ORDER BY weeks_ago DESC) AS weekly_rates_8w
    FROM weekly
    GROUP BY clinic_id
),

scored AS (
    SELECT
        c.clinic_id,
        c.clinic_name,
        c.country,
        coalesce(d.attended, 0)               AS day_attended,
        coalesce(d.no_shows, 0)               AS day_no_shows,
        coalesce(d.unresolved, 0)             AS day_unresolved,
        coalesce(d.no_show_minutes, 0)        AS day_no_show_minutes,
        d.no_shows / nullif(d.attended + d.no_shows, 0) AS day_no_show_rate,
        coalesce(t.attended, 0)               AS attended_28d,
        coalesce(t.no_shows, 0)               AS no_shows_28d,
        coalesce(t.no_shows_cancelled_after_start, 0) AS no_shows_cancelled_after_start_28d,
        coalesce(t.late_cancellations, 0)     AS late_cancellations_28d,
        coalesce(t.unresolved, 0)             AS unresolved_28d,
        coalesce(t.no_show_minutes, 0)        AS no_show_minutes_28d,
        coalesce(t.no_show_value_dkk, 0)      AS no_show_value_dkk_28d,
        t.no_shows / nullif(t.attended + t.no_shows, 0) AS no_show_rate_28d,
        tr.weekly_rates_8w
    FROM stg_clinics AS c
    LEFT JOIN report_day AS d USING (clinic_id)
    LEFT JOIN last_28d AS t USING (clinic_id)
    LEFT JOIN trend AS tr USING (clinic_id)
    WHERE c.is_active
)

SELECT
    *,
    median(no_show_rate_28d) OVER ()                         AS network_median_rate_28d,
    no_show_rate_28d >= 1.5 * median(no_show_rate_28d) OVER () AS is_flagged
FROM scored;
