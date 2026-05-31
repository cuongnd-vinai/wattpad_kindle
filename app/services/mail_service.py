from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path

logger = logging.getLogger(__name__)


class MailService:
    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        use_tls: bool,
        sender_address: str | None = None,
    ):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.use_tls = use_tls
        self.sender_address = sender_address or username

    def send_epub(self, destination_email: str, subject: str, body: str, epub_path: Path) -> None:
        logger.info("Preparing SMTP email to %s with attachment %s", destination_email, epub_path.name)
        message = EmailMessage()
        message["From"] = self.sender_address
        message["To"] = destination_email
        message["Subject"] = subject
        message.set_content(body)
        message.add_attachment(
            epub_path.read_bytes(),
            maintype="application",
            subtype="epub+zip",
            filename=epub_path.name,
        )

        with smtplib.SMTP(self.host, self.port, timeout=60) as smtp:
            logger.info("Connecting to SMTP server %s:%s", self.host, self.port)
            if self.use_tls:
                logger.info("Starting TLS for SMTP")
                smtp.starttls()
            if self.username:
                logger.info("Logging in as SMTP user %s", self.username)
                smtp.login(self.username, self.password)
            smtp.send_message(message)
        logger.info("SMTP send completed successfully")
