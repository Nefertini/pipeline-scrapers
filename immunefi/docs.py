"""Fetch linked documentation and store it as clean Markdown.

Handles four kinds of links found in Immunefi programs:

* GitHub repositories -> README (resolved through ``raw.githubusercontent.com``)
* GitHub blobs/trees   -> raw file contents
* PDFs (audit reports) -> text extracted with ``pypdf`` when available
* Everything else      -> HTML converted to Markdown

Pages that only render with JavaScript are retried once through the optional
Playwright fallback.
"""

from __future__ import annotations

import io
import json
import logging
import re
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator
from urllib.parse import unquote, urlparse

from . import config
from .http import HttpClient
from .parsers import classify_url, github_repo_from_url
from .playwright_fallback import PlaywrightUnavailable, is_available, render_html

logger = logging.getLogger(__name__)

_README_NAMES = ("README.md", "readme.md", "README.rst", "README.markdown", "README", "Readme.md")
_STRIP_TAGS = ("script", "style", "noscript", "svg", "iframe", "form", "nav", "header", "footer", "aside")
_MAIN_SELECTORS = ("main", "article", "[role=main]", ".markdown-body", ".theme-doc-markdown", "#content")
_MIN_USEFUL_CHARS = 200


@dataclass
class Document:
    url: str
    title: str
    category: str
    kind: str
    status: str = "pending"
    content: str | None = None
    error: str | None = None
    file: str | None = None
    bytes: int = 0
    fetched_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("content", None)
        return data


def slugify(value: str, *, max_length: int = 60) -> str:
    text = re.sub(r"[^\w]+", "-", unquote(value or "")).strip("-").lower()
    return text[:max_length].strip("-") or "document"


