import pytest

from tests.conftest import appointment

SLOT = "2026-12-01T10:00+01:00"


def outcome_of(build, **fields):
    con = build([appointment("a", **{"scheduled_at": SLOT, **fields})])
    return con.execute("SELECT outcome FROM int_appointment_outcomes").fetchone()[0]


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"status": "completed"}, "attended"),
        ({"status": "no_show"}, "no_show"),
        ({"status": "cancelled", "cancelled_at": "2026-12-01T09:20:00Z"}, "no_show"),
        ({"status": "cancelled", "cancelled_at": "2026-11-30T15:00:00Z"}, "late_cancellation"),
        ({"status": "cancelled", "cancelled_at": "2026-11-25T15:00:00Z"}, "cancelled"),
        ({"status": "booked"}, "unresolved"),
        ({"status": "booked", "scheduled_at": "2026-12-10T10:00+01:00"}, "upcoming"),
    ],
)
def test_classifies_outcomes(build, fields, expected):
    assert outcome_of(build, **fields) == expected


def test_unresolved_is_relative_to_last_sync_not_wall_clock(build):
    con = build([appointment("a", status="booked")], synced_at="2026-12-01T08:00:00Z")

    assert con.execute("SELECT outcome FROM int_appointment_outcomes").fetchone()[0] == "upcoming"


def test_stale_booking_superseded_by_rebooking(build):
    stale = appointment("old", status="booked", scheduled_at=SLOT, patient_ref="P1")
    rebooked = appointment("new", status="completed", scheduled_at=SLOT, patient_ref="P1")
    con = build([stale, rebooked])

    outcomes = dict(con.execute("SELECT appointment_id, outcome FROM int_appointment_outcomes").fetchall())
    assert outcomes == {"old": "superseded", "new": "attended"}


def test_unknown_status_is_surfaced_not_dropped(build):
    assert outcome_of(build, status="rescheduled") == "unknown"
