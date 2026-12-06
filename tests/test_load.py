from __future__ import annotations

from databridge.models import Customer
from databridge.pipeline import run_ingest


def _customer(external_id: str, email: str = "a@example.com") -> Customer:
    from datetime import date

    return Customer(
        external_id=external_id,
        name="Test User",
        email=email,
        signup_date=date(2026, 1, 1),
    )


def test_upsert_is_idempotent_and_updates(store):
    store.init()
    assert store.upsert_many([_customer("C-1")]) == 1
    assert store.upsert_many([_customer("C-1", email="new@example.com")]) == 1
    assert store.count_customers() == 1

    runs = store.recent_runs()
    assert runs == []


def test_run_is_recorded(store):
    from databridge.models import Summary

    store.init()
    run_id = store.start_run("customers.csv")
    store.finish_run(run_id, Summary(source="customers.csv", read=3, loaded=2, rejected=1))
    runs = store.recent_runs()
    assert runs[0]["id"] == run_id
    assert runs[0]["status"] == "success"
    assert runs[0]["loaded"] == 2


def test_pipeline_writes_rejects(store, tmp_path, valid_rows):
    rows = valid_rows + [
        {
            "external_id": "C-1003",
            "name": "Broken",
            "email": "not-an-email",
            "signup_date": "2026-01-01",
        }
    ]
    rejects_path = tmp_path / "rejects.csv"
    summary = run_ingest(rows, "test", store, rejects_path=rejects_path)

    assert (summary.read, summary.loaded, summary.rejected) == (3, 2, 1)
    assert rejects_path.exists()
    text = rejects_path.read_text(encoding="utf-8")
    assert "invalid_email" in text
    assert store.count_customers() == 2


def test_stats_and_run_detail(store):
    from datetime import date

    from databridge.models import Summary

    store.init()
    store.upsert_many(
        [
            Customer(
                "C-1",
                "Meera",
                "meera@example.com",
                date(2026, 1, 1),
                country="IN",
                plan="pro",
                amount=49,
            ),
            Customer(
                "C-2",
                "Arun",
                "arun@example.com",
                date(2026, 1, 2),
                country="IN",
                plan="free",
            ),
        ]
    )
    run_id = store.start_run("customers.csv")
    store.finish_run(run_id, Summary(source="customers.csv", read=3, loaded=2, rejected=1))

    data = store.stats()
    assert data["customers"] == 2
    assert data["runs"] == 1
    assert data["loaded"] == 2
    assert data["rejected"] == 1
    assert data["by_plan"] == {"free": 1, "pro": 1}
    assert data["by_country"] == {"IN": 2}
    assert data["last_run"]["id"] == run_id

    assert store.get_run(run_id)["status"] == "success"
    assert store.get_run("does-not-exist") is None


def test_list_customers_filters(store):
    from datetime import date

    store.init()
    store.upsert_many(
        [
            Customer(
                "C-1",
                "Meera",
                "meera@example.com",
                date(2026, 1, 1),
                country="IN",
                plan="pro",
            ),
            Customer(
                "C-2",
                "Lena",
                "lena@example.com",
                date(2026, 1, 2),
                country="DE",
                plan="free",
            ),
        ]
    )

    assert [row["external_id"] for row in store.list_customers(plan="pro")] == ["C-1"]
    assert [row["external_id"] for row in store.list_customers(country="de")] == ["C-2"]
    assert len(store.list_customers()) == 2
