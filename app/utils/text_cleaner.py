from __future__ import annotations

import html
import re


def clean_text(value: str) -> str:
    text = html.unescape(value or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def sanitize_xml_text(value: str) -> str:
    text = value or ""
    # XML 1.0 forbids most control characters except tab, newline, and carriage return.
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", "", text)
    return text


def split_into_paragraphs(text: str) -> list[str]:
    paragraphs = [clean_text(p) for p in re.split(r"\n\s*\n", text)]
    return [p for p in paragraphs if p]
