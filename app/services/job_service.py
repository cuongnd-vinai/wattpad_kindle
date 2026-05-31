from __future__ import annotations

from app.db import JobStore
from app.models import JobRecord, JobStatus


class JobService:
    def __init__(self, store: JobStore):
        self.store = store

    def create_job(
        self,
        url: str,
        chat_id: int,
        telegram_user_id: int,
        start_chapter: int = 1,
        chapter_count: int | None = None,
    ) -> JobRecord:
        return self.store.create_job(
            url=url,
            chat_id=chat_id,
            telegram_user_id=telegram_user_id,
            start_chapter=start_chapter,
            chapter_count=chapter_count,
        )

    def mark_running(self, job_id: int, title: str | None = None) -> JobRecord:
        return self.store.update_job(job_id, status=JobStatus.RUNNING, title=title)

    def mark_failed(self, job_id: int, reason: str) -> JobRecord:
        return self.store.update_job(job_id, status=JobStatus.FAILED, error_message=reason)

    def mark_done(self, job_id: int, title: str | None = None, output_path: str | None = None) -> JobRecord:
        return self.store.update_job(
            job_id,
            status=JobStatus.DONE,
            title=title,
            output_path=output_path,
            error_message=None,
        )
