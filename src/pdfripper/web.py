from __future__ import annotations

import asyncio
import io
import os
import shutil
import uuid
import zipfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from pdfripper.converter import convert_pdf

# Persisted work goes here. Override with PDFRIPPER_WORK_DIR.
WORK_DIR = Path(os.environ.get("PDFRIPPER_WORK_DIR", "./pdfripper_output")).resolve()
UPLOAD_DIR = WORK_DIR / "uploads"
OUTPUT_DIR = WORK_DIR / "markdown"
STATIC_DIR = Path(__file__).parent / "static"

Status = Literal["queued", "processing", "done", "error"]


@dataclass
class FileJob:
    id: str
    name: str
    status: Status = "queued"
    bytes_in: int = 0
    bytes_out: int = 0
    error: str | None = None
    started_at: float | None = None
    finished_at: float | None = None

    @property
    def upload_path(self) -> Path:
        return UPLOAD_DIR / f"{self.id}.pdf"

    @property
    def output_path(self) -> Path:
        return OUTPUT_DIR / f"{Path(self.name).stem}__{self.id[:8]}.md"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status,
            "bytes_in": self.bytes_in,
            "bytes_out": self.bytes_out,
            "error": self.error,
            "download_name": self.output_path.name if self.status == "done" else None,
        }


@dataclass
class BatchJob:
    id: str
    files: list[FileJob] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "created_at": self.created_at,
            "files": [f.to_dict() for f in self.files],
            "counts": {
                "total": len(self.files),
                "done": sum(1 for f in self.files if f.status == "done"),
                "error": sum(1 for f in self.files if f.status == "error"),
                "processing": sum(1 for f in self.files if f.status == "processing"),
                "queued": sum(1 for f in self.files if f.status == "queued"),
            },
        }


BATCHES: dict[str, BatchJob] = {}
FILES: dict[str, FileJob] = {}  # file_id -> FileJob for direct lookup


def _worker_convert(pdf_path: str, out_path: str) -> int:
    """Runs in a worker thread. Returns output byte count.

    Any exception is re-raised as a plain RuntimeError so the message survives
    transit cleanly — PyMuPDF exceptions can carry SWIG handles that confuse
    downstream serialization, and the underlying cause is what we want to see.
    """
    try:
        md = convert_pdf(pdf_path)
    except Exception as exc:
        tb = traceback.format_exc(limit=3)
        raise RuntimeError(f"{type(exc).__name__}: {exc}\n{tb}") from None
    Path(out_path).write_text(md, encoding="utf-8")
    return len(md.encode("utf-8"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    workers = int(os.environ.get("PDFRIPPER_WORKERS", max(2, (os.cpu_count() or 2))))
    app.state.executor = ThreadPoolExecutor(
        max_workers=workers, thread_name_prefix="pdfripper"
    )
    app.state.worker_count = workers
    try:
        yield
    finally:
        app.state.executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="pdfripper", lifespan=lifespan)


@app.get("/", response_class=HTMLResponse)
async def index():
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/api/info")
async def info():
    return {"workers": app.state.worker_count, "work_dir": str(WORK_DIR)}


@app.post("/api/jobs")
async def create_job(files: list[UploadFile]):
    if not files:
        raise HTTPException(400, "No files uploaded")

    batch = BatchJob(id=uuid.uuid4().hex)
    for upload in files:
        if not (upload.filename or "").lower().endswith(".pdf"):
            continue
        fj = FileJob(id=uuid.uuid4().hex, name=upload.filename or "unnamed.pdf")
        # Stream upload to disk
        size = 0
        with fj.upload_path.open("wb") as out:
            while chunk := await upload.read(1 << 20):
                out.write(chunk)
                size += len(chunk)
        fj.bytes_in = size
        batch.files.append(fj)
        FILES[fj.id] = fj

    if not batch.files:
        raise HTTPException(400, "No valid PDF files in upload")

    BATCHES[batch.id] = batch
    loop = asyncio.get_running_loop()
    for fj in batch.files:
        asyncio.create_task(_process_file(loop, fj))

    return JSONResponse(batch.to_dict(), status_code=202)


async def _process_file(loop: asyncio.AbstractEventLoop, fj: FileJob):
    fj.status = "processing"
    fj.started_at = loop.time()
    try:
        bytes_out = await loop.run_in_executor(
            app.state.executor,
            _worker_convert,
            str(fj.upload_path),
            str(fj.output_path),
        )
        fj.bytes_out = bytes_out
        fj.status = "done"
    except Exception as exc:
        fj.error = f"{type(exc).__name__}: {exc}"
        fj.status = "error"
    finally:
        fj.finished_at = loop.time()
        # Free the upload; the markdown is what matters
        fj.upload_path.unlink(missing_ok=True)


@app.get("/api/jobs/{batch_id}")
async def get_job(batch_id: str):
    batch = BATCHES.get(batch_id)
    if not batch:
        raise HTTPException(404, "Batch not found")
    return batch.to_dict()


@app.get("/api/files/{file_id}/markdown")
async def download_file(file_id: str):
    fj = FILES.get(file_id)
    if not fj:
        raise HTTPException(404, "File not found")
    if fj.status != "done":
        raise HTTPException(409, f"File status: {fj.status}")
    return FileResponse(
        fj.output_path,
        media_type="text/markdown",
        filename=fj.output_path.name,
    )


@app.get("/api/jobs/{batch_id}/zip")
async def download_zip(batch_id: str):
    batch = BATCHES.get(batch_id)
    if not batch:
        raise HTTPException(404, "Batch not found")
    done = [f for f in batch.files if f.status == "done"]
    if not done:
        raise HTTPException(409, "No completed files yet")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        seen: dict[str, int] = {}
        for fj in done:
            base = Path(fj.name).stem + ".md"
            # Disambiguate collisions
            if base in seen:
                seen[base] += 1
                name = f"{Path(fj.name).stem}_{seen[base]}.md"
            else:
                seen[base] = 0
                name = base
            zf.write(fj.output_path, arcname=name)
    buf.seek(0)
    fname = f"pdfripper_{batch_id[:8]}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.delete("/api/jobs/{batch_id}")
async def clear_job(batch_id: str):
    batch = BATCHES.pop(batch_id, None)
    if not batch:
        raise HTTPException(404, "Batch not found")
    for fj in batch.files:
        FILES.pop(fj.id, None)
        fj.upload_path.unlink(missing_ok=True)
        fj.output_path.unlink(missing_ok=True)
    return {"ok": True}


def run():
    """Entrypoint for `pdfripper-web`."""
    import uvicorn

    host = os.environ.get("PDFRIPPER_HOST", "127.0.0.1")
    port = int(os.environ.get("PDFRIPPER_PORT", "8765"))
    print(f"\n  pdfripper-web → http://{host}:{port}\n  output dir   → {WORK_DIR}\n")
    uvicorn.run("pdfripper.web:app", host=host, port=port, log_level="info")
