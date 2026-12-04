from datetime import date

from tests.conftest import appointment


def test_monday_report_covers_saturday(build):
    con = build(
        [appointment("sat", scheduled_at="2026-12-05T10:00+01:00", status="no_show")],
        synced_at="2026-12-07T05:00:00Z",
    )

    assert con.execute("SELECT report_date FROM rpt_context").fetchone()[0] == date(2026, 12, 5)


def test_scorecard_lists_active_clinics_only(build):
    con = build([appointment("a", scheduled_at="2026-12-03T10:00+01:00")])

    assert con.execute("SELECT clinic_id FROM rpt_clinic_scorecard").fetchall() == [("CL-1",)]
