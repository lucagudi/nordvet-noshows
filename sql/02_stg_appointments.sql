-- One row per appointment: the latest version we have received.
-- Raw holds every version (re-runs and overlapping windows fetch rows again).
CREATE OR REPLACE TABLE stg_appointments AS
WITH latest AS (
    SELECT payload
    FROM raw_appointments
    QUALIFY row_number() OVER (PARTITION BY id ORDER BY updated_at DESC, ingested_at DESC) = 1
),

typed AS (
    SELECT
        payload->>'id'                                     AS appointment_id,
        payload->>'clinic_id'                              AS clinic_id,
        payload->>'vet_id'                                 AS vet_id,
        payload->>'patient_ref'                            AS patient_ref,
        payload->>'service'                                AS service,
        payload->>'status'                                 AS status,
        CAST(payload->>'duration_minutes' AS INTEGER)      AS duration_minutes,
        CAST(payload->>'scheduled_at' AS TIMESTAMPTZ)      AS scheduled_at,
        CAST(payload->>'created_at' AS TIMESTAMPTZ)        AS created_at,
        CAST(payload->>'updated_at' AS TIMESTAMPTZ)        AS updated_at,
        CAST(payload->>'cancelled_at' AS TIMESTAMPTZ)      AS cancelled_at,
        CAST(payload->>'deleted_at' AS TIMESTAMPTZ)        AS deleted_at
    FROM latest
)

SELECT
    a.* EXCLUDE (deleted_at),
    -- Days and hours are reported in the clinic's own wall-clock time.
    timezone(c.timezone, a.scheduled_at)                   AS scheduled_local,
    CAST(timezone(c.timezone, a.scheduled_at) AS DATE)     AS scheduled_date
FROM typed AS a
LEFT JOIN stg_clinics AS c USING (clinic_id)
-- Deleted appointments are corrections in VetOne (mostly duplicate 'completed' rows).
WHERE a.deleted_at IS NULL;
