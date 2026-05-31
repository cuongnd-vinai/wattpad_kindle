#!/usr/bin/env python3
from __future__ import annotations

"""
Manual SMTP email sender.

This script sends a small test email with a text attachment so you can verify
that SMTP delivery works before testing Kindle delivery.

It intentionally avoids the Wattpad crawl pipeline.

Run:
    python scripts/manual_send_email.py
"""

import os
import smtplib
import sys
import tempfile
from email.message import EmailMessage
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue

        if value and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]

        os.environ.setdefault(key, value)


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


def _prompt_bool(prompt: str, default: bool = True) -> bool:
    suffix = " [Y/n]" if default else " [y/N]"
    raw = input(f"{prompt}{suffix}: ").strip().lower()
    if not raw:
        return default
    return raw in {"y", "yes", "1", "true", "on"}


def main() -> int:
    _load_dotenv(ROOT / ".env")

    print("=== Manual SMTP Email Test ===")
    print("This sends a small email with a text attachment.")
    print("Use it to verify that your SMTP account can deliver mail.\n")

    host = _prompt_text("SMTP host", os.getenv("SMTP_HOST", "smtp.gmail.com"))
    port = _prompt_int("SMTP port", int(os.getenv("SMTP_PORT", "587")))
    username = _prompt_text("SMTP username", os.getenv("SMTP_USERNAME", ""))
    password = _prompt_text("SMTP password / app password", os.getenv("SMTP_PASSWORD", ""))
    use_tls = _prompt_bool("Use TLS", os.getenv("SMTP_USE_TLS", "true").lower() in {"1", "true", "yes", "on"})
    sender = _prompt_text("From address", username)
    destination = _prompt_text("Destination email", os.getenv("KINDLE_DESTINATION_EMAIL", ""))

    if not username:
        raise SystemExit("SMTP username is required")
    if not password:
        raise SystemExit("SMTP password is required")
    if not destination:
        raise SystemExit("Destination email is required")

    subject_stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    subject = _prompt_text("Subject", f"[wattpad-kindle-test] SMTP delivery check {subject_stamp}")
    body = _prompt_text(
        "Body",
        "This is a manual SMTP test message. If you receive this, email delivery works.",
    )

    with tempfile.TemporaryDirectory(prefix="smtp-test-") as tempdir:
        temp_path = Path(tempdir)
        attachment = temp_path / "smtp_test_attachment.txt"
        attachment.write_text(
            "This is a manual attachment test.\n"
            f"Generated at: {subject_stamp}\n"
            f"Sender: {sender}\n"
            f"Destination: {destination}\n",
            encoding="utf-8",
        )

        message = EmailMessage()
        message["From"] = sender
        message["To"] = destination
        message["Subject"] = subject
        message.set_content(body)
        message.add_attachment(
            attachment.read_bytes(),
            maintype="text",
            subtype="plain",
            filename=attachment.name,
        )

        print("\nSending email...")
        print(f"Host: {host}:{port}")
        print(f"From: {sender}")
        print(f"To: {destination}")
        print(f"Subject: {subject}")
        print(f"Attachment: {attachment.name}")

        with smtplib.SMTP(host, port, timeout=60) as smtp:
            if use_tls:
                print("Starting TLS...")
                smtp.starttls()
            print(f"Logging in as {username}...")
            smtp.login(username, password)
            smtp.send_message(message)

        print("\nSMTP send completed successfully.")
        print("Check the destination inbox and spam folder.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
