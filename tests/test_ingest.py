from datetime import date, datetime, timezone

import pytest

from nordvet.db import connect
from nordvet.ingest import OVERLAP, month_windows, sync


def appointment(id_, updated_at):
    return {"id": id_, "clinic_id": "CL-1", "status": "booked", "updated_at": updated_at}


class FakeClient:
    def __init__(self, pages, fail_after_pages=None):
        self.pages = pages
        self.fail_after_pages = fail_after_pages
        self.calls = []

    def clinics(self):
        return [{"id": "CL-1", "name": "Test"}]

    def appointment_pages(self, **filters):
        """Serves the scripted pages on the first call; later windows are empty."""
        self.calls.append(filters)
        pages, self.pages = self.pages, []
        for n, page in enumerate(pages):
            if self.fail_after_pages is not None and n >= self.fail_after_pages:
                raise RuntimeError("API went away")
            yield page


@pytest.fixture
def con():
    return connect(":memory:")


def test_month_windows_cover_range_inclusively():
    assert month_windows(date(2026, 9, 15), date(2026, 11, 3)) == [
        (date(2026, 9, 15), date(2026, 9, 30)),
        (date(2026, 10, 1), date(2026, 10, 31)),
        (date(2026, 11, 1), date(2026, 11, 3)),
    ]


def test_first_sync_is_full_then_incremental_from_watermark(con):
    first = FakeClient([[appointment("a", "2026-12-01T10:00:00Z")]])
    result = sync(con, first, today=date(2026, 9, 10))
    assert result.mode == "full"
    assert "date_from" in first.calls[0]

    second = FakeClient([[appointment("a", "2026-12-02T08:00:00Z")]])
    result = sync(con, second)
    assert result.mode == "incremental"
    expected_since = datetime(2026, 12, 1, 10, tzinfo=timezone.utc) - OVERLAP
    assert second.calls == [{"updated_since": expected_since}]
    assert con.execute("SELECT count(*) FROM raw_appointments").fetchone()[0] == 2


def test_failed_sync_leaves_no_partial_rows(con):
    client = FakeClient(
        [[appointment("a", "2026-12-01T10:00:00Z")], [appointment("b", "2026-12-03T10:00:00Z")]],
        fail_after_pages=1,
    )

    with pytest.raises(RuntimeError):
        sync(con, client, today=date(2026, 9, 10))

    assert con.execute("SELECT count(*) FROM raw_appointments").fetchone()[0] == 0
    assert con.execute("SELECT status FROM sync_runs").fetchone()[0] == "failed"
