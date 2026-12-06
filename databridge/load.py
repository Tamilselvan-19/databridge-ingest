from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .models import Customer, Summary

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    external_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    email       TEXT NOT NULL,
    signup_date TEXT NOT NULL,
    country     TEXT,
    plan        TEXT NOT NULL,
    amount      REAL NOT NULL DEFAULT 0,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ingest_runs (
    id          TEXT PRIMARY KEY,
    source      TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    read        INTEGER NOT NULL DEFAULT 0,
    loaded      INTEGER NOT NULL DEFAULT 0,
    rejected    INTEGER NOT NULL DEFAULT 0,
    skipped     INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL
);
"""

POSTGRES_SCHEMA = SQLITE_SCHEMA.replace("REAL", "DOUBLE PRECISION")

UPSERT = """
INSERT INTO customers
    (external_id, name, email, signup_date, country, plan, amount, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (external_id) DO UPDATE SET
    name = excluded.name,
    email = excluded.email,
    signup_date = excluded.signup_date,
    country = excluded.country,
    plan = excluded.plan,
    amount = excluded.amount,
    updated_at = excluded.updated_at
"""


class StoreError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """SQLite by default, Postgres when the URL starts with postgres://."""

    def __init__(self, url: str | None = None):
        self.url = url or os.getenv("DATABRIDGE_DB") or "data/databridge.db"
        self.is_postgres = self.url.startswith(("postgres://", "postgresql://"))
        if not self.is_postgres:
            Path(self.url).parent.mkdir(parents=True, exist_ok=True)

    def _connect(self):
        if self.is_postgres:
            try:
                import psycopg
                from psycopg.rows import dict_row
            except ImportError as exc:  # pragma: no cover
                raise StoreError("psycopg is not installed") from exc
            return psycopg.connect(self.url, row_factory=dict_row)
        connection = sqlite3.connect(self.url)
        connection.row_factory = sqlite3.Row
        return connection

    def _sql(self, statement: str) -> str:
        if self.is_postgres:
            return statement.replace("?", "%s")
        return statement

    def init(self) -> None:
        schema = POSTGRES_SCHEMA if self.is_postgres else SQLITE_SCHEMA
        connection = self._connect()
        try:
            if self.is_postgres:
                with connection.cursor() as cursor:
                    for statement in schema.split(";"):
                        if statement.strip():
                            cursor.execute(statement)
            else:
                connection.executescript(schema)
            connection.commit()
        finally:
            connection.close()

    def upsert_many(self, customers: list[Customer]) -> int:
        if not customers:
            return 0
        rows = [
            (
                c.external_id,
                c.name,
                c.email,
                c.signup_date.isoformat(),
                c.country,
                c.plan,
                c.amount,
                _now(),
            )
            for c in customers
        ]
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.executemany(self._sql(UPSERT), rows)
            connection.commit()
        return len(rows)

    def start_run(self, source: str) -> str:
        run_id = uuid.uuid4().hex[:12]
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                self._sql(
                    "INSERT INTO ingest_runs (id, source, started_at, status) VALUES (?, ?, ?, ?)"
                ),
                (run_id, source, _now(), "running"),
            )
            connection.commit()
        return run_id

    def finish_run(self, run_id: str, summary: Summary, status: str = "success") -> None:
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                self._sql(
                    """UPDATE ingest_runs
                       SET finished_at = ?, read = ?, loaded = ?, rejected = ?,
                           skipped = ?, status = ?
                       WHERE id = ?"""
                ),
                (
                    _now(),
                    summary.read,
                    summary.loaded,
                    summary.rejected,
                    summary.skipped,
                    status,
                    run_id,
                ),
            )
            connection.commit()

    def recent_runs(self, limit: int = 20) -> list[dict]:
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                self._sql("SELECT * FROM ingest_runs ORDER BY started_at DESC LIMIT ?"),
                (limit,),
            )
            return [dict(row) for row in cursor.fetchall()]

    def count_customers(self) -> int:
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute("SELECT COUNT(*) AS n FROM customers")
            row = cursor.fetchone()
            if isinstance(row, (sqlite3.Row, dict)):
                return int(row["n"])
            return int(row[0])

    def get_run(self, run_id: str) -> dict | None:
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(self._sql("SELECT * FROM ingest_runs WHERE id = ?"), (run_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def stats(self) -> dict:
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute("SELECT COUNT(*) AS n FROM customers")
            customers = int(cursor.fetchone()["n"])

            cursor.execute(
                "SELECT COUNT(*) AS runs, COALESCE(SUM(loaded), 0) AS loaded, "
                "COALESCE(SUM(rejected), 0) AS rejected FROM ingest_runs"
            )
            totals = cursor.fetchone()

            cursor.execute(
                "SELECT plan, COUNT(*) AS n FROM customers "
                "GROUP BY plan ORDER BY n DESC, plan"
            )
            by_plan = {row["plan"]: int(row["n"]) for row in cursor.fetchall()}

            cursor.execute(
                "SELECT COALESCE(country, 'Unknown') AS country, COUNT(*) AS n "
                "FROM customers GROUP BY COALESCE(country, 'Unknown') "
                "ORDER BY n DESC, country"
            )
            by_country = {row["country"]: int(row["n"]) for row in cursor.fetchall()}

            cursor.execute(
                self._sql("SELECT * FROM ingest_runs ORDER BY started_at DESC LIMIT ?"),
                (1,),
            )
            row = cursor.fetchone()
            last_run = dict(row) if row else None

        return {
            "customers": customers,
            "runs": int(totals["runs"]),
            "loaded": int(totals["loaded"]),
            "rejected": int(totals["rejected"]),
            "by_plan": by_plan,
            "by_country": by_country,
            "last_run": last_run,
        }

    def list_customers(self, plan: str | None = None, country: str | None = None) -> list[dict]:
        query = (
            "SELECT external_id, name, email, signup_date, country, plan, amount "
            "FROM customers"
        )
        clauses: list[str] = []
        params: list[str] = []
        if plan:
            clauses.append("plan = ?")
            params.append(plan.lower())
        if country:
            clauses.append("country = ?")
            params.append(country.upper())
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY external_id"

        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(self._sql(query), tuple(params))
            return [dict(row) for row in cursor.fetchall()]

    def ping(self) -> None:
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchone()
