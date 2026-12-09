"""HTTP client with per-host rate limiting and exponential backoff retries."""

from __future__ import annotations

import logging
import random
import threading
import time
from typing import Any, Mapping
from urllib.parse import urlparse

import httpx

from . import config

logger = logging.getLogger(__name__)


class RateLimiter:
    """Enforces a minimum interval between requests to the same host."""

    def __init__(self, min_interval: float = config.DEFAULT_MIN_INTERVAL) -> None:
        self.min_interval = max(0.0, min_interval)
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, url: str) -> None:
        if self.min_interval <= 0:
            return
        host = urlparse(url).netloc or "default"
        with self._lock:
            now = time.monotonic()
            last = self._last.get(host)
            delay = 0.0 if last is None else self.min_interval - (now - last)
            if delay > 0:
                time.sleep(delay)
                now = time.monotonic()
            self._last[host] = now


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
        min_interval: float = config.DEFAULT_MIN_INTERVAL,
        user_agent: str = config.USER_AGENT,
        client: httpx.Client | None = None,
    ) -> None:
        self.max_retries = max(0, max_retries)
        self.backoff_base = backoff_base
        self.backoff_max = backoff_max
        self.limiter = RateLimiter(min_interval)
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

            if response.status_code in config.RETRY_STATUS_CODES and attempt < self.max_retries:
                self._sleep(attempt, response.headers.get("Retry-After"), f"HTTP {response.status_code}", url)
                continue
            return response

        assert last_exc is not None
        raise last_exc

    def get_text(self, url: str, **kwargs: Any) -> str | None:
        response = self.get(url, **kwargs)
        if response.status_code >= 400:
            logger.debug("GET %s -> HTTP %s", url, response.status_code)
            return None
        return response.text

    def get_bytes(
        self, url: str, *, max_bytes: int = config.DEFAULT_MAX_DOC_BYTES, **kwargs: Any
    ) -> bytes | None:
        response = self.get(url, **kwargs)
        if response.status_code >= 400:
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
        if retry_after:
            try:
                return min(float(retry_after), self.backoff_max)
            except ValueError:
                pass
        delay = min(self.backoff_base * (2**attempt), self.backoff_max)
        return delay * (0.5 + random.random() / 2)
