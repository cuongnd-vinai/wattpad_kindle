from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from app.services.telegram_bot import TelegramMessage, TelegramBot
from app.templates.telegram_messages import (
    ask_chapter_count,
    ask_start_chapter,
    confirm_scope,
    help_missing_url,
    invalid_chapter_count,
    invalid_start_chapter,
)


@dataclass(slots=True)
class JobRequest:
    url: str
    start_chapter: int
    chapter_count: int | None


@dataclass(slots=True)
class FlowResult:
    reply: str
    request: Optional[JobRequest] = None


@dataclass(slots=True)
class _PendingRequest:
    url: str
    start_chapter: int | None = None


class RequestFlowManager:
    def __init__(self):
        self._pending_by_chat: dict[int, _PendingRequest] = {}

    def start(self, chat_id: int, url: str) -> str:
        self._pending_by_chat[chat_id] = _PendingRequest(url=url)
        logger.info("Started request flow chat=%s url=%s", chat_id, url)
        return ask_start_chapter()

    def cancel(self, chat_id: int) -> str:
        self._pending_by_chat.pop(chat_id, None)
        logger.info("Cancelled request flow chat=%s", chat_id)
        return "Da huy yeu cau hien tai."

    def handle(self, message: TelegramMessage) -> FlowResult:
        text = message.text.strip()
        pending = self._pending_by_chat.get(message.chat_id)
        logger.info(
            "Handling request flow chat=%s pending=%s text=%r",
            message.chat_id,
            bool(pending),
            text,
        )

        url = TelegramBot.extract_url(text)
        if url:
            logger.info("Detected Wattpad URL chat=%s url=%s", message.chat_id, url)
            return FlowResult(reply=self.start(message.chat_id, url))

        if pending is None:
            if text.lower() in {"/cancel", "cancel", "huy"}:
                return FlowResult(reply=self.cancel(message.chat_id))
            return FlowResult(reply=help_missing_url())

        if text.lower() in {"/cancel", "cancel", "huy"}:
            return FlowResult(reply=self.cancel(message.chat_id))

        if pending.start_chapter is None:
            try:
                start_chapter = int(text)
            except ValueError:
                logger.info("Invalid start chapter from chat=%s value=%r", message.chat_id, text)
                return FlowResult(reply=invalid_start_chapter())
            if start_chapter < 1:
                logger.info("Rejected start chapter < 1 from chat=%s value=%s", message.chat_id, start_chapter)
                return FlowResult(reply=invalid_start_chapter())
            pending.start_chapter = start_chapter
            logger.info("Recorded start chapter chat=%s start=%s", message.chat_id, start_chapter)
            return FlowResult(reply=ask_chapter_count(start_chapter))

        chapter_count = self._parse_chapter_count(text)
        if chapter_count is None and text.lower() not in {"all", "het", "hết", "tat ca", "tất cả"}:
            logger.info("Invalid chapter count from chat=%s value=%r", message.chat_id, text)
            return FlowResult(reply=invalid_chapter_count())

        request = JobRequest(
            url=pending.url,
            start_chapter=pending.start_chapter,
            chapter_count=chapter_count,
        )
        self._pending_by_chat.pop(message.chat_id, None)
        logger.info(
            "Completed request flow chat=%s url=%s start=%s count=%s",
            message.chat_id,
            request.url,
            request.start_chapter,
            "all" if request.chapter_count is None else request.chapter_count,
        )
        return FlowResult(
            reply=confirm_scope(request.url, request.start_chapter, request.chapter_count),
            request=request,
        )

    def _parse_chapter_count(self, text: str) -> int | None:
        normalized = text.strip().lower()
        if normalized in {"all", "het", "hết", "tat ca", "tất cả"}:
            return None
        try:
            count = int(normalized)
        except ValueError:
            return None
        return count if count >= 1 else None
logger = logging.getLogger(__name__)
