"""Offline tests for the Markdown conversion and writer helpers."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from immunefi import docs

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

        client = _CountingClient()
        fetcher = docs.DocumentFetcher(client, allow_playwright=False)
        with mock.patch.object(docs, "pdf_to_markdown", return_value="# Audit\n"):
            document = fetcher.fetch(
                "https://github.com/demo/repo/blob/main/report.pdf", "Audit"
            )
        self.assertEqual(document.status, "ok")
        self.assertEqual(document.kind, "github_file")
        self.assertEqual(client.text_calls, 0)
        self.assertEqual(client.bytes_calls, 1)
        self.assertEqual(document.content, "# Audit\n")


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


if __name__ == "__main__":
    unittest.main()
