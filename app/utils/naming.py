from __future__ import annotations

import re

from app.utils.text_cleaner import clean_text


def sanitize_filename_component(value: str) -> str:
    value = clean_text(value)
    value = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value or "Untitled"


def format_chapter_range(start_chapter: int, chapter_count: int | None) -> str:
    if chapter_count is None:
        return f"Chap {start_chapter}-End"
    end_chapter = start_chapter + chapter_count - 1
    return f"Chap {start_chapter}-{end_chapter}"


def build_epub_filename(title: str, start_chapter: int, chapter_count: int | None) -> str:
    range_label = format_chapter_range(start_chapter, chapter_count)
    safe_title = sanitize_filename_component(title)
    return f"[{range_label}] {safe_title}.epub"
