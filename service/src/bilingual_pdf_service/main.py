from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import ConfigManager
from .models import (
    ConfigUpdate,
    ConfigView,
    CreateJobsRequest,
    CreateJobsResponse,
    Job,
    JobStatus,
)
from .pipeline import QueueWorker
from .store import JobStore

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def default_data_dir() -> Path:
    override = os.environ.get("ZOTERO_BILINGUAL_DATA_DIR")
    if override:
        return Path(override).expanduser()
    return (
        Path.home()
        / "Library"
        / "Application Support"
        / "Zotero Bilingual PDF"
    )


def create_app(
    data_dir: Path | None = None,
    start_worker: bool = True,
    secret_store=None,
) -> FastAPI:
    root = data_dir or default_data_dir()
    store = JobStore(root)
    config = ConfigManager(root, secrets=secret_store)
    worker = QueueWorker(store, config, root)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if start_worker:
            worker.start()
        yield
        if start_worker:
            await worker.stop()

    app = FastAPI(
        title="Zotero Bilingual PDF Service",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["null"],
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )
    app.state.store = store
    app.state.config = config
    app.state.worker = worker

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {"status": "ok", "version": "0.1.0", "config": config.view()}

    @app.get("/config", response_model=ConfigView)
    async def get_config() -> ConfigView:
        return config.view()

    @app.put("/config", response_model=ConfigView)
    async def update_config(update: ConfigUpdate) -> ConfigView:
        try:
            return config.update(update)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/jobs", response_model=CreateJobsResponse, status_code=201)
    async def create_jobs(request: CreateJobsRequest) -> CreateJobsResponse:
        missing = [
            item.source_path
            for item in request.items
            if not Path(item.source_path).is_file()
        ]
        if missing:
            raise HTTPException(
                status_code=422, detail=f"PDF files not found: {missing[:3]}"
            )
        jobs, skipped = store.create_many(request.items)
        return CreateJobsResponse(jobs=jobs, skipped_attachment_ids=skipped)

    @app.get("/jobs", response_model=list[Job])
    async def list_jobs(limit: int = Query(500, ge=1, le=1000)) -> list[Job]:
        return store.list(limit)

    @app.delete("/jobs")
    async def clear_failed_jobs() -> dict[str, int]:
        return {"deleted": store.delete_failed()}

    @app.get("/jobs/{job_id}", response_model=Job)
    async def get_job(job_id: str) -> Job:
        job = store.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        return job

    @app.delete("/jobs/{job_id}", response_model=Job)
    async def cancel_job(job_id: str) -> Job:
        try:
            return store.cancel(job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Job not found") from exc

    @app.delete("/jobs/{job_id}/record", status_code=204)
    async def delete_job_record(job_id: str) -> None:
        try:
            store.delete(job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Job not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/jobs/{job_id}/retry", response_model=Job)
    async def retry_job(job_id: str) -> Job:
        try:
            return store.retry(job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Job not found") from exc

    @app.post("/jobs/{job_id}/imported", response_model=Job)
    async def mark_imported(job_id: str) -> Job:
        job = store.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        if job.status != JobStatus.COMPLETED:
            raise HTTPException(status_code=409, detail="Job is not completed")
        return store.update(job_id, status=JobStatus.IMPORTED)

    return app


def run() -> None:
    uvicorn.run(
        "bilingual_pdf_service.main:create_app",
        host="127.0.0.1",
        port=23120,
        factory=True,
        reload=False,
    )
