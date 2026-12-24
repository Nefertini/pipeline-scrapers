"""Reader for Next.js App Router (React Server Components) flight payloads.

immunefi.com is a Next.js App Router site, so there is no ``_next/data/<buildId>``
JSON endpoint. The server embeds the props of every server component in the HTML
as a stream of ``self.__next_f.push([1, "<row>"])`` chunks. Each row is either a
JSON value, a module reference, or a length-prefixed text block, and rows may
reference each other with ``$<id>`` placeholders.

This module turns that stream back into plain Python objects.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Iterable

logger = logging.getLogger(__name__)

_DECODER = json.JSONDecoder()
_PUSH_CALL = "self.__next_f.push("

# Start of a flight row: ``<hex id>:`` optionally followed by a type tag.
# Uppercase tags are module/error rows (``3:I[...]``, ``4:E{...}``); without
# them a text row whose declared length overshoots cannot find its boundary and
# swallows the rows that follow.
_ROW_START = re.compile(r"\n?([0-9a-f]{1,4}):(T[0-9a-f]+,|[\[{\"0-9tfnA-Z-])")
_TEXT_HEADER = re.compile(r"T([0-9a-f]+),")
_REF = re.compile(r"^\$([0-9a-f]+)$")

# Longest possible row header: 4 hex id chars + ':' + 'T' + 4 hex length chars + ','.
_MAX_ROW_HEADER = 16


def collect_flight_payload(html: str) -> str:
    """Concatenate every flight chunk embedded in an HTML document."""
    chunks: list[str] = []
    pos = 0
    while True:
        idx = html.find(_PUSH_CALL, pos)
        if idx == -1:
            break
        start = idx + len(_PUSH_CALL)
        try:
            value, end = _DECODER.raw_decode(html, start)
        except ValueError:
            pos = start
            continue
        if isinstance(value, list) and len(value) > 1 and isinstance(value[1], str):
            chunks.append(value[1])
        pos = end
    return "".join(chunks)


def _valid_row(payload: str, pos: int, _depth: int = 0) -> bool:
    """Check that a plausible row header at ``pos`` really starts a row."""
    if pos < len(payload) and payload[pos] in "\r\n":
        pos += 1
    header = re.match(r"([0-9a-f]{1,4}):", payload[pos : pos + 6])
    if not header:
        return False
    pos += header.end()
    if pos >= len(payload):
        return False
    if payload[pos] == "T":
        text_header = _TEXT_HEADER.match(payload, pos)
        if not text_header:
            return False
        if _depth > 0:
            return True
        end = _text_row_end(payload, text_header.end(), int(text_header.group(1), 16), _depth + 1)
        return end >= len(payload) or _valid_row(payload, end, _depth + 1)
    tag = re.match(r"[A-Z]+", payload[pos:])
    if tag:
        pos += tag.end()
    try:
        _, end = _DECODER.raw_decode(payload, pos)
    except ValueError:
        return False
    # A real row is followed by a newline, the next row, or end of payload.
    return end >= len(payload) or payload[end] in "\r\n" or bool(_ROW_START.match(payload, end))


def _text_row_end(payload: str, start: int, length: int, _depth: int = 0) -> int:
    """Locate the end of a ``T<hex length>,`` text row.

    The declared length is a hint rather than a guarantee: React counts UTF-16
    code units and may split rows, so it can overshoot. The real boundary is the
    closest *valid* row header at or before the hinted position.
    """
    probe = start + length
    if probe >= len(payload):
        return len(payload)
    # A row header that begins at or just before ``probe`` may extend past it,
    # so the search window has to include the whole header. Searching only up
    # to ``probe`` silently misses headers whose declared text length overshoots
    # by a few characters, which then swallows the following rows.
    limit = min(len(payload), probe + _MAX_ROW_HEADER)
    candidates = [m.start() for m in _ROW_START.finditer(payload, start, limit) if m.start() <= probe]
    for candidate in reversed(candidates):
        if _valid_row(payload, candidate, _depth):
            return candidate
    # The declared length undershot: find the next row start that really parses.
    for match in _ROW_START.finditer(payload, probe):
        if _valid_row(payload, match.start(), _depth):
            return match.start()
    return probe


def parse_flight(payload: str) -> dict[str, Any]:
    """Parse a flight payload into ``{row_id: value}``."""
    rows: dict[str, Any] = {}
    pos, size = 0, len(payload)
    while pos < size:
        if payload[pos] in "\r\n":
            pos += 1
            continue
        header = re.match(r"([0-9a-f]{1,4}):", payload[pos : pos + 6])
        if not header:
            newline = payload.find("\n", pos)
            pos = newline + 1 if newline != -1 else size
            continue
        row_id = header.group(1)
        pos += header.end()
        if pos >= size:
            break

        if payload[pos] == "T":
            text_header = _TEXT_HEADER.match(payload, pos)
            if not text_header:
                newline = payload.find("\n", pos)
                pos = newline + 1 if newline != -1 else size
                continue
            text_start = text_header.end()
            text_end = _text_row_end(payload, text_start, int(text_header.group(1), 16))
            rows[row_id] = payload[text_start:text_end]
            pos = text_end
            continue

        tag = re.match(r"[A-Z]+", payload[pos:])
        if tag:
            pos += tag.end()
        try:
            value, end = _DECODER.raw_decode(payload, pos)
        except ValueError:
            newline = payload.find("\n", pos)
            pos = newline + 1 if newline != -1 else size
            continue
        rows[row_id] = value
        pos = end
    return rows


def resolve(
    value: Any,
    rows: dict[str, Any],
    _depth: int = 0,
    _resolved: dict[str, Any] | None = None,
) -> Any:
    """Replace ``$<id>`` placeholders with the rows they point at.

    Each referenced row is resolved **once per top-level call** and shared by
    every placeholder that names it (``_resolved``).  Re-resolving per
    placeholder made a page's cost quadratic in its reference count: 500
    ``"$1"`` entries against one 2 KB row allocated 500 copies of that row, so a
    35 KB hostile page -- or one poisoned cache entry -- could exhaust memory.
    """
    if _depth > 32:
        return value
    if isinstance(value, str):
        if value == "$undefined":
            return None
        ref = _REF.match(value)
        if ref and ref.group(1) in rows:
            row_id = ref.group(1)
            cache = _resolved if _resolved is not None else {}
            if row_id in cache:
                return cache[row_id]
            # Seed the cache before recursing so a self-referential row cannot
            # spin: ``$1`` inside row ``1`` resolves to None, not to itself.
            cache[row_id] = None
            cache[row_id] = resolve(rows[row_id], rows, _depth + 1, cache)
            return cache[row_id]
        return value
    if isinstance(value, dict):
        return {
            key: resolve(item, rows, _depth + 1, _resolved)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [resolve(item, rows, _depth + 1, _resolved) for item in value]
    return value


def resolve_many(values: Iterable[Any], rows: dict[str, Any]) -> list[Any]:
    """Resolve a list of values, sharing one row cache across all of them."""
    cache: dict[str, Any] = {}
    return [resolve(value, rows, _resolved=cache) for value in values]


def iter_objects(value: Any) -> Iterable[dict[str, Any]]:
    """Yield every dict nested inside ``value``."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from iter_objects(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_objects(item)


