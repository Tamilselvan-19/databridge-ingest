from __future__ import annotations

import json
import sys
from pathlib import Path

import typer

from .checkpoint import Checkpoint
from .load import Store, StoreError
from .pipeline import run_ingest, write_rejects
from .sources import SourceError, load_source, read_api
from .validate import validate_batch

app = typer.Typer(add_completion=False, help="Ingest, validate and load customer data.")


def _is_api(source: str) -> bool:
    return source.lower().startswith(("http://", "https://"))


def _read(source: str, kind: str, resume: bool, checkpoint: Checkpoint) -> list[dict]:
    if _is_api(source):
        start_page = 1
        if resume and checkpoint.data.get("last_page"):
            start_page = int(checkpoint.data["last_page"]) + 1
            typer.echo(f"resuming at page {start_page}", err=True)
        return read_api(
            source,
            start_page=start_page,
            on_page=lambda page, total: checkpoint.save(last_page=page, processed=total),
        )
    return load_source(source, kind=kind)


@app.command()
def ingest(
    source: str = typer.Argument(..., help="File path or paginated REST API URL"),
    kind: str = typer.Option("auto", help="auto, csv, json, excel or api"),
    db: str = typer.Option(None, "--db", help="SQLite path or postgres:// URL"),
    rejects: str = typer.Option("data/rejects.csv", help="Where to write rejected rows"),
    resume: bool = typer.Option(False, help="Resume a paginated API pull"),
    limit: int = typer.Option(0, help="Only process the first N rows"),
    as_json: bool = typer.Option(False, "--json", help="Print the summary as JSON"),
):
    """Read a source, validate every row, then upsert into the database."""
    checkpoint = Checkpoint(source)
    store = Store(db)

    try:
        rows = _read(source, kind, resume, checkpoint)
        if limit:
            rows = rows[:limit]
        store.init()
        run_id = store.start_run(source)
        summary = run_ingest(rows, source, store, rejects_path=rejects)
        store.finish_run(run_id, summary)
        checkpoint.clear()
    except (SourceError, StoreError) as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    except FileNotFoundError as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    if as_json:
        typer.echo(json.dumps({"run_id": run_id, **summary.as_dict()}, indent=2))
    else:
        typer.echo(
            f"run {run_id}: read={summary.read} loaded={summary.loaded} "
            f"rejected={summary.rejected} skipped={summary.skipped} "
            f"in {summary.duration_s:.2f}s"
        )
        if summary.rejected:
            typer.echo(f"rejects written to {rejects}")


@app.command()
def validate(
    source: str = typer.Argument(...),
    kind: str = typer.Option("auto"),
    rejects: str = typer.Option("data/rejects.csv"),
):
    """Validate a source without writing anything to the database."""
    try:
        rows = load_source(source, kind=kind)
    except (SourceError, FileNotFoundError) as exc:
        typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    customers, bad = validate_batch(rows)
    if bad:
        write_rejects(rejects, bad)
    typer.echo(f"rows={len(rows)} valid={len(customers)} rejected={len(bad)}")
    if bad:
        raise typer.Exit(code=1)


@app.command()
def report(db: str = typer.Option(None, "--db"), limit: int = typer.Option(10)):
    """Show the most recent ingest runs."""
    store = Store(db)
    store.init()
    runs = store.recent_runs(limit)
    if not runs:
        typer.echo("no runs yet")
        return
    for run in runs:
        typer.echo(
            f"{run['started_at']}  {run['status']:<8} read={run['read']:<5} "
            f"loaded={run['loaded']:<5} rejected={run['rejected']:<4} {run['source']}"
        )
    typer.echo(f"customers in table: {store.count_customers()}")


if __name__ == "__main__":
    app()
