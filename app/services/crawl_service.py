from __future__ import annotations

import gzip
import json
import logging
import re
import zlib
from html.parser import HTMLParser
from urllib import parse, request
from urllib.error import URLError

from app.adapters.source_adapter import SourceAdapter
from app.models import StoryChapter, StoryDocument
from app.utils.text_cleaner import clean_text, split_into_paragraphs

logger = logging.getLogger(__name__)


class _HtmlTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self.in_title = False
        self.in_body = False
        self.text_chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag in {"script", "style", "noscript"}:
            self._skip_depth += 1
            return
        if tag == "title":
            self.in_title = True
        if tag in {"article", "main", "body"}:
            self.in_body = True
        if tag == "meta":
            if attrs_dict.get("property") == "og:title" and attrs_dict.get("content"):
                self.title = attrs_dict["content"]

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if tag == "title":
            self.in_title = False
        if tag in {"article", "main", "body"}:
            self.in_body = False

    def handle_data(self, data):
        if self._skip_depth > 0:
            return
        text = data.strip()
        if not text:
            return
        if self.in_title and not self.title:
            self.title = text
        if self.in_body:
            self.text_chunks.append(text)


class _PanelReadingExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_panel = 0
        self._current: list[str] = []
        self._chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        classes = attrs_dict.get("class", "")
        if tag in {"script", "style", "noscript"}:
            self._skip_depth += 1
            return
        if tag == "div" and "panel-reading" in classes:
            self._in_panel += 1
        if self._in_panel > 0 and tag in {"br", "p", "div", "li", "section", "article", "header", "footer"}:
            self._flush_current()

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._in_panel > 0 and tag in {"p", "div", "li", "section", "article", "header", "footer"}:
            self._flush_current()
        if tag == "div" and self._in_panel > 0:
            self._in_panel -= 1

    def handle_data(self, data):
        if self._skip_depth > 0 or self._in_panel <= 0:
            return
        text = clean_text(data)
        if text:
            self._current.append(text)

    def _flush_current(self):
        chunk = clean_text(" ".join(self._current))
        if chunk:
            self._chunks.append(chunk)
        self._current = []

    def text(self) -> str:
        self._flush_current()
        return "\n\n".join(chunk for chunk in self._chunks if chunk)


