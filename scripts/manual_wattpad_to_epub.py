#!/usr/bin/env python3
from __future__ import annotations

"""
Manual Wattpad pipeline runner.

Stage 2 use-case:
    - provide a Wattpad URL
    - provide a starting chapter and a chapter count
    - crawl the exact range
    - build an EPUB
    - optionally dump raw HTML and cleaned text for inspection

This script mirrors the production pipeline shape closely:
    URL + range -> crawl -> EPUB

Usage:
    python scripts/manual_wattpad_to_epub.py "https://www.wattpad.com/story/..."
    python scripts/manual_wattpad_to_epub.py "URL" --start-chapter 51 --chapter-count 50
    python scripts/manual_wattpad_to_epub.py "URL" --start-chapter 1 --all

Optional debugging:
    python scripts/manual_wattpad_to_epub.py "URL" --dump-raw --dump-clean
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.workers.job_worker import prepare_epub_for_job
from app.utils.text_cleaner import clean_text


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a Wattpad -> EPUB test with chapter range support.")
    parser.add_argument(
        "url",
        nargs="?",
        default="",
        help="Wattpad story or chapter URL to crawl. If omitted, the script will prompt you.",
    )
    parser.add_argument(
        "--start-chapter",
        type=int,
        default=None,
        help="Chapter number to start from. If omitted, the script will prompt you.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--chapter-count",
        type=int,
        default=None,
        help="How many chapters to include starting from --start-chapter. If omitted, the script will prompt you.",
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Crawl all chapters from --start-chapter onward.",
    )
    parser.add_argument(
        "--output-dir",
        default="manual_outputs/stage2",
        help="Directory to write outputs into. Defaults to ./manual_outputs/stage2.",
    )
    parser.add_argument(
        "--dump-raw",
        action="store_true",
        help="Save the raw HTML response to a .html file for inspection.",
    )
    parser.add_argument(
        "--dump-clean",
        action="store_true",
        help="Save the cleaned chapter text to a .txt file for inspection.",
    )
    parser.add_argument(
        "--raw-name",
        default="",
        help="Optional filename for the raw HTML dump. Defaults to a generated name.",
    )
    parser.add_argument(
        "--clean-name",
        default="",
        help="Optional filename for the cleaned text dump. Defaults to a generated name.",
    )
    return parser.parse_args()


def _output_filename(base: str, default_name: str) -> str:
    name = base.strip()
    return name if name else default_name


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


def _prompt_count() -> int | None:
    while True:
        raw = input("Ban muon lay bao nhieu chuong? [all/50/100/custom]: ").strip().lower()
        if raw in {"all", "a", "het", "hết", "tat ca", "tất cả"}:
            return None
        if raw in {"", "50"}:
            return 50
        if raw == "100":
            return 100
        try:
            value = int(raw)
        except ValueError:
            print("Vui long nhap all, 50, 100, hoac mot so nguyen.")
            continue
        if value < 1:
            print("So chuong phai lon hon hoac bang 1.")
            continue
        return value


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    url = args.url.strip() or _prompt_text("Nhap Wattpad URL")
    if not url:
        raise SystemExit("URL is required")

    start_chapter = args.start_chapter if args.start_chapter is not None else _prompt_int("Nhap chuong bat dau", default=1)
    if args.all:
        chapter_count = None
    elif args.chapter_count is not None:
        chapter_count = args.chapter_count
    else:
        chapter_count = _prompt_count()

    if start_chapter < 1:
        raise SystemExit("--start-chapter must be >= 1")
    if chapter_count is not None and chapter_count < 1:
        raise SystemExit("--chapter-count must be >= 1")

    print("[0/4] Request preview")
    print(f"URL: {url}")
    print(f"Start chapter: {start_chapter}")
    print(f"Chapter count: {'all' if chapter_count is None else chapter_count}")

    print("[1/4] Running production pipeline core")
    work_dir, final_epub_path, story = prepare_epub_for_job(
        url=url,
        title=None,
        start_chapter=start_chapter,
        chapter_count=chapter_count,
        data_dir=output_dir,
    )

    visible_epub_path = output_dir / final_epub_path.name
    if visible_epub_path != final_epub_path:
        if visible_epub_path.exists():
            visible_epub_path.unlink()
        final_epub_path.rename(visible_epub_path)
        final_epub_path = visible_epub_path

    raw_html_path = work_dir / "raw_wattpad_page.html"
    if args.dump_raw and raw_html_path.exists():
        raw_name = _output_filename(args.raw_name, "raw_wattpad_page.html")
        raw_path = output_dir / raw_name
        raw_path.write_text(raw_html_path.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"[debug] Raw HTML saved to: {raw_path.resolve()}")
        print(f"[debug] Raw HTML size: {raw_path.stat().st_size} bytes")

    print(f"[debug] Story title: {story.title}")
    print(f"[debug] Chapters returned: {len(story.chapters)}")
    for index, chapter in enumerate(story.chapters[:3], start=start_chapter):
        preview = clean_text(chapter.content).replace("\n", " ")
        print(f"[debug] Chapter {index} preview: {preview[:180]}")

    if args.dump_clean:
        clean_name = _output_filename(args.clean_name, "clean_story.txt")
        clean_path = output_dir / clean_name
        rendered = []
        for chapter in story.chapters:
            rendered.append(f"# {chapter.title}\n\n{chapter.content}")
        clean_path.write_text("\n\n---\n\n".join(rendered), encoding="utf-8")
        print(f"[debug] Clean text saved to: {clean_path.resolve()}")

    print(f"[2/4] EPUB saved to: {final_epub_path.resolve()}")

    print("[3/4] Done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
