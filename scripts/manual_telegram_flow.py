#!/usr/bin/env python3
from __future__ import annotations

"""
Manual Telegram flow tester.

This script does not talk to the Telegram API.
It uses the same request-flow logic as the production bot so you can
verify message handling before enabling the real bot.

Flow:
    1. Enter a simulated Telegram user id
    2. Paste a Wattpad URL
    3. Enter starting chapter
    4. Enter chapter count or "all"

It prints the exact bot replies you should expect from the production flow.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.request_flow import RequestFlowManager
from app.services.telegram_bot import TelegramBot, TelegramMessage
from app.templates.telegram_messages import unauthorized


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Interactively test the Telegram request flow.")
    parser.add_argument("--owner-user-id", type=int, default=None, help="Authorized Telegram user id.")
    parser.add_argument("--chat-id", type=int, default=None, help="Chat id to simulate.")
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
        return value


def main() -> int:
    args = parse_args()
    print("=== Manual Telegram Flow Test ===")
    owner_user_id = args.owner_user_id if args.owner_user_id is not None else _prompt_int("Nhap Telegram user id duoc phep", default=42)
    chat_id = args.chat_id if args.chat_id is not None else _prompt_int("Nhap chat id", default=1001)

    flow = RequestFlowManager()

    print("\nNhap /cancel bat ky luc de huy.")
    print("Paste link Wattpad hoac mot tin nhan bat ky de test.\n")

    update_id = 1
    while True:
        text = _prompt_text("Telegram message")
        if not text:
            print("Nhap tin nhan khong duoc de trong.")
            continue

        user_id_raw = _prompt_text("User id gui tin nhan", default=str(owner_user_id))
        try:
            user_id = int(user_id_raw)
        except ValueError:
            print("User id khong hop le.")
            continue

        message = TelegramMessage(
            update_id=update_id,
            chat_id=chat_id,
            user_id=user_id,
            text=text,
        )
        update_id += 1

        if message.user_id != owner_user_id:
            print(f"BOT: {unauthorized()}")
            continue

        result = flow.handle(message)
        print(f"BOT: {result.reply}")
        if result.request:
            print("BOT: Da san sang tao job trong pipeline that.")
            print(f"     URL = {result.request.url}")
            print(f"     Start chapter = {result.request.start_chapter}")
            print(f"     Chapter count = {'all' if result.request.chapter_count is None else result.request.chapter_count}")
            break

        print("BOT: Cho thong tin tiep theo...")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
