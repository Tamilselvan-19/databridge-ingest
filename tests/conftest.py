from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from databridge.load import Store  # noqa: E402


@pytest.fixture()
def store(tmp_path) -> Store:
    return Store(str(tmp_path / "test.db"))


@pytest.fixture()
def valid_rows() -> list[dict]:
    return [
        {
            "external_id": "C-1001",
            "name": "Meera Raman",
            "email": "Meera@Example.com",
            "signup_date": "2026-01-14",
            "country": "in",
            "plan": "pro",
            "amount": "49.00",
        },
        {
            "external_id": "C-1002",
            "name": "Arun Kumar",
            "email": "arun@example.com",
            "signup_date": "14/02/2026",
            "country": "IN",
            "plan": "free",
            "amount": "0",
        },
    ]
