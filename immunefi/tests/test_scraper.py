"""End-to-end resume/checkpoint tests against a local HTTP server."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar, cast
from unittest import mock

from immunefi import config, docs
from immunefi import scraper as scraper_module
from immunefi.http import HttpClient
from immunefi.scraper import ImmunefiScraper

FIXTURES = Path(__file__).parent / "fixtures"


def make_html(payload: str) -> str:
    return (
        "<html><body><script>self.__next_f.push([1,"
        + json.dumps(payload)
        + "])</script></body></html>"
    )


SUMMARIES = [
    {
        "slug": "sei",
        "project": "Sei",
        "maxBounty": 500000,
        "kyc": True,
        "isPayToSubmit": False,
        "pausedAt": None,
        "tags": {"ecosystem": ["Sei"]},
        "assetsCount": 4,
    },
    {
        "slug": "ssvnetwork",
        "project": "SSV Network",
        "maxBounty": 250000,
        "kyc": True,
        "isPayToSubmit": True,
        "pausedAt": None,
        "tags": {"ecosystem": ["ETH"]},
        "assetsCount": 3,
    },
    {
        "slug": "bads",
        "project": "Broken Program",
        "maxBounty": 1,
        "kyc": False,
        "isPayToSubmit": True,
        "pausedAt": None,
        "tags": {},
        "assetsCount": 0,
    },
]


class _SiteHandler(BaseHTTPRequestHandler):
    counts: ClassVar[Counter[str]] = Counter()
    index_html = make_html(
        '1:["$","main",null,{"bounties":' + json.dumps(SUMMARIES) + "}]"
    )
    pages: ClassVar[dict[str, str]] = {
        "/bug-bounty/sei/scope/": make_html(
            (FIXTURES / "sei_scope_flight_snippet.txt").read_text()
        ),
        "/bug-bounty/ssvnetwork/scope/": make_html(
            (FIXTURES / "ssvnetwork_scope_flight_snippet.txt").read_text()
        ),
    }

    def do_GET(self) -> None:
        type(self).counts[self.path] += 1
        if self.path == "/index":
            body = type(self).index_html.encode()
        else:
            body = type(self).pages.get(self.path, "").encode()
        if not body:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


class DocumentLimitTests(unittest.TestCase):
    def test_zero_max_docs_downloads_nothing(self):
        calls = []

        class _FakeFetcher:
            def __init__(self, *args, **kwargs):
                pass

            def fetch(self, url, title, category="documentation"):
                calls.append(url)
                return docs.Document(
                    url=url,
                    title=title,
                    category=category,
                    kind="page",
                    status="ok",
                    content="# doc",
                )

        record = {
            "slug": "demo",
            "project": "Demo",
            "documentation": [
                {"title": "One", "url": "https://docs.demo.xyz/one"},
                {"title": "Two", "url": "https://docs.demo.xyz/two"},
            ],
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(scraper_module, "DocumentFetcher", _FakeFetcher),
            mock.patch.object(
                scraper_module.ImmunefiScraper, "list_bounties", return_value=[record]
            ),
            mock.patch.object(
                scraper_module.ImmunefiScraper,
                "get_program",
                return_value={"slug": "demo", "project": "Demo"},
            ),
            scraper_module.ImmunefiScraper(allow_playwright=False) as scraper,
        ):
            result = scraper.scrape(
                save_dir=tmp,
                export_format="json",
                fetch_docs=True,
                max_docs_per_program=0,
                progress=False,
            )
        self.assertEqual(calls, [])
        self.assertEqual(result[0]["docs"], [])


class ResumeTests(unittest.TestCase):
    def setUp(self):
        _SiteHandler.counts = Counter()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _SiteHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        base = f"http://127.0.0.1:{self.server.server_port}"
        self.old_urls = (
            config.BOUNTY_INDEX_URL,
            config.PROGRAM_URL,
            config.PROGRAM_INFORMATION_URL,
        )
        config.BOUNTY_INDEX_URL = f"{base}/index"
        config.PROGRAM_URL = base + "/bug-bounty/{slug}/scope/"
        config.PROGRAM_INFORMATION_URL = base + "/bug-bounty/{slug}/information/"
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)

    def tearDown(self):
        (
            config.BOUNTY_INDEX_URL,
            config.PROGRAM_URL,
            config.PROGRAM_INFORMATION_URL,
        ) = self.old_urls
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def _scrape(self, *, resume: bool = True):
        with ImmunefiScraper(
            client=HttpClient(min_interval=0, max_retries=0, timeout=5),
            allow_playwright=False,
        ) as scraper:
            return scraper.scrape(
                save_dir=self.directory,
                export_format="json",
                fetch_docs=False,
                resume=resume,
                progress=False,
            )

    def test_resume_skips_completed_and_retries_errors(self):
        first = self._scrape()
        self.assertEqual(len(first), 3)
        manifest = json.loads((self.directory / "manifest.json").read_text())
        self.assertEqual(manifest["programs_succeeded"], 2)
        self.assertEqual(manifest["programs_failed"], 1)
        self.assertEqual(manifest["failed_slugs"], ["bads"])

        checkpoint = self.directory / "checkpoint.jsonl"
        slugs = [json.loads(line)["slug"] for line in checkpoint.read_text().splitlines()]
        self.assertEqual(slugs, ["sei", "ssvnetwork"])

        before = Counter(_SiteHandler.counts)
        second = self._scrape()
        self.assertEqual(len(second), 3)
        self.assertEqual(_SiteHandler.counts["/bug-bounty/sei/scope/"], before["/bug-bounty/sei/scope/"])
        self.assertEqual(
            _SiteHandler.counts["/bug-bounty/ssvnetwork/scope/"],
            before["/bug-bounty/ssvnetwork/scope/"],
        )
        # The failed program is not checkpointed, so it is attempted again.
        self.assertEqual(
            _SiteHandler.counts["/bug-bounty/bads/scope/"],
            before["/bug-bounty/bads/scope/"] + 1,
        )

    def test_no_resume_refetches_everything(self):
        self._scrape()
        before = Counter(_SiteHandler.counts)
        self._scrape(resume=False)
        self.assertEqual(
            _SiteHandler.counts["/bug-bounty/sei/scope/"],
            before["/bug-bounty/sei/scope/"] + 1,
        )
        self.assertEqual(
            _SiteHandler.counts["/bug-bounty/ssvnetwork/scope/"],
            before["/bug-bounty/ssvnetwork/scope/"] + 1,
        )


class SlugPathSafetyTests(unittest.TestCase):
    def test_safe_path_component_neutralises_traversal(self):
        self.assertEqual(scraper_module._safe_path_component("good-slug"), "good-slug")
        for hostile in ("../escape", "/abs/path", "a/../../b", "..", ".", "C:\\x"):
            safe = scraper_module._safe_path_component(hostile)
            self.assertNotIn("/", safe)
            self.assertNotIn("\\", safe)
            self.assertNotIn(safe, {"", ".", ".."})

    def test_scrape_one_writes_docs_under_the_output_directory(self):
        class _Fetcher:
            def fetch(self, url, title, category="documentation"):
                return docs.Document(
                    url=url,
                    title=title,
                    category=category,
                    kind="page",
                    status="ok",
                    content="hello",
                )

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            escaped = Path(tmp) / "escaped" / "payload"
            scraper = ImmunefiScraper(allow_playwright=False)
            payload = {
                "slug": str(escaped),
                "project": "Project",
                "programDocumentations": [
                    {"url": "https://example.com/doc", "title": "Doc"}
                ],
            }
            scraper.get_program = lambda _slug: payload  # type: ignore[method-assign]
            record = scraper._scrape_one(
                {"slug": str(escaped), "project": "Project"},
                index=1,
                total=1,
                directory=out,
                fetcher=cast(Any, _Fetcher()),
                max_docs=1,
                progress=False,
            )
            self.assertEqual(record["docs"][0]["status"], "ok")
            self.assertFalse(escaped.exists())
            self.assertTrue(any(out.rglob("01-doc.md")))


if __name__ == "__main__":
    unittest.main()
