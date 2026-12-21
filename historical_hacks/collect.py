"""Walk a cached source repository and parse every relevant Solidity file."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import HistoricalHack
from .parser import parse_foundry_file, parse_standalone_file
from .sources import SourceSpec

_SKIP_PARTS = {".git", "lib", "node_modules", "out", "cache", "artifacts", "interfaces", "libraries"}


@dataclass
class Collection:
    records: List[HistoricalHack] = field(default_factory=list)
    skipped: List[Dict[str, Any]] = field(default_factory=list)
    total_files: int = 0

    def add_skip(self, path: str, reason: str, detail: str = "") -> None:
        self.skipped.append({"path": path, "reason": reason, "detail": detail})

    def manifest_diagnostics(self, *, source: str, root: Path) -> Dict[str, Any]:
        reasons: Dict[str, int] = {}
        for item in self.skipped:
            reason = str(item.get("reason") or "unknown")
            reasons[reason] = reasons.get(reason, 0) + 1
        return {
            "source": source,
            "root": str(root),
            "total_files": self.total_files,
            "parsed": len(self.records),
            "skipped_count": len(self.skipped),
            "skipped_reasons": dict(sorted(reasons.items())),
            "skipped": self.skipped,
        }


def _solidity_files(root: Path, subdir: str) -> List[Path]:
    base = root / subdir if subdir else root
    if not base.is_dir():
        base = root
    return sorted(
        path
        for path in base.rglob("*.sol")
        if not any(part in _SKIP_PARTS for part in path.relative_to(root).parts)
    )


def collect_source(
    spec: SourceSpec,
    root: Path,
    *,
    source_name: Optional[str] = None,
    limit: Optional[int] = None,
) -> Collection:
    source = source_name or spec.name
    collection = Collection()
    files = _solidity_files(root, spec.subdir)
    if limit is not None and limit >= 0:
        files = files[:limit]
    collection.total_files = len(files)
    for path in files:
        relative = path.relative_to(root).as_posix()
        try:
            if spec.parser == "foundry":
                outcome = parse_foundry_file(
                    path, root=root, source=source, repo_url=spec.repo_url
                )
            else:
                outcome = parse_standalone_file(
                    path, root=root, source=source, repo_url=spec.repo_url
                )
        except Exception as exc:  # noqa: BLE001 - one corrupt file must not stop the batch
            collection.add_skip(relative, "parser_crash", f"{type(exc).__name__}: {exc}")
            continue
        if outcome.record is None:
            collection.add_skip(relative, outcome.skipped_reason or "unknown", outcome.detail)
        else:
            collection.records.append(outcome.record)
    return collection


__all__ = ["Collection", "collect_source"]
