"""Rebuild all models from the raw tables by running sql/*.sql in filename order."""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb

from nordvet.config import PROJECT_ROOT

log = logging.getLogger(__name__)

SQL_DIR = PROJECT_ROOT / "sql"
SEEDS_DIR = PROJECT_ROOT / "config"


def transform(con: duckdb.DuckDBPyConnection, sql_dir: Path = SQL_DIR, seeds_dir: Path = SEEDS_DIR) -> None:
    """Run in one transaction so the report never reads a half-rebuilt set of tables."""
    con.begin()
    try:
        for csv in sorted(seeds_dir.glob("*.csv")):
            con.execute(f"CREATE OR REPLACE TABLE seed_{csv.stem} AS SELECT * FROM read_csv(?, header = true)", [str(csv)])
        for path in sorted(sql_dir.glob("*.sql")):
            log.info("Building %s", path.stem)
            con.execute(path.read_text())
        con.commit()
    except Exception:
        con.rollback()
        raise
