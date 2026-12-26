"""Deterministic bounty/manifest exporters for historical exploit records."""

from __future__ import annotations

import json
import os
import random
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .chains import explorer_for
from .models import HistoricalHack

BOUNTIES_NAME = "historical_bounties.json"
MANIFEST_NAME = "historical_manifest.json"
SCHEMA_VERSION = 1


def record_key(record: HistoricalHack) -> str:
    return f"{record.chain or 'unknown'}:{record.fork_block or 0:012d}:{record.path}"


def sample_records(
    records: Sequence[HistoricalHack],
    *,
    sample: Optional[int] = None,
    seed: int = 0,
) -> List[HistoricalHack]:
    ordered = sorted(records, key=record_key)
    if sample is None or sample < 0 or sample >= len(ordered):
        return ordered
    rng = random.Random(seed)
    chosen = rng.sample(ordered, sample)
    return sorted(chosen, key=record_key)


def _target_url(record: HistoricalHack, address: str) -> str:
    explorer = explorer_for(record.chain)
    if explorer and address:
        return f"{explorer}/address/{address}"
    return record.url


def bounty_record(record: HistoricalHack) -> Dict[str, Any]:
    chain_key = record.chain_slug or record.chain or ""
    assets = [
        {
            "type": "smart_contract",
            "url": _target_url(record, target.address),
            "address": target.address,
            "description": " ".join(
                item for item in (record.project, target.label, record.exploit_category) if item
            ),
            "chain": chain_key,
            "label": target.label,
        }
        for target in record.targets
        if target.address
    ]
    return {
        "project": record.project,
        "slug": record.slug,
        "url": record.url,
        "assets": assets,
        "github_repos": [
            f"https://github.com/{record.url.split('github.com/', 1)[1].split('/blob/', 1)[0]}"
        ]
        if "github.com/" in record.url
        else [],
        "max_bounty": 0,
        "kyc_required": False,
        "invite_only": False,
        "block_number": record.hack_block,
        "fork_block": record.fork_block,
        # The canonical key is what a consumer resolves; the display label is
        # kept alongside it so the membership is still readable.
        "chain": chain_key,
        "chain_label": record.chain,
        "chain_id": record.chain_id,
        "chain_supported": record.chain_supported,
        "historical": {
            "source": record.source,
            "reference_poc_path": record.reference_poc_path,
            "exploit_category": record.exploit_category,
            "tx_hash": record.tx_hash,
            "forkable": record.forkable,
        },
    }


def is_forkable(record: HistoricalHack) -> bool:
    """A record may only be forked when this PoC named the block itself.

    A block that came from anywhere else (a hand-edited manifest, a stale
    cache, a PoC that forks nothing) has no provenance, and forking it would
    quietly audit a height the exploit never ran at.  Such a record stays in
    the manifest so the skip is visible, but never becomes a bounty.
    """
    return (
        record.forkable
        and record.fork_block is not None
        and record.hack_block is not None
        and record.block_provenance == "fork_call"
    )


def build_bounties(
    records: Sequence[HistoricalHack],
    *,
    include_standalone: bool = False,
) -> List[Dict[str, Any]]:
    return [
        bounty_record(record)
        for record in records
        if is_forkable(record) or (include_standalone and not record.forkable)
    ]


def build_manifest(
    records: Sequence[HistoricalHack],
    diagnostics: Dict[str, Any],
    *,
    sample: Optional[int],
    seed: int,
) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "sample": sample,
        "seed": seed,
        "count": len(records),
        "records": [record.to_manifest() for record in records],
        "diagnostics": diagnostics,
    }


def _atomic_write(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def write_exports(
    records: Sequence[HistoricalHack],
    diagnostics: Dict[str, Any],
    out_dir: Path,
    *,
    sample: Optional[int],
    seed: int,
    include_standalone: bool = False,
) -> Dict[str, Path]:
    out_dir = out_dir.expanduser().resolve()
    bounties = build_bounties(records, include_standalone=include_standalone)
    bounty_payload = {
        "schema_version": SCHEMA_VERSION,
        "sample": sample,
        "seed": seed,
        "count": len(bounties),
        "programs": bounties,
    }
    manifest_payload = build_manifest(records, diagnostics, sample=sample, seed=seed)
    bounties_path = out_dir / BOUNTIES_NAME
    manifest_path = out_dir / MANIFEST_NAME
    _atomic_write(bounties_path, bounty_payload)
    _atomic_write(manifest_path, manifest_payload)
    return {"bounties": bounties_path, "manifest": manifest_path}


__all__ = [
    "BOUNTIES_NAME",
    "MANIFEST_NAME",
    "SCHEMA_VERSION",
    "bounty_record",
    "build_bounties",
    "build_manifest",
    "record_key",
    "sample_records",
    "write_exports",
]
