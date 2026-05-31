from __future__ import annotations

import shutil
import tempfile
import unittest
import gzip
import zipfile
from pathlib import Path
from unittest import mock

from app.db import JobStore
from app.models import StoryChapter, StoryDocument
from app.services.crawl_service import WattpadSourceAdapter
from app.services.epub_service import EpubService
from app.services.job_service import JobService
from app.services.request_flow import RequestFlowManager
from app.services.telegram_bot import TelegramBot
from app.services.telegram_flow import handle_telegram_message
from app.utils.naming import build_epub_filename
from app.workers.job_worker import JobWorker, prepare_epub_for_job


class FakeTelegramClient:
    def __init__(self):
        self.messages: list[tuple[int, str]] = []

    def send_message(self, chat_id: int, text: str) -> None:
        self.messages.append((chat_id, text))


class FakeNotifyService:
    def __init__(self, client: FakeTelegramClient):
        self.telegram_client = client

    def notify_done(self, chat_id: int, job_id: int) -> None:
        self.telegram_client.send_message(chat_id, f"done:{job_id}")

    def notify_failed(self, chat_id: int, job_id: int, reason: str) -> None:
        self.telegram_client.send_message(chat_id, f"failed:{job_id}:{reason}")


class FakeMailService:
    def __init__(self):
        self.sent: list[tuple[str, str, str, Path]] = []

    def send_epub(self, destination_email: str, subject: str, body: str, epub_path: Path) -> None:
        self.sent.append((destination_email, subject, body, epub_path))


class FakeAdapter:
    def fetch(self, url: str, start_chapter: int = 1, chapter_count: int | None = None) -> StoryDocument:
        return StoryDocument(
            url=url,
            title="Sample Story",
            chapters=[StoryChapter(title="Chapter 1", content="Hello\n\nWorld")],
        )

    def download_html(self, url: str) -> str:
        return "<html></html>"

    def parse_html(
        self,
        url: str,
        html: str,
        start_chapter: int = 1,
        chapter_count: int | None = None,
    ) -> StoryDocument:
        chapters = [StoryChapter(title=f"Chapter {start_chapter}", content="Hello\n\nWorld")]
        return StoryDocument(url=url, title="Sample Story", chapters=chapters)


