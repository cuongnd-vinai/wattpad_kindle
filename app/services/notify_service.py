from __future__ import annotations

from app.services.telegram_bot import TelegramClient
from app.templates.telegram_messages import job_done, job_failed


class NotifyService:
    def __init__(self, telegram_client: TelegramClient):
        self.telegram_client = telegram_client

    def notify_done(self, chat_id: int, job_id: int) -> None:
        self.telegram_client.send_message(chat_id, job_done(job_id))

    def notify_failed(self, chat_id: int, job_id: int, reason: str) -> None:
        self.telegram_client.send_message(chat_id, job_failed(job_id, reason))

