"""Offline historical DeFi exploit corpus exporter.

The package clones a cached, shallow/blobless public repository, parses Foundry
PoCs or standalone Solidity packs, and emits deterministic bounty + manifest
JSON files.  It never executes the exploit code.
"""

from .chains import CHAIN_SLUGS, canonical_chain, chain_supported
from .collect import Collection, collect_source
from .export import (
    BOUNTIES_NAME,
    MANIFEST_NAME,
    bounty_record,
    build_bounties,
    build_manifest,
    sample_records,
    write_exports,
)
from .models import HistoricalHack, TargetAddress, TokenHint
from .parser import (
    ParseOutcome,
    parse_foundry_file,
    parse_foundry_source,
    parse_standalone_file,
    parse_standalone_source,
)
from .sources import SOURCES, SourceError, SourceSpec, clone_or_update, get_source

__all__ = [
    "BOUNTIES_NAME",
    "CHAIN_SLUGS",
    "MANIFEST_NAME",
    "SOURCES",
    "Collection",
    "HistoricalHack",
    "ParseOutcome",
    "SourceError",
    "SourceSpec",
    "TargetAddress",
    "TokenHint",
    "bounty_record",
    "build_bounties",
    "build_manifest",
    "canonical_chain",
    "chain_supported",
    "clone_or_update",
    "collect_source",
    "get_source",
    "parse_foundry_file",
    "parse_foundry_source",
    "parse_standalone_file",
    "parse_standalone_source",
    "sample_records",
    "write_exports",
]
