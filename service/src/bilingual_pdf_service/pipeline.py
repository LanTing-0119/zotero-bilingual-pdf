from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from .config import ConfigManager, DEEPSEEK_ACCOUNT, DOC2X_ACCOUNT
from .deepseek import DeepSeekClient, TranslationCache
from .doc2x import Doc2XClient, ProviderError
from .models import Doc2XPage, JobStatus
from .renderer import BilingualRenderer
from .store import JobStore

logger = logging.getLogger(__name__)


class QueueWorker:
    def __init__(
        self,
        store: JobStore,
        config: ConfigManager,
        data_dir: Path,
        poll_interval: float = 0.5,
    ):
        self.store = store
        self.config = config
        self.data_dir = data_dir
        self.poll_interval = poll_interval
        self.task: asyncio.Task[None] | None = None
        self.stop_event = asyncio.Event()

    def start(self) -> None:
        if not self.task or self.task.done():
            self.stop_event.clear()
            self.task = asyncio.create_task(self._loop(), name="job-queue-worker")

    async def stop(self) -> None:
        self.stop_event.set()
        if self.task:
            await self.task

    async def _loop(self) -> None:
        while not self.stop_event.is_set():
            job = self.store.next_queued()
            if not job:
                await asyncio.sleep(self.poll_interval)
                continue
            try:
                await self._process(job.id)
            except Exception:
                logger.exception("Job %s failed", job.id)

    async def _process(self, job_id: str) -> None:
        job = self.store.get(job_id)
        if not job:
            return
        source = Path(job.source_path)
        if not source.is_file():
            self.store.update(
                job_id, status=JobStatus.FAILED, error="Source PDF no longer exists"
            )
            return

        doc2x_key = self.config.secrets.get(DOC2X_ACCOUNT)
        deepseek_key = self.config.secrets.get(DEEPSEEK_ACCOUNT)
        if not doc2x_key or not deepseek_key:
            self.store.update(
                job_id,
                status=JobStatus.FAILED,
                error="Doc2X and DeepSeek API keys must be configured",
            )
            return

        attempts = job.attempts + 1
        self.store.update(job_id, attempts=attempts, error=None)
        cache_dir = self.data_dir / "jobs" / job_id
        cache_dir.mkdir(parents=True, exist_ok=True)
        layout_path = cache_dir / "layout.json"

        try:
            if layout_path.exists():
                pages = [
                    Doc2XPage.model_validate(item)
                    for item in json.loads(layout_path.read_text(encoding="utf-8"))
                ]
            else:
                self.store.update(
                    job_id,
                    status=JobStatus.UPLOADING,
                    overall_progress=2,
                    stage_progress=0,
                )
                doc2x = Doc2XClient(
                    doc2x_key, self.config.value.request_timeout_seconds
                )

                async def ocr_progress(value: int, uid: str | None) -> None:
                    current = self.store.get(job_id)
                    if not current or current.status == JobStatus.CANCELLED:
                        raise asyncio.CancelledError
                    status = JobStatus.OCR if value >= 10 else JobStatus.UPLOADING
                    self.store.update(
                        job_id,
                        status=status,
                        stage_progress=value,
                        overall_progress=5 + int(value * 0.35),
                        remote_uid=uid,
                    )

                pages = await doc2x.parse(source, ocr_progress)
                layout_path.write_text(
                    json.dumps(
                        [page.model_dump() for page in pages],
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )

            self.store.update(
                job_id,
                status=JobStatus.TRANSLATING,
                stage_progress=0,
                overall_progress=42,
            )
            translator = DeepSeekClient(
                deepseek_key,
                self.config.value.deepseek_model,
                TranslationCache(self.data_dir),
                self.config.value.request_timeout_seconds,
            )

            async def translation_progress(value: int) -> None:
                current = self.store.get(job_id)
                if not current or current.status == JobStatus.CANCELLED:
                    raise asyncio.CancelledError
                self.store.update(
                    job_id,
                    stage_progress=value,
                    overall_progress=42 + int(value * 0.43),
                )

            translations = await translator.translate(pages, translation_progress)
            self.store.update(
                job_id,
                status=JobStatus.RENDERING,
                stage_progress=0,
                overall_progress=87,
            )
            suffix = self.config.value.output_suffix
            output_path = source.with_name(f"{source.stem}{suffix}.pdf")
            await asyncio.to_thread(
                BilingualRenderer().render,
                source,
                output_path,
                pages,
                translations,
            )
            self.store.update(
                job_id,
                status=JobStatus.COMPLETED,
                stage_progress=100,
                overall_progress=100,
                output_path=str(output_path),
            )
        except asyncio.CancelledError:
            current = self.store.get(job_id)
            if current and current.status != JobStatus.CANCELLED:
                self.store.update(job_id, status=JobStatus.CANCELLED)
        except ProviderError as exc:
            if exc.retryable and attempts < 3:
                await asyncio.sleep(min(2**attempts, 10))
                self.store.update(job_id, status=JobStatus.QUEUED, error=str(exc))
            else:
                self.store.update(job_id, status=JobStatus.FAILED, error=str(exc))
        except Exception as exc:
            self.store.update(job_id, status=JobStatus.FAILED, error=str(exc))

