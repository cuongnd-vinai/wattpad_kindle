from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _require(name: str, default: str = "") -> str:
    value = os.getenv(name, default).strip()
    return value


def _require_int(name: str, default: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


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


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_owner_user_id: int
    kindle_destination_email: str
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str
    smtp_use_tls: bool
    data_dir: Path
    db_path: Path
    poll_interval_seconds: int
    health_host: str
    health_port: int


def load_settings() -> Settings:
    _load_dotenv(Path(".env"))

    data_dir = Path(_require("DATA_DIR", "/tmp/wattpad_kindle_data"))
    data_dir.mkdir(parents=True, exist_ok=True)

    return Settings(
        telegram_bot_token=_require("TELEGRAM_BOT_TOKEN"),
        telegram_owner_user_id=_require_int("TELEGRAM_OWNER_USER_ID", 0),
        kindle_destination_email=_require("KINDLE_DESTINATION_EMAIL"),
        smtp_host=_require("SMTP_HOST"),
        smtp_port=_require_int("SMTP_PORT", 587),
        smtp_username=_require("SMTP_USERNAME"),
        smtp_password=_require("SMTP_PASSWORD"),
        smtp_use_tls=_require("SMTP_USE_TLS", "true").lower() in {"1", "true", "yes", "on"},
        data_dir=data_dir,
        db_path=Path(_require("DB_PATH", str(data_dir / "jobs.sqlite3"))),
        poll_interval_seconds=_require_int("POLL_INTERVAL_SECONDS", 5),
        health_host=_require("HEALTH_HOST", "0.0.0.0"),
        health_port=_require_int("HEALTH_PORT", 7860),
    )
