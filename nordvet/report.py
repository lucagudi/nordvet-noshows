"""Render the morning no-show report from the rpt_* views into one self-contained HTML file."""

from __future__ import annotations

import base64
import logging
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
from jinja2 import Environment, FileSystemLoader, select_autoescape

from nordvet.config import PROJECT_ROOT

log = logging.getLogger(__name__)

TEMPLATES_DIR = PROJECT_ROOT / "templates"
LOCAL_TZ = ZoneInfo("Europe/Copenhagen")
# Change in no-show rate between the first and last four of the eight weeks that counts as a trend.
TREND_THRESHOLD = 0.03


def rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    cursor = con.execute(sql)
    columns = [d[0] for d in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def trend_direction(weekly_rates: list[float | None] | None) -> str:
    rates = [r for r in weekly_rates or [] if r is not None]
    if len(rates) < 6:
        return "steady"
    change = mean(rates[-4:]) - mean(rates[:4])
    if change >= TREND_THRESHOLD:
        return "rising"
    if change <= -TREND_THRESHOLD:
        return "falling"
    return "steady"


def sparkline(values: list[float | None] | None, y_max: float, width: int = 96, height: int = 24) -> dict | None:
    """SVG coordinates for a small line chart; all clinics share one y-scale so lines are comparable."""
    points = [(i, v) for i, v in enumerate(values or []) if v is not None]
    if len(points) < 2 or not y_max:
        return None
    pad = 3
    step = (width - 2 * pad) / (len(values) - 1)
    coords = [(pad + i * step, height - pad - (v / y_max) * (height - 2 * pad)) for i, v in points]
    return {
        "points": " ".join(f"{x:.1f},{y:.1f}" for x, y in coords),
        "end": coords[-1],
        "width": width,
        "height": height,
    }


def build_context(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    ctx = rows(con, "SELECT * FROM rpt_context")[0]
    if ctx["report_date"] is None:
        raise RuntimeError("No appointment data to report on: run `sync` and `transform` first.")

    clinics = rows(con, "SELECT * FROM rpt_clinic_scorecard ORDER BY no_show_rate_28d DESC NULLS LAST")
    y_max = max((r for c in clinics for r in c["weekly_rates_8w"] or [] if r is not None), default=0)
    for clinic in clinics:
        clinic["trend"] = trend_direction(clinic["weekly_rates_8w"])
        clinic["spark"] = sparkline(clinic["weekly_rates_8w"], y_max)
    max_rate = max((c["no_show_rate_28d"] or 0 for c in clinics), default=0)

    daily = rows(con, f"""
        SELECT * FROM rpt_network_daily
        WHERE scheduled_date BETWEEN DATE '{ctx["window_start"]}' AND DATE '{ctx["report_date"]}'
        ORDER BY scheduled_date
    """)
    day = next(d for d in daily if d["scheduled_date"] == ctx["report_date"])
    window = {key: sum(d[key] for d in daily) for key in
              ("attended", "no_shows", "no_shows_cancelled_after_start", "no_show_minutes",
               "no_show_value_dkk", "late_cancellation_value_dkk", "unresolved")}
    window["no_show_rate"] = ratio(window["no_shows"], window["attended"] + window["no_shows"])
    window["days"] = len(daily)

    services = rows(con, "SELECT * FROM rpt_loss_by_service ORDER BY no_show_value_dkk DESC")
    drivers = {
        dimension: rows(con, f"""
            SELECT
                bucket,
                sum(no_shows) / sum(appointments) AS rate_all,
                sum(no_shows) FILTER (WHERE is_flagged_clinic)
                    / nullif(sum(appointments) FILTER (WHERE is_flagged_clinic), 0) AS rate_flagged,
                sum(no_shows) FILTER (WHERE NOT is_flagged_clinic)
                    / nullif(sum(appointments) FILTER (WHERE NOT is_flagged_clinic), 0) AS rate_other,
                sum(appointments) AS appointments
            FROM rpt_drivers
            WHERE dimension = '{dimension}'
            GROUP BY bucket
            ORDER BY min(sort_key), rate_all DESC
        """)
        for dimension in ("lead_time", "service")
    }
    driver_max = max((r[k] or 0 for d in drivers.values() for r in d for k in ("rate_flagged", "rate_other")), default=0)

    flagged = [c for c in clinics if c["is_flagged"]]
    lead = {r["bucket"]: r for r in drivers["lead_time"]}
    high_value = [s for s in services if s["service"] in ("surgery", "dental")]
    findings = {
        "flagged": flagged,
        "median": clinics[0]["network_median_rate_28d"] if clinics else None,
        "lead_short": lead.get("0-1 days"),
        "lead_long": lead.get("14+ days"),
        "high_value_share_of_value": ratio(sum(s["no_show_value_dkk"] for s in high_value),
                                           sum(s["no_show_value_dkk"] for s in services)),
        "high_value_share_of_no_shows": ratio(sum(s["no_shows"] for s in high_value),
                                              sum(s["no_shows"] for s in services)),
        "repeat": rows(con, "SELECT * FROM rpt_repeat_no_shows")[0],
        "after_start_share": ratio(window["no_shows_cancelled_after_start"], window["no_shows"]),
        # Spread across all vets points to a clinic process (booking, reminders) rather than individuals.
        "all_vets_above_median": bool(flagged) and rows(con, """
            SELECT bool_and(vet_rate > s.network_median_rate_28d) AS ok
            FROM (
                SELECT o.clinic_id, o.vet_id,
                       count(*) FILTER (WHERE o.outcome = 'no_show') / count(*) AS vet_rate
                FROM int_appointment_outcomes AS o, rpt_context AS c
                WHERE o.outcome IN ('attended', 'no_show')
                  AND o.scheduled_date BETWEEN c.window_start AND c.report_date
                GROUP BY ALL
            ) AS v
            JOIN rpt_clinic_scorecard AS s USING (clinic_id)
            WHERE s.is_flagged
        """)[0]["ok"],
        "history_start": rows(con, "SELECT min(scheduled_date) AS d FROM fct_clinic_day")[0]["d"],
    }

    return {
        "ctx": ctx,
        "synced_local": ctx["synced_at"].astimezone(LOCAL_TZ),
        "generated_local": datetime.now(LOCAL_TZ),
        "day": day,
        "window": window,
        "daily_spark": sparkline([d["no_show_rate"] for d in daily], max(d["no_show_rate"] or 0 for d in daily),
                                 width=160, height=32),
        "clinics": clinics,
        "max_rate": max_rate,
        "services": services,
        "service_max": max((s["no_show_value_dkk"] for s in services), default=0),
        "drivers": drivers,
        "driver_max": driver_max,
        "findings": findings,
        "prices": rows(con, "SELECT * FROM seed_service_prices ORDER BY assumed_price_dkk"),
    }


def _pct(value: float | None, digits: int = 1) -> str:
    return "–" if value is None else f"{value * 100:.{digits}f}%"


def _num(value: float | None) -> str:
    return "–" if value is None else f"{value:,.0f}"


def _font_data_uris() -> dict[str, str]:
    """Fonts are inlined so the report renders the same as an email attachment or offline."""
    return {
        path.stem: "data:font/woff2;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        for path in sorted((TEMPLATES_DIR / "fonts").glob("*.woff2"))
    }


def render(con: duckdb.DuckDBPyConnection, output_dir: Path) -> Path:
    env = Environment(loader=FileSystemLoader(TEMPLATES_DIR), autoescape=select_autoescape(["html", "j2"]))
    env.filters["pct"] = _pct
    env.filters["num"] = _num
    context = build_context(con)
    html = env.get_template("report.html.j2").render(**context, fonts=_font_data_uris())

    output_dir.mkdir(parents=True, exist_ok=True)
    latest = output_dir / "report.html"
    latest.write_text(html, encoding="utf-8")
    # Dated copy so past mornings stay available, e.g. to see how a provisional day settled.
    (output_dir / f"report-{context['ctx']['report_date']}.html").write_text(html, encoding="utf-8")
    log.info("Report for %s written to %s", context["ctx"]["report_date"], latest)
    return latest
