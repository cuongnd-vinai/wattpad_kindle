from __future__ import annotations

import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.config import load_settings
from app.db import JobStore
from app.services.job_service import JobService
from app.services.mail_service import MailService
from app.services.request_flow import JobRequest, RequestFlowManager
from app.services.notify_service import NotifyService
from app.services.telegram_bot import TelegramBot, TelegramMessage
from app.services.telegram_flow import handle_telegram_message
from app.templates.telegram_messages import job_received
from app.utils.logger import setup_logging
from app.workers.job_worker import JobWorker

logger = logging.getLogger(__name__)


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in {"/", "/health"}:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, format, *args):  # noqa: A003
        return


def run_health_server(host: str, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, name="health-server", daemon=True)
    thread.start()
    return server


def main() -> None:
    setup_logging()
    settings = load_settings()
    logger.info("Loading settings from .env and environment")

    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required")
    if settings.telegram_owner_user_id <= 0:
        raise RuntimeError("TELEGRAM_OWNER_USER_ID is required")

    store = JobStore(settings.db_path)
    job_service = JobService(store)
    request_flow = RequestFlowManager()
    telegram_bot: TelegramBot | None = None

    mail_service = MailService(
        host=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_username,
        password=settings.smtp_password,
        use_tls=settings.smtp_use_tls,
    )
    logger.info("Initialized services and job store at %s", settings.db_path)

    def submit_job(message: TelegramMessage, job_request: JobRequest) -> None:
        assert telegram_bot is not None
        job = job_service.create_job(
            url=job_request.url,
            chat_id=message.chat_id,
            telegram_user_id=message.user_id,
            start_chapter=job_request.start_chapter,
            chapter_count=job_request.chapter_count,
        )
        logger.info(
            "Created job #%s from chat=%s user=%s url=%s start=%s count=%s",
            job.id,
            message.chat_id,
            message.user_id,
            job.url,
            job.start_chapter,
            "all" if job.chapter_count is None else job.chapter_count,
        )
        telegram_bot.send_message(message.chat_id, job_received(job.id))
        worker.submit(job.id)
        logger.info("Queued job #%s for worker", job.id)

    def handle_submission(message: TelegramMessage) -> None:
        assert telegram_bot is not None
        logger.info(
            "Received Telegram message chat=%s user=%s text=%r",
            message.chat_id,
            message.user_id,
            message.text,
        )
        handle_telegram_message(
            client=telegram_bot.client,
            owner_user_id=settings.telegram_owner_user_id,
            message=message,
            flow=request_flow,
            submit_job=submit_job,
        )

    telegram_bot = TelegramBot(
        token=settings.telegram_bot_token,
        owner_user_id=settings.telegram_owner_user_id,
        submit_handler=handle_submission,
    )
    notify_service = NotifyService(telegram_bot.client)
    worker = JobWorker(
        store=store,
        job_service=job_service,
        notify_service=notify_service,
        mail_service=mail_service,
        kindle_destination_email=settings.kindle_destination_email,
        data_dir=settings.data_dir,
    )

    run_health_server(settings.health_host, settings.health_port)
    worker.start()
    telegram_bot.start()
    logger.info("Application started. Polling Telegram and waiting for jobs.")

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        logger.info("Shutting down")
    finally:
        telegram_bot.stop()
        worker.stop()


if __name__ == "__main__":
    main()
