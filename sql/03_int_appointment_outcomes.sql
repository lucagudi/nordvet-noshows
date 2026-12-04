-- What actually happened to each appointment slot.
--
--   attended           completed
--   no_show            marked no_show, or cancelled after the start time
--                      (front desks clear the slot instead of marking a no-show)
--   late_cancellation  cancelled less than 24 h before: the slot is usually lost
--   cancelled          cancelled earlier: the slot could be rebooked
--   unresolved         still 'booked' after it ended: VetOne marks no-shows up to days late
--   upcoming           still in the future
--   superseded         stale 'booked' copy of a slot that has a newer record for the same patient
--
-- "Now" is the end of the last successful sync, so a rebuild on the same data gives the same answer.
CREATE OR REPLACE TABLE int_appointment_outcomes AS
WITH as_of AS (
    SELECT max(finished_at) AS synced_at FROM sync_runs WHERE status = 'success'
),

flagged AS (
    SELECT
        a.*,
        a.status = 'booked' AND EXISTS (
            SELECT 1
            FROM stg_appointments AS other
            WHERE other.clinic_id = a.clinic_id
              AND other.patient_ref = a.patient_ref
              AND other.scheduled_at = a.scheduled_at
              AND other.appointment_id <> a.appointment_id
              AND other.status <> 'booked'
        ) AS is_superseded
    FROM stg_appointments AS a
)

SELECT
    f.*,
    CASE
        WHEN f.status = 'completed'                                         THEN 'attended'
        WHEN f.status = 'no_show'                                           THEN 'no_show'
        WHEN f.status = 'cancelled' AND f.cancelled_at >= f.scheduled_at    THEN 'no_show'
        WHEN f.status = 'cancelled'
         AND f.cancelled_at > f.scheduled_at - INTERVAL 24 HOUR             THEN 'late_cancellation'
        WHEN f.status = 'cancelled'                                         THEN 'cancelled'
        WHEN f.status = 'booked' AND f.is_superseded                        THEN 'superseded'
        WHEN f.status = 'booked'
         AND f.scheduled_at + to_minutes(f.duration_minutes) <= as_of.synced_at THEN 'unresolved'
        WHEN f.status = 'booked'                                            THEN 'upcoming'
        ELSE 'unknown'
    END AS outcome,
    f.status = 'cancelled' AND f.cancelled_at >= f.scheduled_at AS is_cancelled_after_start,
    date_diff('hour', f.created_at, f.scheduled_at) / 24.0 AS lead_days,
    CASE
        WHEN date_diff('hour', f.created_at, f.scheduled_at) < 24      THEN '0-1 days'
        WHEN date_diff('hour', f.created_at, f.scheduled_at) < 3 * 24  THEN '1-3 days'
        WHEN date_diff('hour', f.created_at, f.scheduled_at) < 7 * 24  THEN '3-7 days'
        WHEN date_diff('hour', f.created_at, f.scheduled_at) < 14 * 24 THEN '7-14 days'
        ELSE '14+ days'
    END AS lead_time_bucket
FROM flagged AS f
CROSS JOIN as_of;