def _strip_html(html: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(_STRIP_TAGS):
        tag.decompose()
    for element in soup.find_all(class_=re.compile(r"cookie|banner|sidebar|breadcrumb", re.I)):
        element.decompose()
    node = None
    for selector in _MAIN_SELECTORS:
        node = soup.select_one(selector)
        if node:
            break
    return str(node or soup.body or soup)


def html_to_markdown(html: str, *, title: str | None = None) -> str:
    """Convert an HTML document to Markdown, dropping chrome and navigation."""
    import markdownify

    fragment = _strip_html(html)
    markdown = markdownify.markdownify(fragment, heading_style="ATX", strip=["img"])
    markdown = re.sub(r"\n{3,}", "\n\n", markdown).strip()
    if title and not markdown.lstrip().startswith("#"):
        markdown = f"# {title.strip()}\n\n{markdown}"
    return markdown


@contextmanager
def _quiet_pypdf() -> Iterator[None]:
    """pypdf logs font/offset warnings for many real-world audit PDFs."""
    pypdf_logger = logging.getLogger("pypdf")
    previous = pypdf_logger.level
    pypdf_logger.setLevel(logging.ERROR)
    try:
        yield
    finally:
        pypdf_logger.setLevel(previous)


def pdf_to_markdown(data: bytes, *, title: str | None = None) -> str:
    """Extract PDF text page by page. Requires the optional ``pypdf`` package."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return (
            f"# {title or 'PDF document'}\n\n"
            "> PDF text extraction requires `pypdf` (`pip install pypdf`). "
            "The file itself was not downloaded.\n"
        )
    with _quiet_pypdf():
        reader = PdfReader(io.BytesIO(data))
        pages = []
        for index, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"## Page {index}\n\n{text}")
    body = "\n\n".join(pages) or "_No extractable text (scanned document)._"
    heading = f"# {title}\n\n" if title else ""
    return heading + body


def _raw_github_url(url: str) -> str | None:
    match = re.match(
        r"^https?://(?:www\.)?github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)/"
        r"(?:blob|raw)/(?P<ref>[^/]+)/(?P<path>.*)$",
        url,
    )
    if not match:
        return None
    return (
        f"https://raw.githubusercontent.com/{match.group('owner')}/{match.group('repo')}/"
        f"{match.group('ref')}/{match.group('path')}"
    )


class DocumentFetcher:
    """Turns a URL into a :class:`Document` with Markdown content."""

    def __init__(
        self,
        client: HttpClient,
        *,
        max_bytes: int = config.DEFAULT_MAX_DOC_BYTES,
        allow_playwright: bool = True,
    ) -> None:
        self.client = client
        self.max_bytes = max_bytes
        self.allow_playwright = allow_playwright

    def fetch(self, url: str, title: str, category: str = "documentation") -> Document:
        kind = classify_url(url)
        document = Document(url=url, title=title or url, category=category, kind=kind)
        try:
            if kind == "repo":
                self._fetch_repo(document)
            elif kind == "github_file":
                self._fetch_github_file(document)
            elif kind == "pdf":
                self._fetch_pdf(document)
            else:
                self._fetch_page(document)
        except PlaywrightUnavailable as exc:
            document.status, document.error = "error", str(exc)
        except Exception as exc:
            logger.debug("Document fetch failed for %s", document.url, exc_info=True)
            document.status, document.error = "error", f"{type(exc).__name__}: {exc}"
        document.bytes = len(document.content.encode("utf-8")) if document.content else 0
        return document

    # -- individual source types ------------------------------------------------

    def _fetch_repo(self, document: Document) -> None:
        repo = github_repo_from_url(document.url)
        if not repo:
            self._fetch_page(document)
            return
        owner, name = repo
        for readme in _README_NAMES:
            raw_url = f"https://raw.githubusercontent.com/{owner}/{name}/HEAD/{readme}"
            text = self._get_text(raw_url)
            if text:
                document.kind = "readme"
                document.url = raw_url
                document.content = self._as_markdown(text, readme, document.title)
                document.status = "ok"
                return
        self._fetch_page(document)

    def _fetch_github_file(self, document: Document) -> None:
        raw_url = _raw_github_url(document.url)
        host = urlparse(document.url).netloc.lower()
        if raw_url is None and host not in {"raw.githubusercontent.com"}:
            # A ``/tree/`` URL has no raw counterpart: fetch the rendered page
            # instead of saving GitHub's HTML as if it were Markdown.
            self._fetch_page(document)
            return
        raw_url = raw_url or document.url
        if urlparse(raw_url).path.lower().endswith(".pdf"):
            data = self.client.get_bytes(raw_url, max_bytes=self.max_bytes)
            if data is None:
                document.status = "empty"
                document.error = "PDF download failed or exceeded size limit"
                return
            document.content = pdf_to_markdown(data, title=document.title)
        else:
            text = self._get_text(raw_url)
            if not text:
                document.status = "empty"
                document.error = "GitHub file not reachable or exceeded size limit"
                return
            document.content = self._as_markdown(text, raw_url, document.title)
        document.status = "ok"
        document.url = raw_url

    def _fetch_pdf(self, document: Document) -> None:
        data = self.client.get_bytes(document.url, max_bytes=self.max_bytes)
        if data is None:
            document.status = "empty"
            document.error = "PDF download failed or exceeded size limit"
            return
        document.content = pdf_to_markdown(data, title=document.title)
        document.status = "ok"

    def _get_text(self, url: str) -> str | None:
        """Fetch text and enforce ``max_bytes`` on the decoded body.

        ``get_bytes`` already caps PDFs and raw GitHub files; the text paths
        (READMEs, raw files, HTML pages) must apply the same limit so an
        oversized page is never converted and written.
        """
        text = self.client.get_text(url)
        if text is not None and len(text.encode("utf-8")) > self.max_bytes:
            logger.debug("Skipping %s: text exceeds %d bytes", url, self.max_bytes)
            return None
        return text

    def _fetch_page(self, document: Document) -> None:
        html = self._get_text(document.url)
        markdown = ""
        if html:
            markdown = html_to_markdown(html, title=document.title)
        if len(markdown) < _MIN_USEFUL_CHARS and self.allow_playwright and is_available():
            try:
                html = render_html(document.url)
                markdown = html_to_markdown(html, title=document.title)
            except PlaywrightUnavailable as exc:
                logger.debug("Playwright fallback failed for %s: %s", document.url, exc)
        if not markdown:
            document.status = "empty"
            document.error = "No readable content"
            return
        document.content = markdown
        document.status = "ok"

    @staticmethod
    def _as_markdown(text: str, url: str, title: str) -> str:
        if url.lower().endswith((".md", ".markdown", ".rst")):
            body = text.strip()
            if url.lower().endswith(".rst"):
                body = f"```rst\n{body}\n```"
            if title and not body.lstrip().startswith("#"):
                body = f"# {title}\n\n{body}"
            return body
        return text


def write_documents(documents: Iterable[Document], directory: Path) -> list[dict[str, Any]]:
    """Write documents as Markdown files plus an ``index.json`` manifest."""
    directory.mkdir(parents=True, exist_ok=True)
    index: list[dict[str, Any]] = []
    used_names: set[str] = set()
    for position, document in enumerate(documents, start=1):
        entry = document.as_dict()
        if document.status == "ok" and document.content:
            stem = f"{position:02d}-{slugify(document.title)}"
            name = f"{stem}.md"
            suffix = 2
            while name in used_names:
                name = f"{stem}-{suffix}.md"
                suffix += 1
            used_names.add(name)
            path = directory / name
            front_matter = (
                "---\n"
                f"title: {json.dumps(document.title, ensure_ascii=False)}\n"
                f"source: {document.url}\n"
                f"category: {document.category}\n"
                f"kind: {document.kind}\n"
                f"fetched_at: {document.fetched_at}\n"
                "---\n\n"
            )
            path.write_text(front_matter + document.content + "\n", encoding="utf-8")
            entry["file"] = name
            entry["bytes"] = path.stat().st_size
        index.append(entry)
    (directory / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    return index
