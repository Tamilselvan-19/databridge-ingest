from __future__ import annotations

import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

from . import __version__
from .load import Store
from .pipeline import run_ingest
from .sources import SourceError, read_api, read_csv, read_json

MAX_UPLOAD_BYTES = 5 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    Store().init()
    yield


app = FastAPI(title="DataBridge", version=__version__, lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    store = Store()
    return {
        "status": "ok",
        "version": __version__,
        "backend": "postgres" if store.is_postgres else "sqlite",
    }


@app.post("/ingest")
async def ingest(
    file: UploadFile | None = File(default=None),
    source_url: str | None = Form(default=None),
):
    """Upload a CSV/JSON file, or pass a paginated API URL, and load it."""
    if not file and not source_url:
        raise HTTPException(status_code=400, detail="send a file or a source_url")

    temporary_path: str | None = None
    try:
        if file:
            payload = await file.read()
            if len(payload) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="file larger than 5 MB")
            suffix = Path(file.filename or "upload.csv").suffix.lower()
            if suffix not in {".csv", ".json"}:
                raise HTTPException(status_code=415, detail="only .csv and .json are accepted")
            handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
            handle.write(payload)
            handle.close()
            temporary_path = handle.name
            rows = read_json(temporary_path) if suffix == ".json" else read_csv(temporary_path)
            source_name = file.filename or temporary_path
        else:
            rows = read_api(str(source_url))
            source_name = str(source_url)

        store = Store()
        store.init()
        run_id = store.start_run(source_name)
        summary = run_ingest(
            rows,
            source_name,
            store,
            rejects_path=os.getenv("DATABRIDGE_REJECTS", "data/rejects.csv"),
        )
        store.finish_run(run_id, summary)
        return {"run_id": run_id, **summary.as_dict()}
    except SourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        if temporary_path:
            Path(temporary_path).unlink(missing_ok=True)


@app.get("/runs")
def runs(limit: int = 20) -> dict:
    store = Store()
    store.init()
    return {"runs": store.recent_runs(max(1, min(limit, 100))), "customers": store.count_customers()}


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return """
    <html><head><title>DataBridge</title>
    <style>body{font-family:system-ui;margin:3rem;max-width:46rem;line-height:1.5}
    code{background:#f2f2f2;padding:2px 5px;border-radius:4px}</style></head>
    <body>
      <h1>DataBridge</h1>
      <p>Customer data ingestion, validation and loading. This service exposes:</p>
      <ul>
        <li><code>GET /health</code> service and backend check</li>
        <li><code>POST /ingest</code> multipart <code>file</code> (.csv or .json) or form field <code>source_url</code></li>
        <li><code>GET /runs</code> recent runs and customer count</li>
      </ul>
      <p>Rejected rows are written with a reason per row so a bad file fails loudly
      instead of reaching the table.</p>
    </body></html>
    """
