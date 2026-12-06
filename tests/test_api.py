from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient

from databridge.api import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABRIDGE_DB", str(tmp_path / "api.db"))
    monkeypatch.setenv("DATABRIDGE_REJECTS", str(tmp_path / "rejects.csv"))
    with TestClient(app) as test_client:
        yield test_client


def _csv_bytes(rows: list[list[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["external_id", "name", "email", "signup_date", "country", "plan", "amount"]
    )
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["backend"] == "sqlite"


def test_index_page_has_upload_demo(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "DataBridge" in response.text
    assert "Ingest a file" in response.text
    assert "/sample.csv" in response.text


def test_sample_csv_is_downloadable(client):
    response = client.get("/sample.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "external_id" in response.text


def test_ingest_csv_upload(client):
    payload = _csv_bytes(
        [
            ["C-1", "Meera", "meera@example.com", "2026-01-14", "IN", "pro", "49"],
            ["C-2", "Arun", "bad-email", "2026-01-15", "IN", "free", "0"],
        ]
    )
    response = client.post(
        "/ingest", files={"file": ("customers.csv", payload, "text/csv")}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["read"], body["loaded"], body["rejected"]) == (2, 1, 1)

    runs = client.get("/runs").json()
    assert runs["customers"] == 1
    assert runs["runs"][0]["source"] == "customers.csv"


def test_ingest_rejects_wrong_file_type(client):
    response = client.post(
        "/ingest", files={"file": ("customers.txt", b"hello", "text/plain")}
    )
    assert response.status_code == 415


def test_ingest_requires_input(client):
    assert client.post("/ingest").status_code == 400


def test_stats_and_run_detail(client):
    payload = _csv_bytes(
        [
            ["C-1", "Meera", "meera@example.com", "2026-01-14", "IN", "pro", "49"],
            ["C-2", "Arun", "arun@example.com", "2026-01-15", "IN", "free", "0"],
            ["C-3", "Lena", "lena@example.com", "2026-01-16", "DE", "free", "0"],
        ]
    )
    response = client.post("/ingest", files={"file": ("customers.csv", payload, "text/csv")})
    assert response.status_code == 200, response.text
    run_id = response.json()["run_id"]

    stats = client.get("/stats").json()
    assert stats["customers"] == 3
    assert stats["runs"] == 1
    assert stats["loaded"] == 3
    assert stats["rejected"] == 0
    assert stats["by_plan"] == {"free": 2, "pro": 1}
    assert stats["by_country"] == {"IN": 2, "DE": 1}

    detail = client.get(f"/runs/{run_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == run_id
    assert detail.json()["loaded"] == 3
    assert client.get("/runs/nope").status_code == 404


def test_health_returns_503_when_database_fails(client, monkeypatch):
    from databridge.load import Store

    def fail(self):
        raise RuntimeError("database down")

    monkeypatch.setattr(Store, "ping", fail)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["detail"] == "database unavailable"
