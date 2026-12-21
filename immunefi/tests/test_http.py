"""Offline tests for retries, Retry-After handling, and rate limiting."""

from __future__ import annotations

import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

from immunefi.http import HttpClient, RateLimiter, _retry_after_seconds


class _RetryHandler(BaseHTTPRequestHandler):
    calls = 0
    statuses: ClassVar[list[int]] = []

    def do_GET(self) -> None:
        status = type(self).statuses[min(type(self).calls, len(type(self).statuses) - 1)]
        type(self).calls += 1
        self.send_response(status)
        if status == 429:
            self.send_header("Retry-After", "0")
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"ok" if status == 200 else b"retry")

    def log_message(self, format: str, *args: object) -> None:
        pass


class RetryAfterTests(unittest.TestCase):
    def test_seconds_and_http_date(self):
        self.assertEqual(_retry_after_seconds("3"), 3.0)
        future = datetime.now(timezone.utc) + timedelta(seconds=5)
        parsed = _retry_after_seconds(format_datetime(future, usegmt=True))
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertGreater(parsed, 0)
        self.assertLessEqual(parsed, 5)

    def test_invalid_value_returns_none(self):
        self.assertIsNone(_retry_after_seconds("not-a-date"))

    def test_retry_delay_honours_retry_after_up_to_cap(self):
        with HttpClient(min_interval=0, retry_after_max=5) as client:
            self.assertEqual(client._retry_delay(0, "2"), 2.0)
            self.assertEqual(client._retry_delay(0, "120"), 5.0)


class RateLimiterTests(unittest.TestCase):
    def test_penalize_grows_and_relax_shrinks(self):
        limiter = RateLimiter(min_interval=0.1, max_interval=5.0)
        url = "https://example.test/page"
        self.assertEqual(limiter.interval(url), 0.1)
        limiter.penalize(url, "2")
        self.assertGreaterEqual(limiter.interval(url), 2.0)
        limiter.relax(url)
        self.assertLess(limiter.interval(url), 2.0)

    def test_penalize_is_capped(self):
        limiter = RateLimiter(min_interval=0.1, max_interval=1.0)
        url = "https://example.test/page"
        for _ in range(10):
            limiter.penalize(url)
        self.assertLessEqual(limiter.interval(url), 1.0)

    def test_wait_does_not_block_other_hosts_while_sleeping(self):
        limiter = RateLimiter(min_interval=0.3)
        slow = "https://slow.example.test/page"
        limiter.wait(slow)
        worker = threading.Thread(target=limiter.wait, args=(slow,), daemon=True)
        worker.start()
        time.sleep(0.02)
        started = time.monotonic()
        limiter.wait("https://fast.example.test/page")
        elapsed = time.monotonic() - started
        worker.join(timeout=2)
        self.assertLess(elapsed, 0.15)


class HttpClientRetryTests(unittest.TestCase):
    def setUp(self):
        _RetryHandler.calls = 0
        _RetryHandler.statuses = [429, 200]
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _RetryHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/page"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def test_429_is_retried_and_succeeds(self):
        with HttpClient(min_interval=0, max_retries=2, backoff_base=0.01) as client:
            self.assertEqual(client.get_text(self.url), "ok")
        self.assertEqual(_RetryHandler.calls, 2)

    def test_final_429_returns_none_and_warns(self):
        _RetryHandler.statuses = [429]
        _RetryHandler.calls = 0
        with (
            HttpClient(min_interval=0, max_retries=2, backoff_base=0.01) as client,
            self.assertLogs("immunefi.http", level="WARNING") as captured,
        ):
            self.assertIsNone(client.get_text(self.url))
        self.assertEqual(_RetryHandler.calls, 3)
        self.assertTrue(any("Giving up" in line for line in captured.output))


if __name__ == "__main__":
    unittest.main()
