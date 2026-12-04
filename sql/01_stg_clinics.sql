-- Clinics as returned by the most recent sync.
CREATE OR REPLACE TABLE stg_clinics AS
SELECT
    payload->>'id'                       AS clinic_id,
    payload->>'name'                     AS clinic_name,
    payload->>'city'                     AS city,
    payload->>'country'                  AS country,
    payload->>'timezone'                 AS timezone,
    CAST(payload->>'active' AS BOOLEAN)  AS is_active,
    CAST(payload->>'opened_on' AS DATE)  AS opened_on
FROM raw_clinics
QUALIFY ingested_at = max(ingested_at) OVER ();
