# DataBridge

**Live:** https://databridge-ingest.onrender.com · **CI:** [![ci](https://github.com/Tamilselvan-19/databridge-ingest/actions/workflows/ci.yml/badge.svg)](https://github.com/Tamilselvan-19/databridge-ingest/actions/workflows/ci.yml)

Customer data ingestion, validation and loading. Reads CSV, JSON, Excel and paginated REST APIs,
rejects bad rows with a reason instead of failing silently, and upserts the rest into SQLite or
Postgres so reruns are safe.

Built as a small, inspectable alternative to a pile of one-off import scripts.

## What it does

- **Sources**: CSV, JSON, Excel (`.xlsx`), and paginated REST APIs.
- **Validation**: required fields, email format, signup date, plan, amount. Bad rows go to
  `data/rejects.csv` with one reason per row and the process exits non-zero.
- **Idempotent load**: `INSERT ... ON CONFLICT (external_id) DO UPDATE` for both SQLite and Postgres.
- **Retries**: 429/5xx responses retried with exponential backoff, honouring `Retry-After`.
- **Checkpoints**: a killed API pull resumes from the next page with `--resume`.
- **Structured logs**: one JSON object per line on stderr (`run_started`, `retry`, `page_fetched`,
  `validation_complete`, `load_complete`), ready for Render's log stream or any log shipper.
- **Run history**: every run is stored in `ingest_runs` and shown by `databridge report`,
  with per-run detail at `GET /runs/{run_id}`.
- **Stats and export**: `databridge stats` shows customer/run totals plus plan and country
  breakdowns; `databridge export` writes a filtered CSV. The demo page renders the same
  aggregates.
- **API**: FastAPI wrapper (`/health`, `/ingest`, `/runs`, `/stats`) for Render or any container host.

## Quickstart

```bash
py -3 -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

python -m databridge ingest sample_data/customers.csv --db data/dev.db
python -m databridge report --db data/dev.db
python -m databridge stats --db data/dev.db
python -m databridge export --db data/dev.db --out data/customers.csv --plan pro
pytest
```

Expected: `read=10 loaded=6 rejected=4`. Rejected rows are in `data/rejects.csv`:
a bad email, an impossible date, a duplicate `external_id`, and an unsupported plan.

### Other sources

```bash
# JSON
python -m databridge ingest sample_data/customers.json --db data/dev.db

# Excel
python -m databridge ingest exports/customers.xlsx --db data/dev.db

# Paginated REST API (expects {"data": [...]} or a bare list; page/page_size query params)
python -m databridge ingest "https://api.example.com/customers" --db data/dev.db

# Resume an interrupted API pull at the next page
python -m databridge ingest "https://api.example.com/customers" --resume

# Validate without touching the database; exits 1 if any row is rejected
python -m databridge validate sample_data/customers.csv
```

### Postgres

Any `--db` value starting with `postgres://` or `postgresql://` switches the backend:

```bash
python -m databridge ingest sample_data/customers.csv \
  --db "postgresql://user:pass@host:5432/databridge"
```

`DATABRIDGE_DB` works too, so the same command runs locally and on a host.

## HTTP API

```bash
uvicorn databridge.api:app --reload
```

Open http://127.0.0.1:8000 for the upload demo: drag in a CSV/JSON file or click
**Load sample CSV** to see the read/loaded/rejected summary and recent runs.

```bash
curl http://127.0.0.1:8000/health

curl -F "file=@sample_data/customers.csv" http://127.0.0.1:8000/ingest

curl "http://127.0.0.1:8000/runs?limit=5"

curl http://127.0.0.1:8000/stats

curl http://127.0.0.1:8000/runs/<run_id>

curl -O http://127.0.0.1:8000/sample.csv
```

`/health` runs a database `SELECT 1` and returns 503 when the backend is unreachable. `/stats`
returns totals plus plan and country breakdowns; `/runs/{run_id}` returns one run or 404.
`POST /ingest` accepts a multipart `file` (`.csv` or `.json`, 5 MB limit) or a form field
`source_url` pointing at a paginated API.

## Deploy on Render

The repo includes `render.yaml` (Blueprint) and a `Dockerfile`. The live instance is a Docker
web service on Render's free plan, deployed from `main` as a public Git repository. Public-repo
services do not auto-deploy, so redeploy from the Render dashboard after a push.

**Blueprint (recommended):** push this repo to GitHub, then in Render choose
**New → Blueprint**, pick the repo, and apply. Render reads `render.yaml` and creates the
web service with the health check and Python version already set.

**Manual:** New → Web Service → connect the repo →

- Runtime: Python
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn databridge.api:app --host 0.0.0.0 --port $PORT`
- Health check path: `/health`
- Env vars: `PYTHON_VERSION=3.12.7`, `DATABRIDGE_DB=/tmp/databridge.db`

The free plan has an ephemeral disk, so SQLite data resets on redeploy. For durable data,
create a Render Postgres instance and set `DATABRIDGE_DB` to its internal connection URL.

## Design notes

| Module | Responsibility |
| --- | --- |
| `sources.py` | Readers, pagination, retry/backoff |
| `validate.py` | Field normalisation, per-row reasons, batch dedupe |
| `load.py` | Schema, upserts, run records (SQLite/Postgres) |
| `pipeline.py` | Validate → upsert → write rejects → summary |
| `logging_utils.py` | JSON-lines events on stderr |
| `checkpoint.py` | Per-source JSON checkpoint for API pulls |
| `cli.py` | `ingest`, `validate`, `report`, `stats`, `export` |
| `api.py` | FastAPI app used on Render |

Validation reasons: `missing_<field>`, `invalid_email`, `invalid_signup_date`, `invalid_plan`,
`invalid_amount`, `duplicate_external_id`.

Limits worth knowing: batch dedupe keeps the first `external_id`; the API reader assumes
`page`/`page_size` query parameters and `data`/bare-list payloads, which covers the common
case but is intentionally not a universal connector.
