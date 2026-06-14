from pathlib import Path

from bilingual_pdf_service.models import JobInput, JobStatus
from bilingual_pdf_service.store import JobStore


def item(path: Path, attachment_id: int = 10) -> JobInput:
    return JobInput(
        source_path=str(path),
        zotero_attachment_id=attachment_id,
        zotero_parent_id=5,
        title="Paper",
    )


def test_batch_queue_is_fifo_and_deduplicated(tmp_path: Path) -> None:
    first_pdf = tmp_path / "first.pdf"
    second_pdf = tmp_path / "second.pdf"
    first_pdf.touch()
    second_pdf.touch()
    store = JobStore(tmp_path / "data")

    jobs, skipped = store.create_many([item(first_pdf), item(second_pdf, 11)])
    duplicate, duplicate_ids = store.create_many([item(first_pdf)])

    assert len(jobs) == 2
    assert skipped == []
    assert duplicate == []
    assert duplicate_ids == [10]
    assert store.next_queued().id == jobs[0].id


def test_failed_job_can_be_retried_without_blocking_queue(tmp_path: Path) -> None:
    first_pdf = tmp_path / "first.pdf"
    second_pdf = tmp_path / "second.pdf"
    first_pdf.touch()
    second_pdf.touch()
    store = JobStore(tmp_path / "data")
    jobs, _ = store.create_many([item(first_pdf), item(second_pdf, 11)])

    store.update(jobs[0].id, status=JobStatus.FAILED, error="network")
    assert store.next_queued().id == jobs[1].id

    retried = store.retry(jobs[0].id)
    assert retried.status == JobStatus.QUEUED
    assert retried.error is None


def test_failed_jobs_can_be_deleted(tmp_path: Path) -> None:
    pdf = tmp_path / "paper.pdf"
    pdf.touch()
    store = JobStore(tmp_path / "data")
    jobs, _ = store.create_many([item(pdf)])
    store.update(jobs[0].id, status=JobStatus.FAILED, error="failed")

    assert store.delete_failed() == 1
    assert store.get(jobs[0].id) is None