class _StoryTextHtmlToText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._current: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"br"}:
            self._flush_current()
        if tag in {"p", "div", "li", "section", "article", "header", "footer", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self._flush_current()

    def handle_endtag(self, tag):
        if tag in {"p", "div", "li", "section", "article", "header", "footer", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self._flush_current()

    def handle_data(self, data):
        text = clean_text(data)
        if text:
            self._current.append(text)

    def _flush_current(self):
        chunk = clean_text(" ".join(self._current))
        if chunk:
            self._chunks.append(chunk)
        self._current = []

    def text(self) -> str:
        self._flush_current()
        return "\n\n".join(chunk for chunk in self._chunks if chunk)


class _StoryMetadata:
    def __init__(self, story_title: str, chapter_title: str, text_url: str | None, part_ids: list[int], page_count: int):
        self.story_title = story_title
        self.chapter_title = chapter_title
        self.text_url = text_url
        self.part_ids = part_ids
        self.page_count = page_count


class WattpadSourceAdapter(SourceAdapter):
    def fetch(
        self,
        url: str,
        start_chapter: int = 1,
        chapter_count: int | None = None,
    ) -> StoryDocument:
        logger.info("Fetching Wattpad story url=%s start=%s count=%s", url, start_chapter, chapter_count)
        html = self.download_html(url)
        return self.parse_html(url, html, start_chapter=start_chapter, chapter_count=chapter_count)

    def download_html(self, url: str) -> str:
        return self._download(url)

    def parse_html(
        self,
        url: str,
        html: str,
        start_chapter: int = 1,
        chapter_count: int | None = None,
    ) -> StoryDocument:
        metadata = self._extract_metadata(html)
        logger.info(
            "Extracted metadata title=%r chapter_title=%r parts=%s pages=%s",
            metadata.story_title,
            metadata.chapter_title,
            len(metadata.part_ids),
            metadata.page_count,
        )
        if metadata.text_url and metadata.part_ids:
            logger.info("Using Wattpad storytext endpoint for %s part(s)", len(metadata.part_ids))
            chapters = self._fetch_storytext_chapters(metadata, start_chapter=start_chapter, chapter_count=chapter_count)
            if chapters:
                logger.info("Fetched %s chapter(s) from storytext", len(chapters))
                return StoryDocument(url=url, title=metadata.story_title, chapters=chapters)

        # Fallback for pages where Wattpad does not expose the storytext endpoint
        # in a parseable way. Prefer the actual reading block inside the reader
        # so we avoid pulling in scripts and page chrome.
        body_text = self._extract_reading_pages_text(url, html)
        if not body_text:
            logger.info("Falling back to raw HTML text extraction")
            extractor = _HtmlTextExtractor()
            extractor.feed(html)
            body_text = clean_text("\n".join(extractor.text_chunks))

        extractor = _HtmlTextExtractor()
        extractor.feed(html)
        title = clean_text(metadata.story_title or extractor.title or self._fallback_title(html) or "Untitled story")
        body_text = self._strip_title_from_body(body_text, title)
        paragraphs = split_into_paragraphs(body_text)
        if not paragraphs:
            raise ValueError("Could not extract story content from Wattpad page")
        chapters = [StoryChapter(title=metadata.chapter_title or "Chapter 1", content="\n\n".join(paragraphs))]
        logger.info("Built fallback story with %s paragraph(s)", len(paragraphs))
        return StoryDocument(url=url, title=title, chapters=chapters)

    def _download(self, url: str) -> str:
        logger.debug("Downloading URL %s", url)
        req = request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept-Encoding": "gzip, deflate",
            },
        )
        with request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            encoding = (resp.headers.get("Content-Encoding") or "").lower()
            if "gzip" in encoding:
                raw = gzip.decompress(raw)
            elif "deflate" in encoding:
                try:
                    raw = zlib.decompress(raw)
                except zlib.error:
                    raw = zlib.decompress(raw, -zlib.MAX_WBITS)

            content_type = resp.headers.get("Content-Type") or ""
            charset_match = re.search(r"charset=([^\s;]+)", content_type, flags=re.IGNORECASE)
            charset = charset_match.group(1).strip("\"'") if charset_match else "utf-8"
            try:
                return raw.decode(charset, errors="replace")
            except LookupError:
                return raw.decode("utf-8", errors="replace")

    def _extract_metadata(self, html: str) -> _StoryMetadata:
        story_title = self._extract_story_title(html)
        chapter_title = self._extract_chapter_title(html)
        text_url = self._extract_text_url(html)
        part_ids = self._extract_part_ids(html)
        page_count = self._extract_page_count(html)
        return _StoryMetadata(
            story_title=story_title,
            chapter_title=chapter_title,
            text_url=text_url,
            part_ids=part_ids,
            page_count=page_count,
        )

    def _extract_story_title(self, html: str) -> str:
        patterns = [
            r'<div class="toc-header text-center">\s*<h6><a[^>]*>\s*(?P<title>.*?)\s*</a></h6>',
            r'"group":\{"id":"\d+","title":"(?P<title>(?:\\.|[^"])*)"',
            r"<title>(?P<title>[^<]+)</title>",
        ]
        for pattern in patterns:
            match = re.search(pattern, html, flags=re.DOTALL)
            if match:
                return clean_text(json.loads(f'"{match.group("title")}"')) if match.group("title").startswith("\\") or '"' in match.group("title") or "\\u" in match.group("title") else clean_text(match.group("title"))
        return "Untitled story"

    def _extract_chapter_title(self, html: str) -> str:
        patterns = [
            r'<div class="part-title">\s*(?P<title>.*?)\s*<div class="part-meta">',
            r'"parts":\[\{"id":\d+,"title":"(?P<title>(?:\\.|[^"])*)"',
        ]
        for pattern in patterns:
            match = re.search(pattern, html, flags=re.DOTALL)
            if match:
                raw = match.group("title")
                try:
                    return clean_text(json.loads(f'"{raw}"'))
                except Exception:
                    return clean_text(raw)
        return "Chapter 1"

    def _extract_text_url(self, html: str) -> str | None:
        match = re.search(r'"text_url":\{"text":"(?P<url>[^"]+)"', html)
        if match:
            return match.group("url")
        return None

    def _extract_page_count(self, html: str) -> int:
        match = re.search(r'"pages":(?P<count>\d+)', html)
        if match:
            return int(match.group("count"))
        return 1

    def _extract_part_ids(self, html: str) -> list[int]:
        matches = re.finditer(r'"parts":\[(?P<body>.*?)\]', html, flags=re.DOTALL)
        part_ids: list[int] = []
        for match in matches:
            body = match.group("body")
            for item in re.finditer(r'\{"id":(?P<id>\d+),"title":"(?P<title>(?:\\.|[^"])*)","url":"(?P<url>(?:\\.|[^"])*)"', body):
                part_ids.append(int(item.group("id")))
        return part_ids

    def _fetch_storytext_chapters(
        self,
        metadata: _StoryMetadata,
        start_chapter: int = 1,
        chapter_count: int | None = None,
    ) -> list[StoryChapter]:
        if start_chapter < 1:
            raise ValueError("start_chapter must be >= 1")
        if chapter_count is not None and chapter_count < 1:
            raise ValueError("chapter_count must be >= 1")

        start_index = start_chapter - 1
        end_index = None if chapter_count is None else start_index + chapter_count
        selected_part_ids = metadata.part_ids[start_index:end_index]
        if not selected_part_ids:
            raise ValueError("Requested chapter range is empty")

        chapters: list[StoryChapter] = []
        for index, part_id in enumerate(selected_part_ids, start=start_chapter):
            logger.info("Fetching part_id=%s chapter_index=%s", part_id, index)
            html_snippet = self._download_storytext(metadata.text_url, part_id, metadata.page_count)
            text = self._storytext_to_text(html_snippet)
            if not text:
                logger.warning("Empty storytext for part_id=%s", part_id)
                continue
            chapter_title = metadata.chapter_title if len(selected_part_ids) == 1 else f"Chapter {index}"
            chapters.append(StoryChapter(title=chapter_title, content=text))
        return chapters

    def _download_storytext(self, text_url: str, part_id: int, page_count: int) -> str:
        if text_url:
            base_url = text_url
        else:
            base_url = f"https://www.wattpad.com/apiv2/storytext?id={part_id}"

        pages_to_try = [0] + list(range(1, max(page_count, 1) + 1))

        for page in pages_to_try:
            page_url = f"{base_url}{page}" if base_url.endswith("=") else f"{base_url}&page={page}"
            try:
                logger.debug("Trying storytext page=%s part_id=%s url=%s", page, part_id, page_url)
                snippet = self._download(page_url)
                if snippet.strip():
                    return snippet
            except Exception:
                logger.exception("Failed to download Wattpad storytext page %s for part %s", page, part_id)

        # Fallback to a page-less request if paginated fetch fails.
        try:
            fallback_url = base_url.rstrip("=") if base_url.endswith("=") else base_url
            return self._download(fallback_url)
        except Exception:
            logger.exception("Failed to download Wattpad storytext fallback for part %s", part_id)
            return ""

    def _storytext_to_text(self, content: str) -> str:
        raw = content.strip()
        if not raw:
            return ""
        if raw.startswith("{"):
            try:
                payload = json.loads(raw)
                for key in ("text", "html", "body", "content"):
                    value = payload.get(key)
                    if isinstance(value, str) and value.strip():
                        raw = value
                        break
            except json.JSONDecodeError:
                pass

        parser = _StoryTextHtmlToText()
        parser.feed(raw)
        text = parser.text()
        if text:
            logger.debug("Parsed storytext HTML into %s character(s)", len(text))
            return text
        return clean_text(raw)

    def _extract_preformatted_reading_text(self, html: str) -> str:
        match = re.search(
            r'panel-reading"[^>]*>\s*<pre>(?P<body>.*?)</pre>',
            html,
            flags=re.DOTALL | re.IGNORECASE,
        )
        if match:
            parser = _StoryTextHtmlToText()
            parser.feed(match.group("body"))
            text = parser.text()
            if text:
                return text
            return clean_text(match.group("body"))
        return ""

    def _extract_next_page_url(self, current_url: str, html: str) -> str | None:
        match = re.search(r'<link\s+rel="next"\s+href="([^"]+)"', html, flags=re.IGNORECASE)
        if not match:
            return None
        return parse.urljoin(current_url, match.group(1))

    def _extract_reading_pages_text(self, current_url: str, html: str, max_pages: int = 10) -> str:
        pages: list[str] = []
        visited: set[str] = set()
        next_url: str | None = current_url
        current_html = html

        for _ in range(max_pages):
            if next_url in visited:
                break
            visited.add(next_url)

            page_text = self._extract_preformatted_reading_text(current_html)
            if page_text:
                pages.append(page_text)

            next_url = self._extract_next_page_url(next_url, current_html)
            if not next_url:
                break
            try:
                current_html = self._download(next_url)
            except URLError:
                logger.exception("Failed to download Wattpad next page %s", next_url)
                break

        return "\n\n".join(pages)

    def _fallback_title(self, html: str) -> str | None:
        patterns = [
            r'<meta\s+property="og:title"\s+content="([^"]+)"',
            r"<title>([^<]+)</title>",
        ]
        for pattern in patterns:
            match = re.search(pattern, html, flags=re.IGNORECASE)
            if match:
                return match.group(1)
        return None

    def _strip_title_from_body(self, body: str, title: str) -> str:
        normalized_title = title.strip().lower()
        lines = [line for line in body.splitlines() if line.strip()]
        if lines and lines[0].strip().lower() == normalized_title:
            return "\n".join(lines[1:])
        return body
