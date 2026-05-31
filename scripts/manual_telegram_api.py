#!/usr/bin/env python3
from __future__ import annotations

"""
Manual Telegram API tester.

This script talks to the real Telegram Bot API, polls for updates, and runs the
same request-flow logic used by the production bot.

Use this to verify that:
    - the bot receives updates from your Telegram account
    - the bot replies through the real Telegram API
    - the URL -> start chapter -> chapter count flow matches production

Run:
    python scripts/manual_telegram_api.py

Notes:
    - The bot token must match the bot you message in Telegram.
    - Only the configured owner user id is accepted.
    - Keep the production bot process stopped while this script is polling the
      same token.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.request_flow import RequestFlowManager
from app.services.telegram_bot import TelegramClient, TelegramMessage, parse_telegram_message
from app.services.telegram_flow import handle_telegram_message


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Poll the real Telegram API and exercise the bot flow.")
    parser.add_argument("--token", default="", help="Telegram bot token. If omitted, you will be prompted.")
    parser.add_argument(
        "--owner-user-id",
        type=int,
        default=None,
        help="Allowed Telegram user id. If omitted, you will be prompted.",
    )
    parser.add_argument(
        "--poll-timeout",
        type=int,
        default=30,
        help="Long-poll timeout in seconds. Defaults to 30.",
    )
    parser.add_argument(
        "--print-json",
        action="store_true",
        help="Print the raw Telegram update JSON for each received update.",
    )
    return parser.parse_args()


def _prompt_text(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{prompt}{suffix}: ").strip()
    return value if value else default


def _prompt_int(prompt: str, default: int | None = None) -> int:
    while True:
        suffix = f" [{default}]" if default is not None else ""
        raw = input(f"{prompt}{suffix}: ").strip()
        if not raw and default is not None:
            return default
        try:
            value = int(raw)
        except ValueError:
            print("Vui long nhap mot so nguyen hop le.")
            continue
        if value < 1:
            print("Gia tri phai lon hon hoac bang 1.")
            continue
        return value


def _print_message(message: TelegramMessage) -> None:
    print(
        f"[update] chat={message.chat_id} user={message.user_id} "
        f"text={message.text!r}"
    )


def main() -> int:
    args = parse_args()
    print("=== Manual Telegram API Test ===")
    print("This script will poll the real Telegram API and send real replies.")

    token = args.token.strip() or _prompt_text("Nhap Telegram bot token")
    if not token:
        raise SystemExit("Telegram bot token is required")

    owner_user_id = args.owner_user_id if args.owner_user_id is not None else _prompt_int("Nhap Telegram user id duoc phep")

    client = TelegramClient(token)
    flow = RequestFlowManager()

    print("\nGui tin nhan cho bot trong Telegram de test.")
    print("Nhap Ctrl+C de dung chuong trinh.\n")

    offset: int | None = None
    try:
        while True:
            updates = client.get_updates(offset=offset, timeout=args.poll_timeout)
            if not updates:
                continue

            for update in updates:
                offset = int(update["update_id"]) + 1
                if args.print_json:
                    print(f"[raw] {json.dumps(update, ensure_ascii=False)}")

                message = parse_telegram_message(update)
                if message is None:
                    print(f"[skip] update_id={update.get('update_id')} khong co text hop le")
                    continue

                _print_message(message)

                def preview_submit_job(_: TelegramMessage, request) -> None:
                    print(
                        "[job-preview] "
                        f"url={request.url} start={request.start_chapter} "
                        f"count={'all' if request.chapter_count is None else request.chapter_count}"
                    )

                result = handle_telegram_message(
                    client=client,
                    owner_user_id=owner_user_id,
                    message=message,
                    flow=flow,
                    submit_job=preview_submit_job,
                )
                print(f"[bot] {result.reply}")
                if result.request_created and result.request is not None:
                    print(
                        "[bot] request created -> "
                        f"url={result.request.url} start={result.request.start_chapter} "
                        f"count={'all' if result.request.chapter_count is None else result.request.chapter_count}"
                    )
    except KeyboardInterrupt:
        print("\nStopping Telegram API test.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
