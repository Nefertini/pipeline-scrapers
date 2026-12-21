"""HTTP client with per-host rate limiting and exponential backoff retries."""

from __future__ import annotations

import logging
import random
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Mapping
from urllib.parse import urlparse

import httpx

from . import config

logger = logging.getLogger(__name__)


class RateLimiter:
    """Enforces a minimum interval between requests to the same host.

    The interval grows when a host rate-limits us (429/503) and decays after
    successful requests, so a long scrape backs off instead of repeatedly
    hammering a host that has already started returning 429.
    """

    def __init__(
        self,
        min_interval: float = config.DEFAULT_MIN_INTERVAL,
        max_interval: float = config.DEFAULT_MAX_INTERVAL,
    ) -> None:
        self.min_interval = max(0.0, min_interval)
        self.max_interval = max(self.min_interval, max_interval)
        self._last: dict[str, float] = {}
        self._intervals: dict[str, float] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _host(url: str) -> str:
        return urlparse(url).netloc or "default"

    def wait(self, url: str) -> None:
        if self.min_interval <= 0:
            return
        host = self._host(url)
        with self._lock:
            interval = self._intervals.get(host, self.min_interval)
            now = time.monotonic()
            last = self._last.get(host)
            # Reserve the next slot before sleeping so another thread targeting
            # the same host queues behind it instead of sleeping in parallel.
            start = now if last is None else max(now, last + interval)
            self._last[host] = start
        delay = start - now
        if delay > 0:
            time.sleep(delay)

    def interval(self, url: str) -> float:
        with self._lock:
            return self._intervals.get(self._host(url), self.min_interval)

    def penalize(self, url: str, retry_after: str | None = None) -> None:
        """Slow down a host after a 429/503 response."""
        host = self._host(url)
        with self._lock:
            current = self._intervals.get(host, self.min_interval)
            target = max(current * 2, self.min_interval)
            retry_delay = _retry_after_seconds(retry_after)
            if retry_delay is not None:
                target = max(target, retry_delay)
            self._intervals[host] = min(target, self.max_interval)

    def relax(self, url: str) -> None:
        """Gradually return a host to the configured minimum interval."""
        host = self._host(url)
        with self._lock:
            current = self._intervals.get(host)
            if current is None or current <= self.min_interval:
                return
            self._intervals[host] = max(self.min_interval, current * 0.9)


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return max(0.0, (parsed - datetime.now(timezone.utc)).total_seconds())


class HttpClient:
    """Small ``httpx`` wrapper that retries transient failures.

    Retries use exponential backoff with jitter and honour ``Retry-After``.
    Requests to the same host are throttled by :class:`RateLimiter`.
    """

    def __init__(
        self,
        *,
        timeout: float = config.DEFAULT_TIMEOUT,
        max_retries: int = config.DEFAULT_MAX_RETRIES,
        backoff_base: float = config.DEFAULT_BACKOFF_BASE,
        backoff_max: float = config.DEFAULT_BACKOFF_MAX,
        retry_after_max: float = config.DEFAULT_RETRY_AFTER_MAX,
        min_interval: float = config.DEFAULT_MIN_INTERVAL,
        max_interval: float = config.DEFAULT_MAX_INTERVAL,
        user_agent: str = config.USER_AGENT,
        client: httpx.Client | None = None,
    ) -> None:
        self.max_retries = max(0, max_retries)
        self.backoff_base = backoff_base
        self.backoff_max = backoff_max
        self.retry_after_max = max(0.0, retry_after_max)
        self.limiter = RateLimiter(min_interval, max_interval)
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )

    def __enter__(self) -> "HttpClient":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.limiter.wait(url)
            try:
                response = self._client.get(url, params=params, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt >= self.max_retries:
                    raise
                self._sleep(attempt, None, f"{type(exc).__name__}: {exc}", url)
                continue

            if response.status_code in config.RETRY_STATUS_CODES:
                if response.status_code in {429, 503}:
                    self.limiter.penalize(url, response.headers.get("Retry-After"))
                if attempt < self.max_retries:
                    self._sleep(
                        attempt,
                        response.headers.get("Retry-After"),
                        f"HTTP {response.status_code}",
                        url,
                    )
                    continue
                logger.warning(
                    "Giving up on %s after %d attempts: HTTP %s",
                    url,
                    self.max_retries + 1,
                    response.status_code,
                )
                return response
            self.limiter.relax(url)
            return response

        if last_exc is None:
            raise RuntimeError(f"GET {url} exhausted retries without a response")
        raise last_exc

    def get_text(self, url: str, **kwargs: Any) -> str | None:
        response = self.get(url, **kwargs)
        if response.status_code >= 400:
            if response.status_code in {429} or response.status_code >= 500:
                logger.warning("GET %s -> HTTP %s", url, response.status_code)
            else:
                logger.debug("GET %s -> HTTP %s", url, response.status_code)
            return None
        return response.text

    def get_bytes(
        self, url: str, *, max_bytes: int = config.DEFAULT_MAX_DOC_BYTES, **kwargs: Any
    ) -> bytes | None:
        response = self.get(url, **kwargs)
        if response.status_code >= 400:
            if response.status_code in {429} or response.status_code >= 500:
                logger.warning("GET %s -> HTTP %s", url, response.status_code)
            else:
                logger.debug("GET %s -> HTTP %s", url, response.status_code)
            return None
        if len(response.content) > max_bytes:
            logger.debug("Skipping %s: %d bytes exceeds limit", url, len(response.content))
            return None
        return response.content

    def _sleep(self, attempt: int, retry_after: str | None, reason: str, url: str) -> None:
        delay = self._retry_delay(attempt, retry_after)
        logger.debug(
            "Retry %d/%d for %s (%s) in %.1fs", attempt + 1, self.max_retries, url, reason, delay
        )
        time.sleep(delay)

    def _retry_delay(self, attempt: int, retry_after: str | None) -> float:
        parsed = _retry_after_seconds(retry_after)
        if parsed is not None:
            return min(parsed, self.retry_after_max)
        delay = min(self.backoff_base * (2**attempt), self.backoff_max)
        return delay * (0.5 + random.random() / 2)
