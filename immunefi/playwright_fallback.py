"""Optional headless-browser fallback for pages that need JavaScript.

Playwright is only imported when a page cannot be read with plain HTTP, so the
package works without it installed.
"""

from __future__ import annotations

import logging
from typing import Literal

logger = logging.getLogger(__name__)

_INSTALL_HINT = (
    "Playwright fallback is unavailable. Install it with:\n"
    "    pip install playwright && playwright install chromium"
)


class PlaywrightUnavailable(RuntimeError):
    """Raised when a JavaScript-rendered page is needed but Playwright is missing."""


def is_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return True


def render_html(
    url: str,
    *,
    timeout_ms: int = 45_000,
    wait_until: Literal["commit", "domcontentloaded", "load", "networkidle"] = "networkidle",
) -> str:
    """Render ``url`` in headless Chromium and return the resulting HTML."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - depends on optional install
        raise PlaywrightUnavailable(_INSTALL_HINT) from exc

    logger.debug("Rendering %s with Playwright", url)
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True)
        except Exception as exc:
            raise PlaywrightUnavailable(f"{_INSTALL_HINT}\n({exc})") from exc
        try:
            page = browser.new_page(
                user_agent=(
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
                )
            )
            page.goto(url, timeout=timeout_ms, wait_until=wait_until)
            return page.content()
        finally:
            browser.close()
