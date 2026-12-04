-- How concentrated no-shows are among patients who miss repeatedly (aggregate only, no patient list).
CREATE OR REPLACE VIEW rpt_repeat_no_shows AS
WITH per_patient AS (
    SELECT patient_ref, count(*) FILTER (WHERE outcome = 'no_show') AS no_shows
    FROM int_appointment_outcomes
    WHERE outcome IN ('attended', 'no_show')
    GROUP BY patient_ref
)

SELECT
    count(*) FILTER (WHERE no_shows >= 2)                             AS repeat_patients,
    count(*) FILTER (WHERE no_shows >= 1)                             AS patients_with_no_show,
    sum(no_shows) FILTER (WHERE no_shows >= 2) / sum(no_shows)        AS share_of_no_shows_from_repeaters
FROM per_patient;
