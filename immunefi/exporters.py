"""Disk exports (parquet/csv/json) and resumable checkpoints."""

from __future__ import annotations

import csv
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from . import config

logger = logging.getLogger(__name__)

# Column order for tabular exports; unknown fields are appended afterwards.
COLUMNS = [
    "project",
    "slug",
    "url",
    "status",
    "launch_date",
    "updated_date",
    "end_date",
    "paused_at",
    "max_bounty",
    "kyc_required",
    "kyc_level",
    "invite_only",
    "proof_of_concept_type",
    "primacy",
    "network_type",
    "immunefi_standard",
    "safe_harbor",
    "assets_count",
    "assets_by_type",
    "languages",
    "ecosystems",
    "product_types",
    "program_types",
    "project_types",
    "rewards_by_severity",
    "rewards",
    "impacts",
    "out_of_scope",
    "prohibited_activities",
    "feasibility_limitations",
    "known_issues",
    "audits",
    "codebases",
    "documentation",
    "links",
    "overview",
    "description",
    "performance_metrics",
    "docs",
    "scraped_at",
    "source_url",
]


def _flatten(value: Any) -> Any:
    if isinstance(value, (list, dict, tuple)):
        return json.dumps(value, ensure_ascii=False)
    return value


def to_table(records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Flatten nested values to JSON strings so every row shares one schema."""
    rows: list[dict[str, Any]] = []
    for record in records:
        rows.append({key: _flatten(value) for key, value in record.items() if key != "raw"})
    return rows


def _columns(rows: list[dict[str, Any]]) -> list[str]:
    present = {key for row in rows for key in row}
    ordered = [column for column in COLUMNS if column in present]
    return ordered + sorted(present - set(ordered))


def export_records(
    records: list[dict[str, Any]],
    destination: Path,
    export_format: str = "parquet",
) -> Path:
    """Write ``records`` to ``destination`` (a directory) and return the file path."""
    export_format = export_format.lower()
    if export_format not in config.EXPORT_FORMATS:
        raise ValueError(f"Unsupported export format {export_format!r}; use one of {config.EXPORT_FORMATS}")
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f"programs.{export_format}"

    if export_format == "json":
        _atomic_write_text(path, json.dumps(records, indent=2, ensure_ascii=False, default=str))
        return path

    rows = to_table(records)
    columns = _columns(rows)
    if export_format == "csv":
        tmp = path.with_suffix(".csv.tmp")
        with tmp.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp, path)
        return path

    try:
        import pandas as pd
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise RuntimeError("Parquet export needs pandas and pyarrow: pip install pandas pyarrow") from exc
    frame = pd.DataFrame(rows, columns=columns)
    tmp = path.with_suffix(".parquet.tmp")
    frame.to_parquet(tmp, index=False)
    os.replace(tmp, path)
    return path


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_manifest(destination: Path, payload: Mapping[str, Any]) -> Path:
    path = destination / "manifest.json"
    _atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False, default=str))
    return path


def is_complete_record(record: Mapping[str, Any] | None, max_age_seconds: float | None = None) -> bool:
    """Return whether a checkpoint row can safely stand in for a fresh scrape.

    Error rows, rows missing identity, and rows older than ``max_age_seconds``
    are rejected so an interrupted run can never turn a failed or stale program
    into a permanently "completed" one.
    """
    if not isinstance(record, Mapping):
        return False
    if record.get("schema_version") != config.SCHEMA_VERSION:
        return False
    if record.get("status") not in {"active", "paused"}:
        return False
    if record.get("error"):
        return False
    if not record.get("slug") or not record.get("project"):
        return False
    if max_age_seconds is not None:
        raw = record.get("scraped_at")
        if not isinstance(raw, str):
            return False
        try:
            scraped = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return False
        if scraped.tzinfo is None:
            scraped = scraped.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - scraped > timedelta(seconds=max_age_seconds):
            return False
    return True


class Checkpoint:
    """Append-only JSONL store of finished programs, used to resume scrapes."""

    def __init__(self, path: Path, *, max_age_seconds: float | None = None) -> None:
        self.path = path
        self.max_age_seconds = max_age_seconds
        self._records: dict[str, dict[str, Any]] = {}
        if path.exists():
            self._load()

    def _load(self) -> None:
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    logger.warning("Skipping corrupt checkpoint line in %s", self.path)
                    continue
                if not isinstance(record, dict):
                    logger.warning("Skipping non-object checkpoint line in %s", self.path)
                    continue
                slug = record.get("slug")
                if not slug:
                    continue
                if not is_complete_record(record, self.max_age_seconds):
                    logger.debug("Ignoring incomplete checkpoint row for %s", slug)
                    continue
                self._records[slug] = record

    @property
    def completed(self) -> set[str]:
        return set(self._records)

    def get(self, slug: str) -> dict[str, Any] | None:
        return self._records.get(slug)

    def add(self, record: Mapping[str, Any]) -> None:
        slug = record.get("slug")
        if not slug:
            return
        if not is_complete_record(record):
            logger.debug("Not checkpointing incomplete record for %s", slug)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self._records[slug] = dict(record)

    def records(self) -> list[dict[str, Any]]:
        return list(self._records.values())
