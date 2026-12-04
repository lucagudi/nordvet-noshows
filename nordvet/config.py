from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    base_url: str
    client_id: str
    client_secret: str
    data_dir: Path
    output_dir: Path

    @property
    def db_path(self) -> Path:
        return self.data_dir / "nordvet.duckdb"


def load_settings(require_api: bool = True) -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")
    env = {key: os.environ.get(key, "") for key in ("VETONE_BASE_URL", "VETONE_CLIENT_ID", "VETONE_CLIENT_SECRET")}
    missing = [key for key, value in env.items() if not value]
    if require_api and missing:
        raise SystemExit(f"Missing {', '.join(missing)}: copy .env.example to .env and fill it in.")
    return Settings(
        base_url=env["VETONE_BASE_URL"],
        client_id=env["VETONE_CLIENT_ID"],
        client_secret=env["VETONE_CLIENT_SECRET"],
        data_dir=Path(os.environ.get("NORDVET_DATA_DIR") or PROJECT_ROOT / "data"),
        output_dir=Path(os.environ.get("NORDVET_OUTPUT_DIR") or PROJECT_ROOT / "output"),
    )
