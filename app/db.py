from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable, Optional

from app.models import JobRecord, JobStatus


class JobStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL,
                    title TEXT,
                    status TEXT NOT NULL,
                    chat_id INTEGER NOT NULL,
                    telegram_user_id INTEGER NOT NULL,
                    start_chapter INTEGER NOT NULL DEFAULT 1,
                    chapter_count INTEGER,
                    error_message TEXT,
                    output_path TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self._ensure_columns(conn)

    def _ensure_columns(self, conn: sqlite3.Connection) -> None:
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(jobs)").fetchall()
        }
        if "start_chapter" not in columns:
            conn.execute("ALTER TABLE jobs ADD COLUMN start_chapter INTEGER NOT NULL DEFAULT 1")
        if "chapter_count" not in columns:
            conn.execute("ALTER TABLE jobs ADD COLUMN chapter_count INTEGER")

    def create_job(
        self,
        url: str,
        chat_id: int,
        telegram_user_id: int,
        start_chapter: int = 1,
        chapter_count: int | None = None,
    ) -> JobRecord:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO jobs (url, status, chat_id, telegram_user_id, start_chapter, chapter_count)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (url, JobStatus.QUEUED.value, chat_id, telegram_user_id, start_chapter, chapter_count),
            )
            job_id = int(cur.lastrowid)
        return self.get_job(job_id)

    def update_job(
        self,
        job_id: int,
        *,
        status: Optional[JobStatus] = None,
        title: Optional[str] = None,
        error_message: Optional[str] = None,
        output_path: Optional[str] = None,
    ) -> JobRecord:
        fields: list[str] = []
        params: list[object] = []
        if status is not None:
            fields.append("status = ?")
            params.append(status.value)
        if title is not None:
            fields.append("title = ?")
            params.append(title)
        if error_message is not None:
            fields.append("error_message = ?")
            params.append(error_message)
        if output_path is not None:
            fields.append("output_path = ?")
            params.append(output_path)
        if not fields:
            return self.get_job(job_id)

        fields.append("updated_at = CURRENT_TIMESTAMP")
        params.append(job_id)
        query = f"UPDATE jobs SET {', '.join(fields)} WHERE id = ?"
        with self._connect() as conn:
            conn.execute(query, params)
        return self.get_job(job_id)

    def get_job(self, job_id: int) -> JobRecord:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(f"Job {job_id} not found")
        return self._row_to_job(row)

    def get_latest_active_job(self) -> Optional[JobRecord]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM jobs
                WHERE status IN (?, ?)
                ORDER BY id DESC
                LIMIT 1
                """,
                (JobStatus.QUEUED.value, JobStatus.RUNNING.value),
            ).fetchone()
        return self._row_to_job(row) if row else None

    def _row_to_job(self, row: sqlite3.Row) -> JobRecord:
        return JobRecord(
            id=int(row["id"]),
            url=str(row["url"]),
            title=row["title"],
            status=JobStatus(str(row["status"])),
            chat_id=int(row["chat_id"]),
            telegram_user_id=int(row["telegram_user_id"]),
            start_chapter=int(row["start_chapter"] or 1),
            chapter_count=int(row["chapter_count"]) if row["chapter_count"] is not None else None,
            error_message=row["error_message"],
            output_path=row["output_path"],
        )
