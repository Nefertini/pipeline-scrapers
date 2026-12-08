"""High level orchestration: list programs, scrape details, fetch docs, export."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Mapping

from . import config
from .docs import DocumentFetcher, write_documents
from .exporters import Checkpoint, export_records, write_manifest
from .http import HttpClient
from .parsers import (
    collect_document_links,
    merge_programs,
    normalize_program,
    utc_now,
)
from .playwright_fallback import is_available, render_html
from .rsc import extract_bounty_index, extract_program

logger = logging.getLogger(__name__)


class ImmunefiScraper:
    """Scrape live Immunefi bug bounty programs.

    Plain HTTP requests are used for everything; headless Chromium is only
    launched when a page yields no usable payload and Playwright is installed.
    """

    def __init__(
        self,
        *,
        min_interval: float = config.DEFAULT_MIN_INTERVAL,
        max_retries: int = config.DEFAULT_MAX_RETRIES,
        timeout: float = config.DEFAULT_TIMEOUT,
        fetch_information: bool = True,
        allow_playwright: bool = True,
        include_raw: bool = False,
        client: HttpClient | None = None,
    ) -> None:
        self.fetch_information = fetch_information
        self.allow_playwright = allow_playwright
        self.include_raw = include_raw
        self.client = client or HttpClient(
            timeout=timeout, max_retries=max_retries, min_interval=min_interval
        )
        self._owns_client = client is None

    def __enter__(self) -> "ImmunefiScraper":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    # -- discovery --------------------------------------------------------------

    def list_bounties(
        self, *, limit: int | None = None, include_paused: bool = False
    ) -> list[dict[str, Any]]:
        """Return the bounty summaries listed on the public bounty index."""
        html = self._fetch_html(config.BOUNTY_INDEX_URL)
        if html is None:
            raise RuntimeError("Could not download the Immunefi bounty index")
        summaries = extract_bounty_index(html)
        if not include_paused:
            summaries = [item for item in summaries if not item.get("pausedAt")]
        if limit is not None:
            summaries = summaries[: max(0, limit)]
        logger.info("Discovered %d bounty programs", len(summaries))
        return summaries

    def get_program(self, slug: str) -> dict[str, Any]:
        """Return the merged raw payload for one program."""
        payload = self._fetch_program_payload(config.PROGRAM_URL.format(slug=slug))
        if self.fetch_information:
            information = self._fetch_program_payload(
                config.PROGRAM_INFORMATION_URL.format(slug=slug)
            )
            payload = merge_programs(payload, information)
        if not payload:
            raise RuntimeError(f"No program payload found for slug {slug!r}")
        return payload

    # -- main entry point -------------------------------------------------------

    def scrape(
        self,
        *,
        limit: int | None = None,
        save_dir: str | Path | None = None,
        export_format: str = "parquet",
        include_paused: bool = False,
        resume: bool = True,
        fetch_docs: bool | None = None,
        max_docs_per_program: int | None = None,
        progress: bool = True,
    ) -> list[dict[str, Any]]:
        """Scrape programs and optionally persist records and documentation.

        ``fetch_docs=None`` fetches documentation only when ``save_dir`` is set,
        because downloaded Markdown is written next to the tabular export.
        """
        directory = Path(save_dir).expanduser() if save_dir else None
        if directory:
            directory.mkdir(parents=True, exist_ok=True)
        if export_format.lower() not in config.EXPORT_FORMATS:
            raise ValueError(
                f"export_format must be one of {config.EXPORT_FORMATS}, got {export_format!r}"
            )

        fetch_docs = bool(directory) if fetch_docs is None else fetch_docs
        max_docs = max_docs_per_program or config.DEFAULT_MAX_DOCS_PER_PROGRAM
        fetcher = DocumentFetcher(self.client, allow_playwright=self.allow_playwright) if fetch_docs else None

        checkpoint = None
        if directory:
            checkpoint_path = directory / "checkpoint.jsonl"
            if checkpoint_path.exists() and not resume:
                checkpoint_path.unlink()
            checkpoint = Checkpoint(checkpoint_path)

        summaries = self.list_bounties(limit=limit, include_paused=include_paused)
        total = len(summaries)
        records: list[dict[str, Any]] = []
        started = time.monotonic()

        for index, summary in enumerate(summaries, start=1):
            slug = summary.get("slug")
            if not slug:
                continue
            if checkpoint and resume and slug in checkpoint.completed:
                cached = checkpoint.get(slug) or {}
                records.append(cached)
                if progress:
                    logger.info("[%d/%d] %s — resumed from checkpoint", index, total, slug)
                continue

            record = self._scrape_one(
                summary,
                index=index,
                total=total,
                directory=directory,
                fetcher=fetcher,
                max_docs=max_docs,
                progress=progress,
            )
            records.append(record)
            if checkpoint:
                checkpoint.add(record)

        elapsed = time.monotonic() - started
        if directory:
            export_path = export_records(records, directory, export_format)
            manifest = {
                "scraped_at": utc_now(),
                "programs": len(records),
                "export_format": export_format,
                "export_file": export_path.name,
                "docs_dir": str(directory / "docs") if fetch_docs else None,
                "duration_seconds": round(elapsed, 2),
                "limit": limit,
                "include_paused": include_paused,
            }
            write_manifest(directory, manifest)
            logger.info("Saved %d programs to %s", len(records), export_path)
        if progress:
            logger.info("Finished %d programs in %.1fs", len(records), elapsed)
        return records

    # -- internals --------------------------------------------------------------

    def _scrape_one(
        self,
        summary: Mapping[str, Any],
        *,
        index: int,
        total: int,
        directory: Path | None,
        fetcher: DocumentFetcher | None,
        max_docs: int,
        progress: bool,
    ) -> dict[str, Any]:
        slug = summary["slug"]
        started = time.monotonic()
        try:
            payload = self.get_program(slug)
            record = normalize_program(
                payload,
                summary=summary,
                include_raw=self.include_raw,
            )
        except Exception as exc:
            logger.warning("[%d/%d] %s failed: %s", index, total, slug, exc)
            record = normalize_program({}, summary=summary)
            record["status"] = "error"
            record["error"] = f"{type(exc).__name__}: {exc}"
            return record

        if fetcher and directory:
            try:
                links = collect_document_links(record)[:max_docs]
                documents = [
                    fetcher.fetch(link["url"], link["title"], link["category"]) for link in links
                ]
                record["docs"] = write_documents(documents, directory / "docs" / slug)
            except Exception as exc:
                logger.warning("Documentation step failed for %s: %s", slug, exc)
                record["docs"] = []

        if progress:
            logger.info(
                "[%d/%d] %s — %s assets, %s impacts, %s docs in %.1fs",
                index,
                total,
                record.get("project") or slug,
                record.get("assets_count"),
                len(record.get("impacts") or []),
                len(record.get("docs") or []),
                time.monotonic() - started,
            )
        return record

    def _fetch_program_payload(self, url: str) -> dict[str, Any] | None:
        html = self._fetch_html(url)
        payload = extract_program(html) if html else None
        if payload is None and self.allow_playwright and is_available():
            try:
                rendered = render_html(url)
            except Exception as exc:
                logger.debug("Playwright could not render %s: %s", url, exc)
            else:
                payload = extract_program(rendered)
        return payload

    def _fetch_html(self, url: str) -> str | None:
        try:
            html = self.client.get_text(url)
        except Exception as exc:
            logger.debug("Request for %s failed: %s", url, exc)
            return None
        if not html:
            logger.debug("Empty response for %s", url)
        return html


def get_all_data(
    limit: int | None = None,
    save_dir: str | Path | None = None,
    export_format: str = "parquet",
    *,
    include_paused: bool = False,
    fetch_docs: bool | None = None,
    max_docs_per_program: int | None = None,
    min_interval: float = config.DEFAULT_MIN_INTERVAL,
    timeout: float = config.DEFAULT_TIMEOUT,
    max_retries: int = config.DEFAULT_MAX_RETRIES,
    resume: bool = True,
    progress: bool = True,
    include_raw: bool = False,
) -> list[dict[str, Any]]:
    """Return every active Immunefi bounty program as a list of dictionaries.

    Example
    -------
    >>> from immunefi import get_all_data
    >>> programs = get_all_data(limit=3)
    """
    with ImmunefiScraper(
        min_interval=min_interval,
        max_retries=max_retries,
        timeout=timeout,
        include_raw=include_raw,
    ) as scraper:
        return scraper.scrape(
            limit=limit,
            save_dir=save_dir,
            export_format=export_format,
            include_paused=include_paused,
            resume=resume,
            fetch_docs=fetch_docs,
            max_docs_per_program=max_docs_per_program,
            progress=progress,
        )
