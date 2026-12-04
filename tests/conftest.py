from datetime import datetime, timezone

import pytest

from nordvet.db import connect
from nordvet.ingest import _insert, ensure_schema
from nordvet.transform import transform

CLINICS = [
    {"id": "CL-1", "name": "Nordvet Test DK", "city": "Test", "country": "DK",
     "timezone": "Europe/Copenhagen", "active": True, "opened_on": "2020-01-01"},
    {"id": "CL-2", "name": "Nordvet Test SE", "city": "Test", "country": "SE",
     "timezone": "Europe/Stockholm", "active": False, "opened_on": "2020-01-01"},
]


def appointment(id_, *, status="completed", scheduled_at="2026-12-01T10:00+01:00",
                updated_at="2026-12-01T11:00:00Z", **extra):
    return {
        "id": id_, "clinic_id": "CL-1", "vet_id": "V1", "patient_ref": f"P-{id_}",
        "service": "consultation", "scheduled_at": scheduled_at, "duration_minutes": 20,
        "status": status, "created_at": "2026-11-20T09:00:00Z", "updated_at": updated_at,
        **extra,
    }


@pytest.fixture
def build():
    """Load raw appointments into an in-memory database and run all models."""
    def _build(appointments, synced_at="2026-12-04T05:00:00Z"):
        con = connect(":memory:")
        ensure_schema(con)
        _insert(con, "raw_clinics", CLINICS, "run-1", with_keys=False)
        _insert(con, "raw_appointments", appointments, "run-1", with_keys=True)
        finished = datetime.fromisoformat(synced_at.replace("Z", "+00:00")).astimezone(timezone.utc)
        con.execute(
            "INSERT INTO sync_runs (run_id, mode, started_at, finished_at, status) VALUES ('run-1', 'full', ?, ?, 'success')",
            [finished, finished],
        )
        transform(con)
        return con
    return _build
