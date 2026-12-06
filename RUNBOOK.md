# Runbook

Operational notes for DataBridge. Keep this next to the deploy, not in someone's head.

## First response to a failed run

1. Look at the summary line: `read`, `loaded`, `rejected`, `skipped`.
2. `rejected > 0` is a data problem, not an outage. Open `data/rejects.csv`; each row has
   `reasons` and the original `raw` JSON.
3. `loaded < read - rejected` means rows were dropped as in-batch duplicates
   (`duplicate_external_id`).
4. A non-zero exit with `error:` and no summary means the source or database failed before
   validation. The message names the file, URL or backend.

## Re-run a failed load

The load is idempotent, so the safe move is to run it again:

```bash
python -m databridge ingest <same source> --db <same database>
```

Rows already loaded are updated in place; nothing is duplicated. Do **not** delete the
`customers` table as a first step.

## Fix and reload rejected rows

1. Export the rejects: `data/rejects.csv` (written on every run that has rejects).
2. Correct the source rows in the upstream export.
3. Re-run the same command. The rejects file is overwritten each run, so a clean run leaves
   only the header.

If only some rows should be retried, build a small CSV from the rejects' `raw` column, fix it,
and ingest that file.

## Resume an interrupted API pull

API pulls checkpoint after each page in `.databridge/checkpoint_<hash>.json`.

```bash
python -m databridge ingest "https://api.example.com/customers" --resume
```

It starts at the page after the last completed one. The checkpoint is deleted after a
successful run. If the checkpoint looks wrong, delete the file and rerun from page 1 —
upserts make that harmless.

## Inspect run history

```bash
python -m databridge report --db data/dev.db
```

Or over HTTP: `GET /runs?limit=20`. Each record has start/finish time, counts, status and
source. Fetch one run with `GET /runs/{run_id}`.

## Profile and export data

```bash
python -m databridge stats --db data/dev.db
python -m databridge export --db data/dev.db --out data/customers.csv
python -m databridge export --db data/dev.db --out data/pro.csv --plan pro --country IN
```

`stats` prints customer/run totals, plan and country breakdowns, and the latest run. `export`
writes the selected customers to CSV with the original columns. The demo page at `/` shows the
same aggregate stats; the JSON is at `GET /stats`.

## Render specifics

- Health check: `GET /health` should return `{"status":"ok",...}`. It now runs a database
  `SELECT 1`; a 503 means the app started but the database is unreachable. Check the Render
  logs and `DATABRIDGE_DB`.
- Free plan: `DATABRIDGE_DB=/tmp/databridge.db` is wiped on redeploy. That is fine for a
  demo; for real data attach Render Postgres and set `DATABRIDGE_DB` to the internal URL.
- After changing env vars, Render redeploys automatically. Verify with `/health` and a small
  upload to `/ingest`.

## Database notes

- SQLite: one file, created on first use. Back it up by copying the file while no run is
  active.
- Postgres: schema is created with `CREATE TABLE IF NOT EXISTS` on startup. No migration tool
  yet; column changes need a manual `ALTER TABLE`.
- `customers.external_id` is the natural key. Changing it creates a new row rather than
  updating the old one.

## Escalation checklist

- Source unreachable: check the URL, credentials and whether the API changed its page shape.
- Repeated 429s: lower the page size or ask the provider for a higher rate limit; the reader
  already backs off and honours `Retry-After`.
- Database locked (SQLite): make sure two ingest runs are not writing at the same time.
- Wrong row count: compare `read` with the source's own count before assuming a loader bug.
