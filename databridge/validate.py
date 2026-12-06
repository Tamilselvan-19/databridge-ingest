from __future__ import annotations

import re
from datetime import datetime

from .models import ALLOWED_PLANS, REQUIRED_FIELDS, Customer, Reject

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d", "%d-%m-%Y")


def parse_date(value) -> datetime.date | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = text.split("T")[0].split(" ")[0]
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _clean(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value != value:  # NaN
        return ""
    return str(value).strip()


def validate_row(raw: dict, row_number: int) -> tuple[Customer | None, Reject | None]:
    reasons: list[str] = []

    for field in REQUIRED_FIELDS:
        if not _clean(raw.get(field)):
            reasons.append(f"missing_{field}")

    external_id = _clean(raw.get("external_id"))
    name = _clean(raw.get("name"))
    email = _clean(raw.get("email")).lower()
    signup_date = parse_date(raw.get("signup_date"))

    if email and not EMAIL_RE.match(email):
        reasons.append("invalid_email")
    if _clean(raw.get("signup_date")) and signup_date is None:
        reasons.append("invalid_signup_date")

    plan = _clean(raw.get("plan")).lower() or "free"
    if plan not in ALLOWED_PLANS:
        reasons.append("invalid_plan")

    amount = 0.0
    raw_amount = _clean(raw.get("amount"))
    if raw_amount:
        try:
            amount = float(raw_amount.replace(",", "").replace("$", ""))
        except ValueError:
            reasons.append("invalid_amount")

    country = _clean(raw.get("country")).upper() or None

    if reasons:
        return None, Reject(row=row_number, reasons=reasons, raw=dict(raw))

    customer = Customer(
        external_id=external_id,
        name=name,
        email=email,
        signup_date=signup_date,  # type: ignore[arg-type]
        country=country,
        plan=plan,
        amount=amount,
    )
    return customer, None


def validate_batch(rows: list[dict]) -> tuple[list[Customer], list[Reject]]:
    """Validate rows and drop duplicate external_ids within the batch (first wins)."""
    customers: list[Customer] = []
    rejects: list[Reject] = []
    seen: set[str] = set()

    for index, raw in enumerate(rows, start=1):
        customer, reject = validate_row(raw, index)
        if reject is not None:
            rejects.append(reject)
            continue
        if customer.external_id in seen:
            rejects.append(Reject(row=index, reasons=["duplicate_external_id"], raw=dict(raw)))
            continue
        seen.add(customer.external_id)
        customers.append(customer)

    return customers, rejects
