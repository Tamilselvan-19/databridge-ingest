from __future__ import annotations

import json
import sys
from datetime import datetime, timezone


def log_event(event: str, level: str = "info", **fields) -> None:
    """Write one JSON object per line to stderr; Render and CI capture it as-is."""
    payload = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "level": level,
        "event": event,
        **fields,
    }
    print(json.dumps(payload, default=str), file=sys.stderr)
