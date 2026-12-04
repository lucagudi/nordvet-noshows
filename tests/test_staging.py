from datetime import date

from tests.conftest import appointment


def test_keeps_latest_version_per_appointment(build):
    con = build([
        appointment("a", status="booked", updated_at="2026-11-20T09:00:00Z"),
        appointment("a", status="no_show", updated_at="2026-12-02T07:00:00Z"),
    ])

    assert con.execute("SELECT status FROM stg_appointments").fetchall() == [("no_show",)]


def test_drops_deleted_appointments(build):
    con = build([
        appointment("a"),
        appointment("b", deleted_at="2026-12-01T12:00:00Z"),
    ])

    assert con.execute("SELECT appointment_id FROM stg_appointments").fetchall() == [("a",)]


def test_local_date_follows_clinic_timezone(build):
    con = build([appointment("a", scheduled_at="2026-12-01T00:30+01:00")])

    assert con.execute("SELECT scheduled_date FROM stg_appointments").fetchone()[0] == date(2026, 12, 1)
