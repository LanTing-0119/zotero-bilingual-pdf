from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobStatus(StrEnum):
    QUEUED = "queued"
    UPLOADING = "uploading"
    OCR = "ocr"
    TRANSLATING = "translating"
    RENDERING = "rendering"
    COMPLETED = "completed"
    IMPORTED = "imported"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE_STATUSES = {
    JobStatus.QUEUED,
    JobStatus.UPLOADING,
    JobStatus.OCR,
    JobStatus.TRANSLATING,
    JobStatus.RENDERING,
}


class JobInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_path: str
    zotero_attachment_id: int
    zotero_parent_id: int
    title: str = ""

    @field_validator("source_path")
    @classmethod
    def validate_pdf(cls, value: str) -> str:
        path = Path(value).expanduser()
        if path.suffix.lower() != ".pdf":
            raise ValueError("source_path must point to a PDF")
        return str(path.resolve())


class CreateJobsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[JobInput] = Field(min_length=1, max_length=500)


class Job(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    source_path: str
    output_path: str | None = None
    zotero_attachment_id: int
    zotero_parent_id: int
    title: str
    status: JobStatus = JobStatus.QUEUED
    stage_progress: int = 0
    overall_progress: int = 0
    error: str | None = None
    remote_uid: str | None = None
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)
    attempts: int = 0


class CreateJobsResponse(BaseModel):
    jobs: list[Job]
    skipped_attachment_ids: list[int] = []


class ConfigUpdate(BaseModel):
    doc2x_api_key: str | None = None
    deepseek_api_key: str | None = None
    deepseek_model: str | None = None
    request_timeout_seconds: int | None = Field(default=None, ge=10, le=600)
    output_suffix: str | None = Field(default=None, pattern=r"^[^/\\]+$")


class ConfigView(BaseModel):
    doc2x_configured: bool
    deepseek_configured: bool
    deepseek_model: str
    request_timeout_seconds: int
    output_suffix: str
    ready: bool


class Doc2XBlock(BaseModel):
    id: str
    type: str = "Text"
    text: str = ""
    bbox: list[float] = Field(default_factory=list)
    reading_order: int = 0
    parent_id: str = ""
    src: str = ""
    attributes: dict[str, Any] = Field(default_factory=dict)
    linking: dict[str, Any] = Field(default_factory=dict)


class Doc2XPage(BaseModel):
    page_idx: int
    page_width: float
    page_height: float
    md: str = ""
    score: int | None = None
    blocks: list[Doc2XBlock] = Field(default_factory=list)


class TranslationUnit(BaseModel):
    id: str
    text: str
    type: str
    page_idx: int

