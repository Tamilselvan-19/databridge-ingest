from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


REQUIRED_FIELDS = ("external_id", "name", "email", "signup_date")
ALLOWED_PLANS = {"free", "pro", "enterprise"}


@dataclass
class Customer:
    external_id: str
    name: str
    email: str
    signup_date: date
    country: str | None = None
    plan: str = "free"
    amount: float = 0.0


@dataclass
class Reject:
    row: int
    reasons: list[str]
    raw: dict = field(default_factory=dict)

    @property
    def external_id(self) -> str:
        return str(self.raw.get("external_id", "") or "")


@dataclass
class Summary:
    source: str
    read: int = 0
    loaded: int = 0
    rejected: int = 0
    skipped: int = 0
    duration_s: float = 0.0

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "read": self.read,
            "loaded": self.loaded,
            "rejected": self.rejected,
            "skipped": self.skipped,
            "duration_s": round(self.duration_s, 3),
        }
