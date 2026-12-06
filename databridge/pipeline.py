from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from .load import Store
from .logging_utils import log_event
from .models import Reject, Summary
from .validate import validate_batch


def write_rejects(path: str | Path, rejects: list[Reject]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["row", "external_id", "reasons", "raw"])
        for reject in rejects:
            writer.writerow(
                [
                    reject.row,
                    reject.external_id,
                    "; ".join(reject.reasons),
                    json.dumps(reject.raw, ensure_ascii=False, default=str),
                ]
            )
    return path


def run_ingest(
    rows: list[dict],
    source: str,
    store: Store,
    rejects_path: str | Path | None = "data/rejects.csv",
) -> Summary:
    started = time.perf_counter()
    summary = Summary(source=source, read=len(rows))
    log_event("run_started", source=source, rows=len(rows))

    customers, rejects = validate_batch(rows)
    summary.rejected = len(rejects)
    log_event(
        "validation_complete",
        source=source,
        valid=len(customers),
        rejected=len(rejects),
        reasons=sorted({reason for reject in rejects for reason in reject.reasons}),
    )

    store.init()
    summary.loaded = store.upsert_many(customers)

    if rejects and rejects_path:
        write_rejects(rejects_path, rejects)

    summary.duration_s = time.perf_counter() - started
    log_event(
        "load_complete",
        source=source,
        loaded=summary.loaded,
        rejected=summary.rejected,
        duration_s=round(summary.duration_s, 3),
    )
    return summary
