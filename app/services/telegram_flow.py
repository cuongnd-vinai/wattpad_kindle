from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.services.request_flow import JobRequest, RequestFlowManager
from app.services.telegram_bot import TelegramClient, TelegramMessage
from app.templates.telegram_messages import unauthorized


@dataclass(slots=True)
class TelegramFlowResult:
    reply: str
    request_created: bool = False
    request: JobRequest | None = None


def handle_telegram_message(
    *,
    client: TelegramClient,
    owner_user_id: int,
    message: TelegramMessage,
    flow: RequestFlowManager,
    submit_job: Callable[[TelegramMessage, JobRequest], None] | None = None,
) -> TelegramFlowResult:
    if message.user_id != owner_user_id:
        reply = unauthorized()
        client.send_message(message.chat_id, reply)
        return TelegramFlowResult(reply=reply, request_created=False, request=None)

    result = flow.handle(message)
    client.send_message(message.chat_id, result.reply)
    if result.request and submit_job is not None:
        submit_job(message, result.request)
        return TelegramFlowResult(reply=result.reply, request_created=True, request=result.request)
    return TelegramFlowResult(reply=result.reply, request_created=False, request=result.request)
