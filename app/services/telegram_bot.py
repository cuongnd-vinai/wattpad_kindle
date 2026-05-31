from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional
from urllib import parse, request

from app.templates.telegram_messages import unauthorized

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class TelegramMessage:
    update_id: int
    chat_id: int
    user_id: int
    text: str


class TelegramClient:
    def __init__(self, token: str):
        self.token = token

    def send_message(self, chat_id: int, text: str) -> None:
        logger.info("Telegram send_message chat=%s text=%r", chat_id, text[:200])
        self._call("sendMessage", {"chat_id": chat_id, "text": text})

    def _call(self, method: str, payload: dict) -> dict:
        url = f"https://api.telegram.org/bot{self.token}/{method}"
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(url, data=data, headers={"Content-Type": "application/json"})
        with request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get_updates(self, offset: int | None = None, timeout: int = 30) -> list[dict]:
        params = {"timeout": timeout}
        if offset is not None:
            params["offset"] = offset
        query = parse.urlencode(params)
        url = f"https://api.telegram.org/bot{self.token}/getUpdates?{query}"
        req = request.Request(url)
        logger.debug("Polling Telegram updates offset=%s timeout=%s", offset, timeout)
        with request.urlopen(req, timeout=timeout + 10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return payload.get("result", [])


def parse_telegram_message(update: dict) -> TelegramMessage | None:
    message = update.get("message") or update.get("channel_post")
    if not message:
        return None
    from_user = message.get("from") or {}
    text = (message.get("text") or "").strip()
    if not text:
        return None
    return TelegramMessage(
        update_id=int(update["update_id"]),
        chat_id=int(message["chat"]["id"]),
        user_id=int(from_user.get("id", 0)),
        text=text,
    )


class TelegramBot:
    def __init__(
        self,
        token: str,
        owner_user_id: int,
        submit_handler: Callable[[TelegramMessage], None],
    ):
        self.client = TelegramClient(token)
        self.owner_user_id = owner_user_id
        self.submit_handler = submit_handler
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="telegram-bot", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)

    def send_message(self, chat_id: int, text: str) -> None:
        self.client.send_message(chat_id, text)

    def _run(self) -> None:
        offset: Optional[int] = None
        logger.info("Telegram polling loop started")
        while not self._stop_event.is_set():
            try:
                updates = self.client.get_updates(offset=offset, timeout=30)
                if updates:
                    logger.info("Received %s Telegram update(s)", len(updates))
                for update in updates:
                    offset = update["update_id"] + 1
                    message = self._parse_message(update)
                    if message:
                        self._handle_message(message)
            except Exception:  # pragma: no cover - best effort polling loop
                logger.exception("Telegram polling error")
                time.sleep(5)

    def _parse_message(self, update: dict) -> TelegramMessage | None:
        return parse_telegram_message(update)

    def _handle_message(self, message: TelegramMessage) -> None:
        logger.info(
            "Telegram message chat=%s user=%s text=%r",
            message.chat_id,
            message.user_id,
            message.text,
        )
        if message.user_id != self.owner_user_id:
            logger.warning("Rejected unauthorized Telegram user_id=%s", message.user_id)
            self.send_message(message.chat_id, unauthorized())
            return
        self.submit_handler(message)

    @staticmethod
    def extract_url(text: str) -> str | None:
        match = re.search(r"https?://\S+", text)
        return match.group(0).rstrip(").,]}>\"'") if match else None
