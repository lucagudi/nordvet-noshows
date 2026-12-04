import re

from nordvet.report import render, trend_direction
from tests.conftest import appointment


def test_trend_direction():
    assert trend_direction([0.06, 0.05, 0.07, 0.06, 0.12, 0.13, 0.15, 0.14]) == "rising"
    assert trend_direction([0.20, 0.21, 0.19, 0.20, 0.21, 0.20, 0.19, 0.21]) == "steady"
    assert trend_direction([0.10, None]) == "steady"


def test_renders_report_with_provisional_banner(build, tmp_path):
    con = build([
        appointment("a", scheduled_at="2026-12-03T10:00+01:00", status="completed"),
        appointment("b", scheduled_at="2026-12-03T11:00+01:00", status="no_show"),
        appointment("c", scheduled_at="2026-12-03T12:00+01:00", status="booked"),
    ])

    html = render(con, tmp_path).read_text()

    assert "Thursday 3 December 2026" in html
    assert "1 of Thursday's appointments are not yet marked" in html
    assert "Test DK" in html
    assert (tmp_path / "report-2026-12-03.html").exists()


def test_no_provisional_notice_once_every_appointment_is_marked(build, tmp_path):
    con = build([
        appointment("a", scheduled_at="2026-12-03T10:00+01:00", status="completed"),
        appointment("b", scheduled_at="2026-12-03T11:00+01:00", status="no_show"),
    ])

    html = render(con, tmp_path).read_text()

    assert "Provisional" not in html


def test_report_is_self_contained(build, tmp_path):
    con = build([
        appointment("a", scheduled_at="2026-12-03T10:00+01:00", status="completed"),
        appointment("b", scheduled_at="2026-12-03T11:00+01:00", status="no_show"),
    ])

    html = render(con, tmp_path).read_text()

    assert html.count("data:font/woff2;base64,") == 2
    assert not re.search(r"""(src=|href=|url\()["']?https?://""", html)
