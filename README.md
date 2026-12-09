# Nordvet no-shows: a first slice of the data platform

A daily pipeline that pulls bookings from the VetOne API and produces a one-page morning report: how each of Nordvet's 38 clinics did on no-shows yesterday, which clinics have a real problem, and what it costs.

<a href="docs/architecture.svg"><img src="docs/architecture.png" alt="Architecture: clinic front desks record appointments in VetOne; at 06:00 an Azure Container Apps Job syncs changes into DuckDB on Azure Files, rebuilds the SQL models and renders the report to Blob Storage; at 07:00 Power Automate emails it to Mette and posts it in Teams; Azure Monitor alerts IT if a run fails" width="900"></a>

The diagram shows where each piece runs on Azure, who uses the output and what happens on a normal day (numbered steps). Click it for the full-resolution SVG.

The report is one self-contained HTML file (fonts included) that renders the same in a browser, as an email attachment or printed. The screenshot below is from the 3 December 2026 run:

<a href="docs/report.png"><img src="docs/report.png" alt="Morning no-show report: network numbers, clinic scorecard, findings, cost and driver charts" width="720"></a>

## How to run it

Requires Python 3.11+.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # fill in the VetOne URL and credentials provided by Heyra

python -m nordvet run         # sync + transform + report → output/report.html
open output/report.html
```

The first run backfills all history (about 2 minutes, ~66k appointments). Later runs fetch only what changed and take about a second.

| Command | What it does |
|---|---|
| `python -m nordvet run` | The daily job: `sync`, then `transform`, then `report`. Exits non-zero on failure. |
| `python -m nordvet sync [--full]` | Fetch new and changed data. `--full` re-pulls all history to reconcile. |
| `python -m nordvet transform` | Rebuild every model from the raw data. Makes no API calls. |
| `python -m nordvet report` | Render `output/report.html`, plus a dated copy. |
| `pytest` | Tests for the API client, ingest, every outcome rule and the report. |

Or in a container (this is how it would run in Azure):

```bash
docker build -t nordvet-noshows .
docker run --rm --env-file .env -v "$PWD/data:/data" nordvet-noshows
```

## How it works

| Layer | Where | What |
|---|---|---|
| Extract | `nordvet/api.py` | VetOne client: token refresh, retries on 429 (honours `Retry-After`) and 5xx, cursor pagination |
| Load | `nordvet/ingest.py` | Appends every API response untouched to `raw_appointments` and `raw_clinics`, and logs runs in `sync_runs`. Each run is one transaction. |
| Staging | `sql/01–02` | Latest version of each appointment, deleted rows removed, dates in the clinic's local time |
| Logic | `sql/03` | What happened to each slot: attended, no-show, late cancellation and so on (rules below) |
| Fact | `sql/04` | `fct_clinic_day`: counts, vet minutes and estimated value per clinic per day |
| Report | `sql/05–10`, `nordvet/report.py`, `templates/` | Views for the report and the HTML page |

**Incremental sync.** Each run asks for rows with `updated_since` = the newest `updated_at` already stored, minus one hour. New versions show up in the API a few minutes after their `updated_at`, so the overlap catches rows written while the previous run was paging. Re-fetched rows are harmless: staging keeps only the latest version of each appointment.

**Why keep raw JSON untouched?** VetOne adds fields over time (see its changelog). Any model can be rebuilt or fixed without calling the client's production API again, and the raw layer is an audit trail.

## What the API does that the docs don't say

Found by profiling the live API before building:

- **No-shows are recorded late**: a median of about 25 hours after the appointment, sometimes up to 5 days. Yesterday's numbers are therefore provisional, and the report says so.
- **About 20% of cancellations happen after the appointment start.** In practice these are no-shows that the front desk cleared as cancellations.
- **Deleted appointments only appear with `include_deleted=true`.** Without it, a deleted appointment would stay in our copy for ever.
- Pages are capped at 500 rows, whatever `limit` says. A call without filters returns only the last 7 days.
- The API rate-limits (429 with `Retry-After`) and returns occasional `500 temporary error` responses.
- A re-booking sometimes creates a new appointment and leaves the old one stuck as `booked`.
- History starts on 2026-09-03. Ystad (CL-420) is inactive and has no appointments after 2026-10-08, so it is left out of the 38-clinic view but kept in history.
- There are no prices or revenue fields.

## Decisions and assumptions

**What happened to an appointment** (`sql/03_int_appointment_outcomes.sql`):

| Outcome | Rule |
|---|---|
| attended | `completed` |
| no-show | `no_show`, or `cancelled` with `cancelled_at` at or after the start time |
| late cancellation | cancelled less than 24 h before the start. The slot is usually lost, but this is not a no-show. |
| cancelled | cancelled earlier; the slot could be rebooked |
| unresolved | still `booked` after the appointment ended; shown as "not yet marked" |
| superseded | stale `booked` copy of a slot that a newer record for the same patient replaced; excluded |
| unknown | any new status VetOne introduces: surfaced, never silently dropped |

- **No-show rate** = no-shows ÷ (attended + no-shows). Counting cancellations after the start raises the network rate from 8.5% to 10.1% over the full history. The report shows that part separately.
- **"Yesterday"** is the last day with appointments before today, in Copenhagen time. Clinics are closed on Sundays, so Monday's report covers Saturday.
- **Clinics are judged on 28 days, not one.** A clinic sees only 20–60 appointments a day. A clinic is flagged when its 28-day rate is at least 1.5× the network median.
- **Money is an estimate.** Lost value = no-show slots × an *assumed* price per service (`config/service_prices.csv`), with Swedish clinics in the same DKK values. It is an upper bound, because some lost slots get filled by walk-ins. Nordvet should replace the prices with real ones.
- **"Unresolved" is measured against the last successful sync, not the wall clock**, so rebuilding on the same data always gives the same numbers.
- **Patient-level data never leaves the database.** The report shows only aggregates, such as how many patients repeatedly miss appointments, never who they are.

## What I left out on purpose

- **Real-time.** VetOne itself records no-shows a day or more late, so a real-time feed would cost more and show Mette nothing new. A daily run at 06:00 matches how the data settles and how she works.
- **An orchestrator (Airflow, Data Factory), dbt or a warehouse.** One job, ten SQL files and a single DuckDB file are enough here, and a two-person IT team can run them. The SQL is plain and dbt-shaped, so moving to dbt later is mechanical.
- **Power BI.** A static page arrives by email and needs no licences or gateway. Power BI becomes worth it once there is more than one source and people want to slice the data themselves.
- **Patient-level outreach lists** (e.g. "remind these repeat no-showers"). Useful, but they need a GDPR review first.
- **Forecasting no-shows per appointment.** The lead-time pattern suggests it would work. It's a sensible second slice once reminders have been tried.
- **Infrastructure as code and CI.** For production I would add a Bicep template and a GitHub Actions workflow that runs the tests and builds the image.

## Where it runs for Nordvet

Nordvet is on Microsoft 365 and Azure, so:

| Need | Azure service |
|---|---|
| Run the job daily at 06:00 | **Azure Container Apps Job** (cron trigger) running this container. It scales to zero between runs. |
| Keep the DuckDB file between runs | **Azure Files** share mounted at `/data`. A single writer once a day, so no database server is needed. |
| Credentials | **Key Vault**, read by the job's managed identity. Nothing is in code or in the image. |
| Deliver the report | The job writes `report.html` to Blob Storage or SharePoint, and a **Power Automate** flow emails it to Mette and posts it in a Teams channel at 07:00. |
| Know when it breaks | An **Azure Monitor alert** on a failed job execution emails Emil. A failed run sends no report, so a missing email is itself a signal. |

**Running it** (Emil's team): one container job, one storage account, one alert. Re-running is "Start job" in the portal. Data problems are fixed with `sync --full`, which reconciles everything and is safe to repeat.

**Cost**: about one minute of compute a day, which fits within the Container Apps free monthly grant, plus a few kroner of storage. Expect well under 100 DKK a month. Over the last 28 days, no-shows took an estimated 1.5M DKK of booked time.

## What the data shows (data up to Thursday 3 December 2026)

The live report computes these figures every day; this is the snapshot from when it was built.

1. **Five clinics stand out against a network median of 9.4% (28 days):**
   - Three are consistently high: **Aarhus C (23.5%), Hillerød (22.0%) and København V (20.5%)** have been at about 2–3× the network every week since September.
   - **Odense C (16.7%) has been rising**: from about 6% in September to about 20% in the last two weeks. This is exactly the problem Mette says she only hears about when someone complains.
   - **Halmstad (16.5%)** is noisy but has been high recently.
   - Every vet in these clinics is above the network median, so this points to how the clinic books and reminds, not to individual vets.
2. **Booking lead time is the strongest driver.** Appointments booked less than a day ahead are missed 4% of the time; booked 14+ days ahead, 19%, and 36% in the flagged clinics. Reminders for long-lead bookings are the cheapest thing to try first.
3. **Surgery and dental are rarely missed but expensive.** They are 12% of no-shows but 46% of the estimated value lost. Deposits or confirmation calls are worth considering for them.
4. **Repeat no-shows are concentrated.** 668 patients have missed two or more appointments since September, and they account for 24% of all no-shows.
5. **No-shows are recorded inconsistently.** 17% of no-shows were entered as cancellations after the start time. One clear rule for the front desks would make VetOne's own figures trustworthy.
6. **Scale.** Over the last 28 days no-shows cost about 640 vet hours, worth roughly 1.5M DKK at the assumed prices.

## If the situation changed

- **Real decisions needed during the day** (e.g. filling a slot when someone doesn't show): run the same job every 15 minutes. The incremental sync already supports it. Streaming would only make sense if VetOne offered webhooks.
- **More sources** (finance, staffing, a second practice system): move storage to Azure SQL or Fabric, models to dbt, and the report to Power BI. The raw → staging → fact layers carry over unchanged.
- **Several users editing data, or an app with logins**: that needs a real database server (Azure SQL or Azure Database for PostgreSQL) instead of a DuckDB file.
- **Nordvet wants per-patient action**: add a reminder or outreach list after a GDPR review, then measure whether no-show rates fall in the clinics that use it.
