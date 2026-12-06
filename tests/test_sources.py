from __future__ import annotations

import json

import pytest

from databridge.sources import SourceError, read_api, read_csv, read_json


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else []
        self.headers = headers or {}

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.headers = {}

    def get(self, url, params=None, timeout=None):
        self.calls.append(params)
        return self.responses.pop(0)


def test_csv_with_missing_columns_raises(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("external_id,name\nC-1,Meera\n", encoding="utf-8")
    with pytest.raises(SourceError, match="missing required columns"):
        read_csv(path)


def test_csv_reads_strings_and_keeps_blanks(tmp_path):
    path = tmp_path / "ok.csv"
    path.write_text(
        "external_id,name,email,signup_date,country,plan,amount\n"
        "C-1,Meera,meera@example.com,2026-01-14,IN,pro,49\n",
        encoding="utf-8",
    )
    rows = read_csv(path)
    assert rows[0]["external_id"] == "C-1"
    assert rows[0]["amount"] == "49"


def test_csv_with_only_headers_returns_no_rows(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("external_id,name,email,signup_date\n", encoding="utf-8")
    assert read_csv(path) == []


def test_zero_byte_csv_raises_source_error(tmp_path):
    path = tmp_path / "zero.csv"
    path.write_text("", encoding="utf-8")
    with pytest.raises(SourceError, match="file is empty"):
        read_csv(path)


def test_json_accepts_wrapped_and_bare_lists(tmp_path):
    bare = tmp_path / "bare.json"
    bare.write_text(
        json.dumps([{"external_id": "C-1", "name": "A", "email": "a@b.co", "signup_date": "2026-01-01"}]),
        encoding="utf-8",
    )
    wrapped = tmp_path / "wrapped.json"
    wrapped.write_text(
        json.dumps({"data": [{"external_id": "C-2", "name": "B", "email": "b@b.co", "signup_date": "2026-01-01"}]}),
        encoding="utf-8",
    )
    assert read_json(bare)[0]["external_id"] == "C-1"
    assert read_json(wrapped)[0]["external_id"] == "C-2"


def test_api_paginates_until_empty_page():
    session = FakeSession(
        [
            FakeResponse(payload={"data": [{"external_id": "C-1"}]}),
            FakeResponse(payload={"data": [{"external_id": "C-2"}]}),
            FakeResponse(payload={"data": []}),
        ]
    )
    rows = read_api("https://example.test/customers", page_size=1, session=session)
    assert [row["external_id"] for row in rows] == ["C-1", "C-2"]
    assert session.calls == [
        {"page": 1, "page_size": 1},
        {"page": 2, "page_size": 1},
        {"page": 3, "page_size": 1},
    ]


def test_api_retries_twice_then_succeeds():
    session = FakeSession(
        [
            FakeResponse(status_code=500),
            FakeResponse(status_code=429, headers={"Retry-After": "1"}),
            FakeResponse(payload={"data": [{"external_id": "C-9"}]}),
        ]
    )
    waits: list[float] = []
    rows = read_api(
        "https://example.test/customers",
        page_size=100,
        session=session,
        retries=3,
        backoff=0.5,
        sleep=waits.append,
    )
    assert rows == [{"external_id": "C-9"}]
    assert waits == [0.5, 1.0]


def test_api_gives_up_after_retries():
    session = FakeSession([FakeResponse(status_code=503) for _ in range(4)])
    with pytest.raises(SourceError, match="giving up"):
        read_api(
            "https://example.test/customers",
            session=session,
            retries=3,
            sleep=lambda _: None,
        )


def test_api_resume_starts_at_checkpoint_page():
    session = FakeSession([FakeResponse(payload={"data": [{"external_id": "C-5"}]})])
    pages: list[int] = []
    rows = read_api(
        "https://example.test/customers",
        page_size=5,
        start_page=3,
        session=session,
        on_page=lambda page, total: pages.append(page),
    )
    assert rows[0]["external_id"] == "C-5"
    assert session.calls[0]["page"] == 3
    assert pages == [3]