class FakeHTTPResponse:
    def __init__(self, html: str, *, content_encoding: str = "", content_type: str = "text/html; charset=utf-8"):
        self._html = html.encode("utf-8")
        self.headers = {
            "Content-Encoding": content_encoding,
            "Content-Type": content_type,
        }

    def read(self) -> bytes:
        return self._html

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class GzipHTTPResponse:
    def __init__(self, payload: bytes):
        self._payload = payload
        self.headers = {
            "Content-Encoding": "gzip",
            "Content-Type": "text/html; charset=utf-8",
        }

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.mkdtemp(prefix="wattpad-kindle-test-")
        self.base = Path(self.tempdir)
        self.db_path = self.base / "jobs.sqlite3"
        self.store = JobStore(self.db_path)
        self.job_service = JobService(self.store)

    def tearDown(self) -> None:
        shutil.rmtree(self.tempdir, ignore_errors=True)

    def test_extract_url(self) -> None:
        url = TelegramBot.extract_url("please crawl https://www.wattpad.com/story/12345 thanks")
        self.assertEqual(url, "https://www.wattpad.com/story/12345")

    def test_handle_telegram_message_uses_shared_flow(self) -> None:
        fake_client = FakeTelegramClient()
        flow = RequestFlowManager()
        seen_requests: list[tuple[str, int, int | None]] = []

        def submit_job(message, request) -> None:
            seen_requests.append((request.url, request.start_chapter, request.chapter_count))
            self.assertEqual(message.chat_id, 1001)

        UnauthorizedMsg = type("Msg", (), {"chat_id": 1001, "user_id": 7, "text": "hello"})
        first = handle_telegram_message(
            client=fake_client,
            owner_user_id=42,
            message=UnauthorizedMsg(),
            flow=flow,
            submit_job=submit_job,
        )
        self.assertEqual(first.reply, "Ban khong co quyen su dung bot nay.")
        self.assertEqual(fake_client.messages[-1][1], "Ban khong co quyen su dung bot nay.")
        self.assertFalse(first.request_created)
        self.assertFalse(seen_requests)

        message1 = type("Msg", (), {"chat_id": 1001, "user_id": 42, "text": "https://www.wattpad.com/story/123"})()
        result1 = flow.handle(message1)
        self.assertIsNone(result1.request)
        self.assertIn("chuong so may", result1.reply.lower())

        message2 = type("Msg", (), {"chat_id": 1001, "user_id": 42, "text": "5"})()
        result2 = flow.handle(message2)
        self.assertIsNone(result2.request)
        self.assertIn("lay bao nhieu chuong", result2.reply.lower())

        message3 = type("Msg", (), {"chat_id": 1001, "user_id": 42, "text": "10"})()
        result3 = handle_telegram_message(
            client=fake_client,
            owner_user_id=42,
            message=message3,
            flow=flow,
            submit_job=submit_job,
        )
        self.assertTrue(result3.request_created)
        self.assertIsNotNone(result3.request)
        self.assertEqual(result3.request.url, "https://www.wattpad.com/story/123")
        self.assertEqual(result3.request.start_chapter, 5)
        self.assertEqual(result3.request.chapter_count, 10)
        self.assertTrue(any("Da nhan link" in msg for _, msg in fake_client.messages))
        self.assertEqual(seen_requests[-1], ("https://www.wattpad.com/story/123", 5, 10))

    def test_request_flow_collects_start_and_count(self) -> None:
        flow = RequestFlowManager()
        first = flow.handle(
            type("Msg", (), {"chat_id": 1, "user_id": 42, "text": "https://www.wattpad.com/story/123"})()
        )
        self.assertIsNone(first.request)
        self.assertIn("chuong so may", first.reply.lower())

        second = flow.handle(type("Msg", (), {"chat_id": 1, "user_id": 42, "text": "51"})())
        self.assertIsNone(second.request)
        self.assertIn("lay bao nhieu chuong", second.reply.lower())

        third = flow.handle(type("Msg", (), {"chat_id": 1, "user_id": 42, "text": "50"})())
        self.assertIsNotNone(third.request)
        self.assertEqual(third.request.start_chapter, 51)
        self.assertEqual(third.request.chapter_count, 50)
        self.assertIn("chuong 51 den 100", third.reply.lower())

    def test_epub_filename_format(self) -> None:
        name = build_epub_filename("Sample Story", 5, 10)
        self.assertEqual(name, "[Chap 5-14] Sample Story.epub")

    def test_prepare_epub_for_job_uses_shared_pipeline(self) -> None:
        work_dir, epub_path, story = prepare_epub_for_job(
            url="https://www.wattpad.com/story/12345",
            title=None,
            start_chapter=5,
            chapter_count=10,
            data_dir=self.base,
            adapter=FakeAdapter(),
            epub_service=EpubService(),
        )
        self.assertTrue(work_dir.exists())
        self.assertTrue(epub_path.name.startswith("[Chap 5-14] "))
        self.assertEqual(story.title, "Sample Story")

    def test_epub_generation(self) -> None:
        epub = EpubService().build_epub(
            StoryDocument(
                url="https://example.com/story",
                title="Sample Story",
                chapters=[StoryChapter(title="Chapter 1", content="Paragraph 1\n\nParagraph 2")],
            ),
            self.base,
        )
        self.assertTrue(epub.exists())
        with zipfile.ZipFile(epub) as zf:
            self.assertIn("mimetype", zf.namelist())
            self.assertIn("OEBPS/content.opf", zf.namelist())
            self.assertIn("OEBPS/chapter-1.xhtml", zf.namelist())

    def test_epub_sanitizes_invalid_xml_characters(self) -> None:
        epub = EpubService().build_epub(
            StoryDocument(
                url="https://example.com/story",
                title="Sample Story",
                chapters=[StoryChapter(title="Chapter 1", content="Hello\x08World")],
            ),
            self.base,
        )
        with zipfile.ZipFile(epub) as zf:
            chapter_html = zf.read("OEBPS/chapter-1.xhtml").decode("utf-8")
            self.assertNotIn("\x08", chapter_html)
            self.assertIn("HelloWorld", chapter_html)

    def test_crawl_to_epub_pipeline(self) -> None:
        html = """
        <html>
          <head>
            <meta property="og:title" content="My Wattpad Story">
            <title>My Wattpad Story</title>
          </head>
          <body>
            <article>
              <h1>My Wattpad Story</h1>
              <p>Chapter one line one.</p>
              <p>Chapter one line two.</p>
            </article>
          </body>
        </html>
        """

        with mock.patch("app.services.crawl_service.request.urlopen", return_value=FakeHTTPResponse(html)):
            story = WattpadSourceAdapter().fetch("https://www.wattpad.com/story/12345")

        self.assertEqual(story.title, "My Wattpad Story")
        self.assertEqual(len(story.chapters), 1)
        self.assertIn("Chapter one line one.", story.chapters[0].content)

        epub = EpubService().build_epub(story, self.base)
        self.assertTrue(epub.exists())
        with zipfile.ZipFile(epub) as zf:
            self.assertIn("OEBPS/content.opf", zf.namelist())
            chapter_html = zf.read("OEBPS/chapter-1.xhtml").decode("utf-8")
            self.assertIn("Chapter one line one.", chapter_html)
            self.assertIn("Chapter one line two.", chapter_html)

    def test_wattpad_storytext_is_used_for_body(self) -> None:
        story_page_html = """
        <html>
          <body>
            <div class="toc-header text-center">
              <h6><a href="/story/123">My Wattpad Story</a></h6>
            </div>
            <div class="part-title">
              Chapter One
              <div class="part-meta"></div>
            </div>
            "pages":2,"text_url":{"text":"https://www.wattpad.com/apiv2/?m=storytext&id=111&page=","refresh_token":""},
            "parts":[{"id":111,"title":"Chapter One","url":"https://www.wattpad.com/111-chapter-one"}],
            "description":"This is only the description"
          </body>
        </html>
        """
        storytext_html = """
        <p data-p-id="1">First paragraph.</p>
        <p data-p-id="2">Second paragraph.</p>
        """

        def fake_download(url: str) -> str:
            if "storytext" in url:
                return storytext_html
            return story_page_html

        adapter = WattpadSourceAdapter()
        adapter._download = fake_download  # type: ignore[method-assign]
        story = adapter.fetch("https://www.wattpad.com/story/123")

        self.assertEqual(story.title, "My Wattpad Story")
        self.assertEqual(len(story.chapters), 1)
        self.assertEqual(story.chapters[0].title, "Chapter One")
        self.assertIn("First paragraph.", story.chapters[0].content)
        self.assertIn("Second paragraph.", story.chapters[0].content)
        self.assertNotIn("This is only the description", story.chapters[0].content)

    def test_downloads_gzip_encoded_storytext(self) -> None:
        story_page_html = """
        <html>
          <body>
            <div class="toc-header text-center">
              <h6><a href="/story/123">My Wattpad Story</a></h6>
            </div>
            "pages":1,"text_url":{"text":"https://www.wattpad.com/apiv2/?m=storytext&id=111&page=","refresh_token":""},
            "parts":[{"id":111,"title":"Chapter One","url":"https://www.wattpad.com/111-chapter-one"}]
          </body>
        </html>
        """
        storytext_html = """
        <p data-p-id="1">First paragraph.</p>
        <p data-p-id="2">Second paragraph.</p>
        """
        compressed_storytext = gzip.compress(storytext_html.encode("utf-8"))

        adapter = WattpadSourceAdapter()
        with mock.patch("app.services.crawl_service.request.urlopen") as mocked_urlopen:
            # first call for story page, second call for storytext
            mocked_urlopen.side_effect = [FakeHTTPResponse(story_page_html), GzipHTTPResponse(compressed_storytext)]
            story = adapter.fetch("https://www.wattpad.com/story/123")

        self.assertIn("First paragraph.", story.chapters[0].content)
        self.assertIn("Second paragraph.", story.chapters[0].content)

    def test_worker_pipeline_success(self) -> None:
        fake_client = FakeTelegramClient()
        notify = FakeNotifyService(fake_client)
        mail = FakeMailService()
        worker = JobWorker(
            store=self.store,
            job_service=self.job_service,
            notify_service=notify,
            mail_service=mail,
            kindle_destination_email="kindle@example.com",
            data_dir=self.base,
        )
        worker.adapter = FakeAdapter()

        job = self.job_service.create_job("https://www.wattpad.com/story/12345", 1, 42)
        worker._process_job(job.id)

        updated = self.store.get_job(job.id)
        self.assertEqual(updated.status.value, "done")
        self.assertIsNotNone(updated.output_path)
        self.assertEqual(len(mail.sent), 1)
        self.assertEqual(mail.sent[0][0], "kindle@example.com")
        self.assertTrue(any(msg.startswith("done:") for _, msg in fake_client.messages))
        self.assertFalse(Path(updated.output_path).exists())


if __name__ == "__main__":
    unittest.main()