def find_object(value: Any, *required_keys: str) -> dict[str, Any] | None:
    """Return the first nested dict that contains all ``required_keys``."""
    for candidate in iter_objects(value):
        if all(key in candidate for key in required_keys):
            return candidate
    return None


def extract_rows(html: str) -> dict[str, Any]:
    """Return every parsed flight row of an HTML document."""
    return parse_flight(collect_flight_payload(html))


def extract_bounty_index(html: str) -> list[dict[str, Any]]:
    """Extract the bounty summary list from the ``/bug-bounty/`` page."""
    rows = extract_rows(html)
    best: list[dict[str, Any]] = []
    for row in rows.values():
        for candidate in iter_objects(row):
            bounties = candidate.get("bounties")
            if isinstance(bounties, list) and len(bounties) > len(best):
                best = resolve_many(bounties, rows)
    if best:
        return best
    raise ValueError("No bounty list found in page payload")


def _program_candidate_score(candidate: dict[str, Any]) -> tuple[int, ...]:
    return (
        len(candidate.get("assets") or []),
        len(candidate.get("rewards") or candidate.get("programRewards") or []),
        len(candidate.get("programImpacts") or candidate.get("impacts") or []),
        len(candidate.get("programCodebases") or []),
        len(candidate.get("programOverview") or ""),
        len(candidate.get("knownIssues") or ""),
        len(candidate.get("outOfScopeAndRules") or ""),
    )


def extract_program(html: str) -> dict[str, Any] | None:
    """Extract the full program object from a program detail page."""
    rows = extract_rows(html)
    best: dict[str, Any] | None = None
    best_score: tuple[int, ...] | None = None
    for row in rows.values():
        for candidate in iter_objects(row):
            if "contentfulId" not in candidate or "slug" not in candidate:
                continue
            if not any(
                key in candidate
                for key in (
                    "assets",
                    "programOverview",
                    "rewards",
                    "programRewards",
                    "programImpacts",
                    "impacts",
                )
            ):
                continue
            score = _program_candidate_score(candidate)
            if best_score is None or score > best_score:
                best, best_score = candidate, score
    return resolve(best, rows) if best is not None else None
