"""Typed records shared by the historical-hack parser and exporters."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class TargetAddress:
    address: str
    label: str = ""
    role: str = "target"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TokenHint:
    address: str
    label: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class HistoricalHack:
    source: str
    path: str
    project: str
    date: str
    chain: Optional[str]
    fork_block: Optional[int]
    hack_block: Optional[int]
    block_expression: str = ""
    block_inferred: bool = False
    #: How ``hack_block`` was obtained: ``fork_literal_minus_one`` (the PoC
    #: forks at ``ATTACK_BLOCK - 1``), ``attack_tx_convention`` (DeFiHackLabs
    #: forks one block before the transaction it names, so the exploit ran at
    #: ``fork_block + 1``), or ``fork_literal`` (only the fork block is known).
    hack_block_source: str = "fork_literal"
    #: Where ``fork_block`` came from: ``fork_call`` when a cheatcode in this
    #: PoC named it, ``none`` otherwise.  A block with no provenance must never
    #: be forked: it would silently audit a height the exploit never used.
    block_provenance: str = "none"
    tx_hash: str = ""
    targets: List[TargetAddress] = field(default_factory=list)
    token_hints: List[TokenHint] = field(default_factory=list)
    exploit_category: str = "unknown"
    exploit_categories: List[str] = field(default_factory=list)
    reference_poc_path: str = ""
    url: str = ""
    forkable: bool = True
    parse_diagnostics: Dict[str, Any] = field(default_factory=dict)

    @property
    def chain_id(self) -> Optional[int]:
        from .chains import chain_id_for

        return chain_id_for(self.chain)

    @property
    def chain_slug(self) -> Optional[str]:
        """Canonical lower-case chain key the consumer pipeline can resolve."""
        from .chains import canonical_chain

        return canonical_chain(self.chain)

    @property
    def chain_supported(self) -> bool:
        """Whether the consumer can place this record on a chain at all."""
        from .chains import chain_supported

        return chain_supported(self.chain)

    @property
    def slug(self) -> str:
        safe = "".join(ch if ch.isalnum() else "-" for ch in self.project.lower()).strip("-")
        return f"{safe or 'unknown'}-{self.date or 'undated'}-{_short_hash(self.path)}"

    def to_manifest(self) -> Dict[str, Any]:
        return {
            "id": f"{self.source}:{self.path}",
            "source": self.source,
            "path": self.path,
            "project": self.project,
            "slug": self.slug,
            "date": self.date,
            "chain": self.chain,
            "chain_id": self.chain_id,
            "chain_slug": self.chain_slug,
            "chain_supported": self.chain_supported,
            "fork_block": self.fork_block,
            "hack_block": self.hack_block,
            "block_expression": self.block_expression,
            "block_inferred": self.block_inferred,
            "hack_block_source": self.hack_block_source,
            "block_provenance": self.block_provenance,
            "tx_hash": self.tx_hash,
            "targets": [target.to_dict() for target in self.targets],
            "token_hints": [token.to_dict() for token in self.token_hints],
            "exploit_category": self.exploit_category,
            "exploit_categories": list(self.exploit_categories),
            "reference_poc_path": self.reference_poc_path,
            "url": self.url,
            "forkable": self.forkable,
            "parse_diagnostics": dict(self.parse_diagnostics),
        }


def _short_hash(value: str) -> str:
    import hashlib

    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:8]
