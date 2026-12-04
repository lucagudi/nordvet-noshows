from tests.conftest import appointment


def test_aggregates_outcomes_minutes_and_value(build):
    con = build([
        appointment("a", status="completed"),
        appointment("b", status="no_show", service="surgery", duration_minutes=90),
        appointment("c", status="cancelled", cancelled_at="2026-12-01T09:30:00Z"),
        appointment("d", status="cancelled", cancelled_at="2026-11-30T20:00:00Z"),
        appointment("e", status="booked"),
    ])

    row = con.execute("""
        SELECT attended, no_shows, no_shows_cancelled_after_start, late_cancellations,
               unresolved, no_show_minutes, no_show_value_dkk
        FROM fct_clinic_day
    """).fetchone()

    assert row == (1, 2, 1, 1, 1, 90 + 20, 5000 + 600)
