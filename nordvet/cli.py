from __future__ import annotations

import argparse
import logging
import sys

from nordvet.api import VetOneClient
from nordvet.config import load_settings
from nordvet.db import connect
from nordvet.ingest import sync
from nordvet.report import render
from nordvet.transform import transform

log = logging.getLogger("nordvet")


def cmd_sync(args: argparse.Namespace) -> None:
    settings = load_settings()
    client = VetOneClient(settings.base_url, settings.client_id, settings.client_secret)
    with connect(settings.db_path) as con:
        sync(con, client, full=args.full)


def cmd_transform(args: argparse.Namespace) -> None:
    settings = load_settings(require_api=False)
    with connect(settings.db_path) as con:
        transform(con)


def cmd_report(args: argparse.Namespace) -> None:
    settings = load_settings(require_api=False)
    with connect(settings.db_path) as con:
        render(con, settings.output_dir)


def cmd_run(args: argparse.Namespace) -> None:
    cmd_sync(args)
    cmd_transform(args)
    cmd_report(args)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nordvet", description="Nordvet no-show pipeline")
    commands = parser.add_subparsers(dest="command", required=True)

    sync_parser = commands.add_parser("sync", help="fetch new and changed data from VetOne")
    sync_parser.add_argument("--full", action="store_true", help="re-pull all history instead of only changes")
    sync_parser.set_defaults(func=cmd_sync)

    commands.add_parser("transform", help="rebuild all models from the raw data (no API calls)").set_defaults(
        func=cmd_transform
    )
    commands.add_parser("report", help="render the morning report to the output folder").set_defaults(func=cmd_report)

    run_parser = commands.add_parser("run", help="sync, transform and report: the daily job")
    run_parser.add_argument("--full", action="store_true", help="re-pull all history before rebuilding")
    run_parser.set_defaults(func=cmd_run)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        args.func(args)
    except Exception:
        # A non-zero exit is what the scheduler alerts on.
        log.exception("%s failed", args.command)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
