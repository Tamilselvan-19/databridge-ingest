from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from databridge.cli import app

runner = CliRunner()
SAMPLE = Path(__file__).resolve().parents[1] / "sample_data" / "customers.csv"


def test_cli_ingest_creates_database_and_writes_rejects(tmp_path):
    db = tmp_path / "cli.db"
    rejects = tmp_path / "rejects.csv"
    result = runner.invoke(
        app,
        ["ingest", str(SAMPLE), "--db", str(db), "--rejects", str(rejects)],
    )
    assert result.exit_code == 0, result.output
    assert "read=10 loaded=6 rejected=4" in result.output
    assert rejects.exists()
    assert db.exists()


def test_cli_report_lists_the_run(tmp_path):
    db = tmp_path / "cli.db"
    runner.invoke(app, ["ingest", str(SAMPLE), "--db", str(db), "--rejects", str(tmp_path / "r.csv")])
    result = runner.invoke(app, ["report", "--db", str(db)])
    assert result.exit_code == 0
    assert "success" in result.output
    assert "customers in table: 6" in result.output


def test_cli_validate_exits_non_zero_on_bad_file():
    bad = SAMPLE.parent / "customers_bad.csv"
    result = runner.invoke(app, ["validate", str(bad)])
    assert result.exit_code == 1
    assert "missing required columns" in result.output
