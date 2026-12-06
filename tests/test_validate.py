from __future__ import annotations

from datetime import date

from databridge.validate import parse_date, validate_batch, validate_row


def test_valid_row_is_normalised():
    customer, reject = validate_row(
        {
            "external_id": " C-1 ",
            "name": " Meera Raman ",
            "email": "MEERA@Example.COM ",
            "signup_date": "2026-01-14",
            "country": "in",
            "plan": "PRO",
            "amount": "1,299.50",
        },
        1,
    )
    assert reject is None
    assert customer is not None
    assert customer.external_id == "C-1"
    assert customer.email == "meera@example.com"
    assert customer.country == "IN"
    assert customer.plan == "pro"
    assert customer.amount == 1299.50
    assert customer.signup_date == date(2026, 1, 14)


def test_bad_email_date_plan_and_amount_are_all_reported():
    customer, reject = validate_row(
        {
            "external_id": "C-2",
            "name": "Arun",
            "email": "arun.example.com",
            "signup_date": "31/31/2026",
            "plan": "gold",
            "amount": "twelve",
        },
        2,
    )
    assert customer is None
    assert reject is not None
    assert set(reject.reasons) == {
        "invalid_email",
        "invalid_signup_date",
        "invalid_plan",
        "invalid_amount",
    }


def test_missing_required_fields_are_reported():
    _, reject = validate_row({"external_id": "", "name": "No Mail"}, 3)
    assert reject is not None
    assert "missing_external_id" in reject.reasons
    assert "missing_email" in reject.reasons
    assert "missing_signup_date" in reject.reasons


def test_duplicate_external_id_in_batch_keeps_first(valid_rows):
    rows = [valid_rows[0], dict(valid_rows[0], name="Copy")]
    customers, rejects = validate_batch(rows)
    assert len(customers) == 1
    assert customers[0].name == "Meera Raman"
    assert rejects[0].reasons == ["duplicate_external_id"]


def test_parse_date_accepts_common_formats():
    assert parse_date("2026-03-01") == date(2026, 3, 1)
    assert parse_date("01/03/2026") == date(2026, 3, 1)
    assert parse_date("2026/03/01") == date(2026, 3, 1)
    assert parse_date("2026-03-01T10:15:00Z") == date(2026, 3, 1)
    assert parse_date("not a date") is None
    assert parse_date("") is None
