from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    FAILED = "failed"
    DONE = "done"


@dataclass(slots=True)
class StoryChapter:
    title: str
    content: str


@dataclass(slots=True)
class StoryDocument:
    url: str
    title: str
    chapters: list[StoryChapter]


@dataclass(slots=True)
class JobRecord:
    id: int
    url: str
    title: Optional[str]
    status: JobStatus
    chat_id: int
    telegram_user_id: int
    start_chapter: int
    chapter_count: Optional[int]
    error_message: Optional[str]
    output_path: Optional[str]


@dataclass(slots=True)
class JobResult:
    job: JobRecord
    epub_path: Optional[Path] = None
    error: Optional[str] = None
