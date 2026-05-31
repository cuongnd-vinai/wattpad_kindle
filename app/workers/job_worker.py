from __future__ import annotations

import logging
import queue
import threading
from dataclasses import dataclass
from pathlib import Path

from app.db import JobStore
from app.models import JobRecord, JobStatus, StoryDocument
from app.services.crawl_service import WattpadSourceAdapter
from app.services.epub_service import EpubService
from app.services.job_service import JobService
from app.services.mail_service import MailService
from app.services.notify_service import NotifyService
from app.utils.naming import build_epub_filename
from app.utils.file_store import create_work_dir, remove_path

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class JobContext:
    job_id: int


def prepare_epub_for_job(
    *,
    url: str,
    title: str | None,
    start_chapter: int,
    chapter_count: int | None,
    data_dir: Path,
    adapter: WattpadSourceAdapter | None = None,
    epub_service: EpubService | None = None,
) -> tuple[Path, Path, StoryDocument]:
    crawler = adapter or WattpadSourceAdapter()
    renderer = epub_service or EpubService()
    work_dir = create_work_dir(data_dir, prefix="job-preview")
    logger.info("Preparing EPUB work_dir=%s url=%s start=%s count=%s", work_dir, url, start_chapter, chapter_count)
    raw_html = crawler.download_html(url)
    (work_dir / "raw_wattpad_page.html").write_text(raw_html, encoding="utf-8")
    logger.info("Downloaded raw Wattpad HTML bytes=%s", len(raw_html.encode("utf-8")))
    story = crawler.parse_html(
        url,
        raw_html,
        start_chapter=start_chapter,
        chapter_count=chapter_count,
    )
    logger.info("Parsed story title=%r chapters=%s", story.title, len(story.chapters))
    epub_path = renderer.build_epub(story, work_dir)
    final_epub_path = epub_path.with_name(build_epub_filename(story.title, start_chapter, chapter_count))
    if final_epub_path.exists():
        final_epub_path.unlink()
    epub_path.rename(final_epub_path)
    logger.info("Built EPUB at %s", final_epub_path)
    return work_dir, final_epub_path, story


class JobWorker:
    def __init__(
        self,
        store: JobStore,
        job_service: JobService,
        notify_service: NotifyService,
        mail_service: MailService,
        kindle_destination_email: str,
        data_dir: Path,
    ):
        self.store = store
        self.job_service = job_service
        self.notify_service = notify_service
        self.mail_service = mail_service
        self.kindle_destination_email = kindle_destination_email
        self.data_dir = data_dir
        self.adapter = WattpadSourceAdapter()
        self.epub_service = EpubService()
        self.queue: queue.Queue[JobContext] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="job-worker", daemon=True)
        self._stop_event = threading.Event()

    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self.queue.put(JobContext(job_id=-1))
        self._thread.join(timeout=5)

    def submit(self, job_id: int) -> None:
        logger.info("Submitting job #%s to queue", job_id)
        self.queue.put(JobContext(job_id=job_id))

    def _run(self) -> None:
        logger.info("Job worker thread started")
        while not self._stop_event.is_set():
            ctx = self.queue.get()
            if ctx.job_id == -1 and self._stop_event.is_set():
                return
            try:
                self._process_job(ctx.job_id)
            except Exception as exc:  # pragma: no cover - defensive worker guard
                logger.exception("Job %s crashed", ctx.job_id)
                try:
                    job = self.store.get_job(ctx.job_id)
                    self.job_service.mark_failed(job.id, str(exc))
                    self.notify_service.notify_failed(job.chat_id, job.id, str(exc))
                except Exception:
                    logger.exception("Failed to report crashed job %s", ctx.job_id)
            finally:
                self.queue.task_done()

    def _process_job(self, job_id: int) -> None:
        job = self.store.get_job(job_id)
        logger.info(
            "Starting job #%s url=%s start=%s count=%s chat=%s user=%s",
            job.id,
            job.url,
            job.start_chapter,
            "all" if job.chapter_count is None else job.chapter_count,
            job.chat_id,
            job.telegram_user_id,
        )
        self.job_service.mark_running(job.id)
        try:
            logger.info("Job #%s: crawl and EPUB generation", job.id)
            _work_dir, final_epub_path, story = prepare_epub_for_job(
                url=job.url,
                title=job.title,
                start_chapter=job.start_chapter,
                chapter_count=job.chapter_count,
                data_dir=self.data_dir,
                adapter=self.adapter,
                epub_service=self.epub_service,
            )
            self.job_service.mark_running(job.id, title=story.title)
            logger.info("Job #%s: sending EPUB to Kindle email %s", job.id, self.kindle_destination_email)
            self.mail_service.send_epub(
                destination_email=self.kindle_destination_email,
                subject=story.title,
                body=f"Attached is the EPUB for job #{job.id}.",
                epub_path=final_epub_path,
            )
            self.job_service.mark_done(job.id, title=story.title, output_path=str(final_epub_path))
            logger.info("Job #%s completed successfully", job.id)
            self.notify_service.notify_done(job.chat_id, job.id)
        except Exception as exc:
            logger.exception("Job #%s failed", job.id)
            self.job_service.mark_failed(job.id, str(exc))
            self.notify_service.notify_failed(job.chat_id, job.id, str(exc))
            raise
        finally:
            current = self.store.get_job(job.id)
            if current.output_path:
                logger.info("Cleaning up job #%s output dir %s", job.id, Path(current.output_path).parent)
                remove_path(Path(current.output_path).parent)
