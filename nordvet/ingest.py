"""Land VetOne data in DuckDB as append-only raw tables.

Every sync appends what the API returned, untouched, with the run that fetched it.
The staging models pick the latest version of each appointment, so a re-run or an
overlapping window never creates duplicates, and the models can be rebuilt at any
time without calling the API again.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import duckdb

from nordvet.api import VetOneClient

log = logging.getLogger(__name__)

# VetOne holds no appointments before 2026-09-03.
HISTORY_START = date(2026, 9, 1)
FUTURE_DAYS = 120
# Re-read the last hour of changes each run to cover rows committed while the previous run was paging.
OVERLAP = timedelta(hours=1)
LOCAL_TZ = ZoneInfo("Europe/Copenhagen")

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_clinics (
    payload JSON,
    run_id VARCHAR,
    ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS raw_appointments (
    id VARCHAR,
    updated_at TIMESTAMPTZ,
    payload JSON,
    run_id VARCHAR,
    ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS sync_runs (
    run_id VARCHAR PRIMARY KEY,
    mode VARCHAR,
    updated_since TIMESTAMPTZ,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    clinics INTEGER,
    appointment_rows INTEGER,
    status VARCHAR,
    error VARCHAR
);
"""


@dataclass
class SyncResult:
    run_id: str
    mode: str
    clinics: int
    appointment_rows: int


def ensure_schema(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(SCHEMA)


def month_windows(start: date, end: date) -> list[tuple[date, date]]:
    """Split [start, end] into calendar-month windows (both ends inclusive, as the API treats them)."""
    windows = []
    window_start = start
    while window_start <= end:
        next_month = (window_start.replace(day=1) + timedelta(days=32)).replace(day=1)
        window_end = min(next_month - timedelta(days=1), end)
        windows.append((window_start, window_end))
        window_start = window_end + timedelta(days=1)
    return windows


def watermark(con: duckdb.DuckDBPyConnection) -> datetime | None:
    return con.execute("SELECT max(updated_at) FROM raw_appointments").fetchone()[0]


def sync(
    con: duckdb.DuckDBPyConnection,
    client: VetOneClient,
    *,
    full: bool = False,
    today: date | None = None,
) -> SyncResult:
    """Fetch clinics and appointments into the raw tables.

    Incremental by default (changes since the last successful run); falls back
    to a full pull when the database is empty or when `full` is set. A run is
    all-or-nothing, so a failure never moves the watermark past rows we missed.
    """
    ensure_schema(con)
    today = today or datetime.now(LOCAL_TZ).date()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:6]
    started_at = datetime.now(timezone.utc)

    last = None if full else watermark(con)
    mode = "full" if last is None else "incremental"
    since = None if last is None else last - OVERLAP

    con.execute(
        "INSERT INTO sync_runs (run_id, mode, updated_since, started_at, status) VALUES (?, ?, ?, ?, 'running')",
        [run_id, mode, since, started_at],
    )
    log.info("Sync %s started (%s%s)", run_id, mode, f", updated since {since}" if since else "")

    con.begin()
    try:
        clinics = client.clinics()
        _insert(con, "raw_clinics", clinics, run_id, with_keys=False)

        rows = 0
        if mode == "full":
            for window_start, window_end in month_windows(HISTORY_START, today + timedelta(days=FUTURE_DAYS)):
                for page in client.appointment_pages(date_from=window_start, date_to=window_end):
                    rows += _insert(con, "raw_appointments", page, run_id, with_keys=True)
                log.info("Fetched %s to %s (%d rows so far)", window_start, window_end, rows)
        else:
            for page in client.appointment_pages(updated_since=since):
                rows += _insert(con, "raw_appointments", page, run_id, with_keys=True)
        con.commit()
    except Exception as exc:
        con.rollback()
        con.execute(
            "UPDATE sync_runs SET status = 'failed', finished_at = ?, error = ? WHERE run_id = ?",
            [datetime.now(timezone.utc), str(exc)[:500], run_id],
        )
        log.error("Sync %s failed: %s", run_id, exc)
        raise

    con.execute(
        """UPDATE sync_runs SET status = 'success', finished_at = ?, clinics = ?, appointment_rows = ?
           WHERE run_id = ?""",
        [datetime.now(timezone.utc), len(clinics), rows, run_id],
    )
    log.info("Sync %s finished: %d clinics, %d appointment rows", run_id, len(clinics), rows)
    return SyncResult(run_id, mode, len(clinics), rows)


def _insert(con: duckdb.DuckDBPyConnection, table: str, records: list[dict], run_id: str, *, with_keys: bool) -> int:
    if not records:
        return 0
    payloads = [json.dumps(r, ensure_ascii=False) for r in records]
    ingested_at = datetime.now(timezone.utc)
    if with_keys:
        con.execute(
            f"""INSERT INTO {table} (id, updated_at, payload, run_id, ingested_at)
                SELECT p->>'id', CAST(p->>'updated_at' AS TIMESTAMPTZ), p, ?, ?
                FROM (SELECT unnest(CAST(? AS JSON[])) AS p)""",
            [run_id, ingested_at, payloads],
        )
    else:
        con.execute(
            f"""INSERT INTO {table} (payload, run_id, ingested_at)
                SELECT p, ?, ? FROM (SELECT unnest(CAST(? AS JSON[])) AS p)""",
            [run_id, ingested_at, payloads],
        )
    return len(records)
