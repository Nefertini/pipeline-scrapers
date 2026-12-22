"""Offline tests for the Markdown conversion and writer helpers."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast
from unittest import mock

from immunefi import docs
from immunefi.http import HttpClient

HTML = """
<html><head><title>Demo</title><style>.x{}</style></head>
<body>
  <nav><a href="/">Home</a></nav>
  <main>
    <h1>Protocol docs</h1>
    <p>First paragraph with <code>code</code>.</p>
    <script>alert(1)</script>
  </main>
  <footer>Footer text</footer>
</body></html>
"""


class HtmlConversionTests(unittest.TestCase):
    def test_strips_chrome_and_keeps_main_content(self):
        markdown = docs.html_to_markdown(HTML)
        self.assertIn("Protocol docs", markdown)
        self.assertIn("First paragraph", markdown)
        self.assertNotIn("Home", markdown)
        self.assertNotIn("Footer text", markdown)
        self.assertNotIn("alert(1)", markdown)
        self.assertNotIn(".x{}", markdown)

    def test_title_is_added_when_missing(self):
        markdown = docs.html_to_markdown("<main><p>Body</p></main>", title="My title")
        self.assertTrue(markdown.startswith("# My title"))

    def test_pdf_text_extraction(self):
        try:
            from pypdf import PdfWriter
        except ImportError:
            self.skipTest("pypdf not installed")
        import io

        buffer = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.write(buffer)
        text = docs.pdf_to_markdown(buffer.getvalue(), title="Audit")
        self.assertIn("# Audit", text)
        self.assertIn("No extractable text", text)


class SlugTests(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(docs.slugify("Audit by Trail of Bits"), "audit-by-trail-of-bits")
        self.assertEqual(docs.slugify("https://x.test/a b/c?d=1"), "https-x-test-a-b-c-d-1")
        self.assertEqual(docs.slugify(""), "document")
        self.assertLessEqual(len(docs.slugify("x" * 200)), 60)


class GitHubPdfTests(unittest.TestCase):
    def test_pdf_github_file_is_downloaded_once(self):
        class _CountingClient:
            def __init__(self):
                self.text_calls = 0
                self.bytes_calls = 0

            def get_text(self, url, **kwargs):
                self.text_calls += 1
                return "%PDF-1.4 binary"

            def get_bytes(self, url, **kwargs):
                self.bytes_calls += 1
                return b"%PDF-1.4 binary"

        counter = _CountingClient()
        fetcher = docs.DocumentFetcher(cast(HttpClient, counter), allow_playwright=False)
        with mock.patch.object(docs, "pdf_to_markdown", return_value="# Audit\n"):
            document = fetcher.fetch(
                "https://github.com/demo/repo/blob/main/report.pdf", "Audit"
            )
        self.assertEqual(document.status, "ok")
        self.assertEqual(document.kind, "github_file")
        self.assertEqual(counter.text_calls, 0)
        self.assertEqual(counter.bytes_calls, 1)
        self.assertEqual(document.content, "# Audit\n")

    def test_tree_url_is_rendered_as_markdown_not_raw_html(self):
        class _TreeClient:
            def __init__(self) -> None:
                self.text_calls: list[str] = []

            def get_text(self, url: str, **kwargs: object) -> str:
                self.text_calls.append(url)
                return HTML

            def get_bytes(self, url: str, **kwargs: object) -> bytes:
                raise AssertionError("tree pages must not be downloaded as bytes")

        client = _TreeClient()
        fetcher = docs.DocumentFetcher(cast(HttpClient, client), allow_playwright=False)
        document = fetcher.fetch("https://github.com/demo/repo/tree/main/src", "Tree")
        self.assertEqual(document.status, "ok")
        self.assertEqual(client.text_calls, ["https://github.com/demo/repo/tree/main/src"])
        self.assertNotIn("<html>", document.content or "")
        self.assertIn("Protocol docs", document.content or "")


class WriteDocumentsTests(unittest.TestCase):
    def test_writes_markdown_and_index(self):
        documents = [
            docs.Document(
                url="https://example.test/a",
                title="First doc",
                category="documentation",
                kind="page",
                status="ok",
                content="# First\n\nBody.",
            ),
            docs.Document(
                url="https://example.test/b",
                title="Broken",
                category="audit",
                kind="pdf",
                status="empty",
                error="download failed",
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            index = docs.write_documents(documents, Path(tmp))
            self.assertEqual(len(index), 2)
            self.assertEqual(index[0]["file"], "01-first-doc.md")
            self.assertIsNone(index[1]["file"])
            written = (Path(tmp) / "01-first-doc.md").read_text(encoding="utf-8")
            self.assertIn('title: "First doc"', written)
            self.assertIn("source: https://example.test/a", written)
            self.assertIn("Body.", written)
            manifest = json.loads((Path(tmp) / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest[1]["status"], "empty")


class TextByteLimitTests(unittest.TestCase):
    class _Client:
        def __init__(self, body: str) -> None:
            self.body = body

        def get_text(self, url: str, **kwargs: object) -> str:
            return f"<html><body>{self.body}</body></html>"

    def test_html_page_over_the_limit_is_rejected(self):
        fetcher = docs.DocumentFetcher(
            cast(Any, self._Client("x" * 5000)), max_bytes=100, allow_playwright=False
        )

        document = fetcher.fetch("https://example.com/large", "Large")

        self.assertNotEqual(document.status, "ok")
        self.assertLessEqual(document.bytes, 100)

    def test_html_page_under_the_limit_is_accepted(self):
        fetcher = docs.DocumentFetcher(
            cast(Any, self._Client("x" * 50)), max_bytes=100, allow_playwright=False
        )

        document = fetcher.fetch("https://example.com/small", "Small")

        self.assertEqual(document.status, "ok")
        self.assertLessEqual(document.bytes, 100)


if __name__ == "__main__":
    unittest.main()
