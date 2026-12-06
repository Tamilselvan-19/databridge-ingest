from __future__ import annotations

import hashlib
import json
from pathlib import Path


class Checkpoint:
    """Small JSON file per source so a killed API pull can resume at the next page."""

    def __init__(self, source: str, directory: str | Path = ".databridge"):
        digest = hashlib.sha1(source.encode("utf-8")).hexdigest()[:10]
        self.path = Path(directory) / f"checkpoint_{digest}.json"
        self.source = source

    @property
    def data(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def save(self, **values) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"source": self.source, **values}
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def clear(self) -> None:
        if self.path.exists():
            self.path.unlink()
