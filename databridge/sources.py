from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable, Iterable

import pandas as pd
import requests

from .logging_utils import log_event
from .models import REQUIRED_FIELDS


class SourceError(Exception):
    """Raised when a source cannot be read or is structurally wrong."""


def _records(frame: pd.DataFrame) -> list[dict]:
    return frame.to_dict(orient="records")


def _check_headers(columns: Iterable[str], source: str) -> None:
    present = {str(c).strip() for c in columns}
    missing = [field for field in REQUIRED_FIELDS if field not in present]
    if missing:
        raise SourceError(f"{source}: missing required columns: {', '.join(missing)}")


def read_csv(path: str | Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        raise SourceError(f"file not found: {path}")
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except pd.errors.EmptyDataError as exc:
        raise SourceError(f"{path}: file is empty") from exc
    _check_headers(frame.columns, str(path))
    return _records(frame)


def read_json(path: str | Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        raise SourceError(f"file not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        payload = payload.get("data", payload.get("records", []))
    if not isinstance(payload, list) or not payload:
        raise SourceError(f"{path}: expected a non-empty list of objects")
    if not all(isinstance(item, dict) for item in payload):
        raise SourceError(f"{path}: every record must be an object")
    _check_headers(payload[0].keys(), str(path))
    return payload


def read_excel(path: str | Path, sheet: str | int = 0) -> list[dict]:
    path = Path(path)
    if not path.exists():
        raise SourceError(f"file not found: {path}")
    frame = pd.read_excel(path, sheet_name=sheet, dtype=str, keep_default_na=False)
    _check_headers(frame.columns, str(path))
    return _records(frame)


def _get_with_retry(
    session,
    url: str,
    params: dict,
    retries: int,
    backoff: float,
    sleep: Callable[[float], None] = time.sleep,
):
    last_error = ""
    for attempt in range(retries + 1):
        response = session.get(url, params=params, timeout=30)
        if response.status_code in (429, 500, 502, 503, 504):
            last_error = f"HTTP {response.status_code}"
            if attempt < retries:
                wait = backoff * (2**attempt)
                retry_after = response.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    wait = max(wait, float(retry_after))
                log_event(
                    "retry",
                    level="warning",
                    url=url,
                    status=response.status_code,
                    attempt=attempt + 1,
                    wait_s=wait,
                )
                sleep(wait)
                continue
            break
        if response.status_code >= 400:
            raise SourceError(f"{url}: HTTP {response.status_code}")
        return response
    raise SourceError(f"{url}: giving up after {retries + 1} attempts ({last_error})")


def read_api(
    url: str,
    headers: dict | None = None,
    page_size: int = 100,
    max_pages: int = 50,
    start_page: int = 1,
    retries: int = 3,
    backoff: float = 0.5,
    session=None,
    sleep: Callable[[float], None] = time.sleep,
    on_page: Callable[[int, int], None] | None = None,
) -> list[dict]:
    session = session or requests.Session()
    if headers:
        session.headers.update(headers)

    records: list[dict] = []
    for page in range(start_page, start_page + max_pages):
        response = _get_with_retry(
            session, url, {"page": page, "page_size": page_size}, retries, backoff, sleep
        )
        payload = response.json()
        if isinstance(payload, dict):
            batch = payload.get("data", payload.get("records", []))
        elif isinstance(payload, list):
            batch = payload
        else:
            raise SourceError(f"{url}: unexpected JSON payload")

        if not batch:
            break
        if not all(isinstance(item, dict) for item in batch):
            raise SourceError(f"{url}: page {page} contains non-object records")

        records.extend(batch)
        log_event("page_fetched", url=url, page=page, records=len(batch), total=len(records))
        if on_page:
            on_page(page, len(records))
        if len(batch) < page_size:
            break

    if not records:
        raise SourceError(f"{url}: no records returned")
    return records


def load_source(path_or_url: str, kind: str = "auto", **kwargs) -> list[dict]:
    target = path_or_url.strip()
    if kind == "auto":
        lowered = target.lower()
        if lowered.startswith("http://") or lowered.startswith("https://"):
            kind = "api"
        elif lowered.endswith((".xlsx", ".xls")):
            kind = "excel"
        elif lowered.endswith(".json"):
            kind = "json"
        else:
            kind = "csv"

    if kind == "api":
        return read_api(target, **kwargs)
    if kind == "json":
        return read_json(target)
    if kind == "excel":
        return read_excel(target)
    return read_csv(target)
