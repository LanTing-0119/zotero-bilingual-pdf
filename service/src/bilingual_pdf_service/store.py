from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from .models import ACTIVE_STATUSES, Job, JobInput, JobStatus, utc_now


class JobStore:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(
            data_dir / "jobs.sqlite3", check_same_thread=False
        )
        self.connection.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self._create_schema()
        self._recover_interrupted_jobs()

    def _create_schema(self) -> None:
        with self.connection:
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    source_path TEXT NOT NULL,
                    output_path TEXT,
                    zotero_attachment_id INTEGER NOT NULL,
                    zotero_parent_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    stage_progress INTEGER NOT NULL,
                    overall_progress INTEGER NOT NULL,
                    error TEXT,
                    remote_uid TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    attempts INTEGER NOT NULL
                )
                """
            )
            self.connection.execute(
                "CREATE INDEX IF NOT EXISTS jobs_status_created "
                "ON jobs(status, created_at)"
            )

    def _recover_interrupted_jobs(self) -> None:
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        with self.connection:
            self.connection.execute(
                f"""
                UPDATE jobs
                SET status = ?, stage_progress = 0,
                    error = 'Service restarted; job returned to queue',
                    updated_at = ?
                WHERE status IN ({placeholders})
                """,
                (JobStatus.QUEUED, utc_now(), *[str(s) for s in ACTIVE_STATUSES]),
            )

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Job:
        return Job(**dict(row))

    def create_many(self, inputs: list[JobInput]) -> tuple[list[Job], list[int]]:
        created: list[Job] = []
        skipped: list[int] = []
        with self.lock, self.connection:
            for item in inputs:
                duplicate = self.connection.execute(
                    """
                    SELECT 1 FROM jobs
                    WHERE zotero_attachment_id = ?
                      AND status NOT IN (?, ?, ?)
                    LIMIT 1
                    """,
                    (
                        item.zotero_attachment_id,
                        JobStatus.FAILED,
                        JobStatus.CANCELLED,
                        JobStatus.IMPORTED,
                    ),
                ).fetchone()
                if duplicate:
                    skipped.append(item.zotero_attachment_id)
                    continue
                job = Job(**item.model_dump())
                columns = list(job.model_dump().keys())
                self.connection.execute(
                    f"INSERT INTO jobs ({','.join(columns)}) "
                    f"VALUES ({','.join('?' for _ in columns)})",
                    tuple(
                        str(value) if isinstance(value, JobStatus) else value
                        for value in job.model_dump().values()
                    ),
                )
                created.append(job)
        return created, skipped

    def list(self, limit: int = 500) -> list[Job]:
        with self.lock:
            rows = self.connection.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def get(self, job_id: str) -> Job | None:
        with self.lock:
            row = self.connection.execute(
                "SELECT * FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return self._from_row(row) if row else None

    def next_queued(self) -> Job | None:
        with self.lock:
            row = self.connection.execute(
                "SELECT * FROM jobs WHERE status = ? "
                "ORDER BY created_at ASC LIMIT 1",
                (JobStatus.QUEUED,),
            ).fetchone()
        return self._from_row(row) if row else None

    def update(self, job_id: str, **values: object) -> Job:
        values["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in values)
        normalized = [
            str(value) if isinstance(value, JobStatus) else value
            for value in values.values()
        ]
        with self.lock, self.connection:
            self.connection.execute(
                f"UPDATE jobs SET {assignments} WHERE id = ?",
                (*normalized, job_id),
            )
        job = self.get(job_id)
        if not job:
            raise KeyError(job_id)
        return job

    def cancel(self, job_id: str) -> Job:
        job = self.get(job_id)
        if not job:
            raise KeyError(job_id)
        if job.status in {JobStatus.COMPLETED, JobStatus.IMPORTED}:
            return job
        return self.update(
            job_id,
            status=JobStatus.CANCELLED,
            error="Cancelled by user",
        )

    def retry(self, job_id: str) -> Job:
        job = self.get(job_id)
        if not job:
            raise KeyError(job_id)
        if job.status not in {JobStatus.FAILED, JobStatus.CANCELLED}:
            return job
        return self.update(
            job_id,
            status=JobStatus.QUEUED,
            error=None,
            stage_progress=0,
            overall_progress=0,
            remote_uid=None,
        )

    def delete(self, job_id: str) -> None:
        job = self.get(job_id)
        if not job:
            raise KeyError(job_id)
        if job.status in ACTIVE_STATUSES:
            raise ValueError("Active jobs must be cancelled before deletion")
        with self.lock, self.connection:
            self.connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))

    def delete_failed(self) -> int:
        with self.lock, self.connection:
            cursor = self.connection.execute(
                "DELETE FROM jobs WHERE status IN (?, ?)",
                (JobStatus.FAILED, JobStatus.CANCELLED),
            )
        return cursor.rowcount
