from __future__ import annotations

import html
import zipfile
from pathlib import Path
from uuid import uuid4

from app.models import StoryDocument
from app.utils.text_cleaner import clean_text, sanitize_xml_text, split_into_paragraphs


class EpubService:
    def build_epub(self, story: StoryDocument, output_dir: Path) -> Path:
        output_dir.mkdir(parents=True, exist_ok=True)
        epub_path = output_dir / f"{self._slugify(sanitize_xml_text(story.title))}-{uuid4().hex}.epub"

        chapters = []
        for index, chapter in enumerate(story.chapters, start=1):
            content = sanitize_xml_text(clean_text(chapter.content))
            paragraphs = split_into_paragraphs(content) or [content]
            html_content = self._chapter_html(chapter.title, paragraphs)
            chapters.append((f"chapter-{index}.xhtml", html_content, sanitize_xml_text(chapter.title)))

        with zipfile.ZipFile(epub_path, "w") as zf:
            zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            zf.writestr("META-INF/container.xml", self._container_xml())
            zf.writestr("OEBPS/content.opf", self._content_opf(story, chapters))
            zf.writestr("OEBPS/toc.ncx", self._toc_ncx(story, chapters))
            for filename, html_content, _ in chapters:
                zf.writestr(f"OEBPS/{filename}", html_content)

        return epub_path

    def _slugify(self, value: str) -> str:
        value = "".join(ch.lower() if ch.isalnum() else "-" for ch in value)
        value = "-".join(part for part in value.split("-") if part)
        return value or "story"

    def _container_xml(self) -> str:
        return """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

    def _chapter_html(self, title: str, paragraphs: list[str]) -> str:
        safe_title = sanitize_xml_text(clean_text(title))
        body = "".join(f"<p>{html.escape(sanitize_xml_text(paragraph))}</p>" for paragraph in paragraphs)
        return f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
  <head>
    <title>{html.escape(safe_title)}</title>
  </head>
  <body>
    <h1>{html.escape(safe_title)}</h1>
    {body}
  </body>
</html>
"""

    def _content_opf(self, story: StoryDocument, chapters: list[tuple[str, str, str]]) -> str:
        manifest = []
        spine = []
        for index, (filename, _, _) in enumerate(chapters, start=1):
            manifest.append(f'<item id="chap{index}" href="{filename}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="chap{index}"/>')
        manifest_items = "\n    ".join(manifest)
        spine_items = "\n    ".join(spine)
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="bookid" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>{html.escape(sanitize_xml_text(clean_text(story.title)))}</dc:title>
    <dc:language>en</dc:language>
    <dc:identifier id="bookid">{html.escape(sanitize_xml_text(story.url))}</dc:identifier>
  </metadata>
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    {manifest_items}
  </manifest>
  <spine toc="ncx">
    {spine_items}
  </spine>
</package>
"""

    def _toc_ncx(self, story: StoryDocument, chapters: list[tuple[str, str, str]]) -> str:
        nav_points = []
        for index, (filename, _, chapter_title) in enumerate(chapters, start=1):
            nav_points.append(
                f"""
    <navPoint id="navPoint-{index}" playOrder="{index}">
      <navLabel><text>{html.escape(chapter_title)}</text></navLabel>
      <content src="{filename}"/>
    </navPoint>"""
            )
        nav_points_text = "\n".join(nav_points)
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="{html.escape(sanitize_xml_text(story.url))}"/>
  </head>
  <docTitle><text>{html.escape(sanitize_xml_text(clean_text(story.title)))}</text></docTitle>
  <navMap>{nav_points_text}
  </navMap>
</ncx>
"""
