"""Normalisation helpers that turn raw Immunefi payloads into stable records.

The raw payloads are Contentful-backed blobs with mixed naming (``programImpacts``
vs ``impacts``, camelCase everywhere, ``None`` for "not set") and several fields
that are plain prose blobs. Everything here is pure functions so it can be unit
tested without network access.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse

from . import config

_URL_RE = re.compile(r"https?://[^\s)\]|<>\"'`,]+")
_REF_LIKE = re.compile(r"^\$[0-9a-zA-Z]+$")
_GITHUB_REPO_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?$"
)
_GITHUB_PATH_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)/"
    r"(?P<kind>blob|tree|raw)/(?P<ref>[^/]+)/(?P<path>.*)$"
)
# Any path that points inside a repository: a file (blob/tree/raw), a commit, a
# pull request, an issue, a release, ...  The repository is always the first two
# path segments, so a "fixed in this commit" link still names the repository the
# scope is about.  `classify_url` keeps using `_GITHUB_PATH_RE` (file-only) so a
# commit page is still fetched as a page, not a raw file.
_GITHUB_IN_REPO_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/"
    r"(?:blob|tree|raw|commit|commits|pull|pulls|issues|releases|actions|wiki|"
    r"compare|blame|discussions|security|network|graphs|pulse|projects|tags|"
    r"edit|find)(?:/.*)?$"
)
_RAW_GITHUB_RE = re.compile(
    r"^https?://raw\.githubusercontent\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:/.*)?$"
)

# Explorer hosts that identify a chain. The chain is not a separate field in
# the Immunefi payload; for address assets it is only encoded in the explorer URL.
_EXPLORER_CHAINS = {
    "etherscan.io": "Ethereum",
    "arbiscan.io": "Arbitrum",
    "polygonscan.com": "Polygon",
    "basescan.org": "Base",
    "snowtrace.io": "Avalanche",
    "bscscan.com": "BSC",
    "optimistic.etherscan.io": "Optimism",
    "gnosisscan.io": "Gnosis",
    "rootstock.blockscout.com": "Rootstock",
    "tronscan.org": "Tron",
    "scrollscan.com": "Scroll",
    "hyperevmscan.io": "HyperEVM",
    "sonicscan.org": "Sonic",
    "katanascan.com": "Katana",
    "celoscan.io": "Celo",
    "snowscan.xyz": "Avalanche",
    "moonscan.io": "Moonbeam",
    "uniscan.xyz": "Unichain",
    "ftmscan.com": "Fantom",
    "solscan.io": "Solana",
    "explorer.solana.com": "Solana",
    "explorer.mantle.xyz": "Mantle",
    "explore.tempo.xyz": "Tempo",
    "hecoinfo.com": "Heco",
    "explorer.intuition.systems": "Intuition",
    "berascan.com": "Berachain",
    "explorer.zksync.io": "zkSync",
    "worldscan.org": "World Chain",
    "plasmascan.to": "Plasma",
    "seitrace.com": "Sei",
    "seiscan.io": "Sei",
    "explorer.inkonchain.com": "Ink",
    "robinhoodchain.blockscout.com": "Robinhood Chain",
    "explorer.plume.org": "Plume",
    "lineascan.build": "Linea",
    "explorer.tac.build": "TAC",
    "fraxscan.com": "Fraxtal",
    "explorer.hemi.xyz": "Hemi",
    "explorer.gobob.xyz": "Bob",
    "explorer.immutable.com": "Immutable",
    "explorer.aptoslabs.com": "Aptos",
    "tonviewer.com": "TON",
    "tonscan.org": "TON",
    "explorer.morphl2.io": "Morph",
    "megaeth.blockscout.com": "MegaETH",
    "flarescan.com": "Flare",
    "flare-explorer.flare.network": "Flare",
    "monadscan.com": "Monad",
    "cornscan.io": "Corn",
    "mantlescan.xyz": "Mantle",
    "evm.confluxscan.net": "Conflux",
    "unichain.blockscout.com": "Unichain",
    "explorer.morph.network": "Morph",
    "stellar.expert": "Stellar",
    "explorer.iota.org": "IOTA",
    "zkevm.polygonscan.com": "Polygon zkEVM",
    "lora.algokit.io": "Algorand",
    "hashscan.io": "Hedera",
    "explorer.hiro.so": "Stacks",
    "aurorascan.dev": "Aurora",
    "blockexplorer.boba.network": "Boba",
    "explorer.zora.energy": "Zora",
    "explorer.mainnet.aurora.dev": "Aurora",
    "explore.mainnet.tempo.xyz": "Tempo",
    "explorer.optimism.io": "Optimism",
    "moonbeam.moonscan.io": "Moonbeam",
    "robin.etherscan.io": "Robinhood Chain",
    "explorer.zero.network": "Zero",
    "horizen-testnet.explorer.caldera.xyz": "Horizen",
    "beratrail.io": "Berachain",
    "stablescan.xyz": "Stable",
}
_ADDRESS_HOSTS = set(_EXPLORER_CHAINS) | {"www.oklink.com", "purrsec.com", "blockscout.com"}
_OKLINK_CHAINS = {
    "x-layer": "X Layer",
    "xlayer": "X Layer",
    "fantom": "Fantom",
    "ethereum": "Ethereum",
    "eth": "Ethereum",
    "bsc": "BSC",
    "arbitrum": "Arbitrum",
    "polygon": "Polygon",
    "optimism": "Optimism",
    "base": "Base",
    "avalanche": "Avalanche",
}
_OKLINK_LOCALES = {"en", "fr", "zh", "ko", "ja", "ru", "es", "pt", "de", "tr", "vi", "id"}
_ADDRESS_PATH_RE = re.compile(r"/(?:address|token|account|contract|object|application)/([^/?#]+)")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def clean_text(value: Any) -> str | None:
    """Trim a prose blob, mapping unresolved flight refs to ``None``."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or _REF_LIKE.match(text):
        return None
    return text


def all_urls(value: Any) -> list[str]:
    """Return every http(s) URL inside ``value``, in order, without duplicates."""
    if not isinstance(value, str):
        return []
    urls: list[str] = []
    for match in _URL_RE.finditer(value):
        url = match.group(0).rstrip(".,;")
        if url and url not in urls:
            urls.append(url)
    return urls


def first_url(value: Any) -> str | None:
    """Return the first http(s) URL inside ``value``.

    Several Immunefi documentation entries contain pasted Markdown links such as
    ``https://devs.spark.fi/](https://devs.spark.fi/``; the first match wins.
    Use :func:`all_urls` when every link matters.
    """
    urls = all_urls(value)
    return urls[0] if urls else None


def iso_date(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return text[:10] if len(text) >= 10 else text


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def dedupe(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _richness(value: Any) -> int:
    """How much useful content a field holds; used to merge two page payloads."""
    if value is None:
        return 0
    if isinstance(value, str):
        stripped = value.strip()
        return 0 if _REF_LIKE.match(stripped) else len(stripped)
    if isinstance(value, (list, tuple, dict)):
        return len(value)
    return 1


def merge_programs(*programs: Mapping[str, Any] | None) -> dict[str, Any]:
    """Merge several payloads of the same program, keeping the richest value."""
    merged: dict[str, Any] = {}
    for program in programs:
        if not program:
            continue
        for key, value in program.items():
            current = merged.get(key)
            if isinstance(current, dict) and isinstance(value, dict):
                merged[key] = {**current, **{k: v for k, v in value.items() if v is not None}}
            elif _richness(value) > _richness(current):
                merged[key] = value
    return merged


def classify_url(url: str) -> str:
    """Classify a link as ``repo``, ``github_file``, ``pdf``, ``page`` or ``other``."""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if host in {"github.com", "www.github.com"}:
        if _GITHUB_PATH_RE.match(url):
            return "github_file"
        if _GITHUB_REPO_RE.match(url):
            return "repo"
        return "page"
    if host.endswith("githubusercontent.com"):
        return "github_file"
    if parsed.path.lower().endswith(".pdf"):
        return "pdf"
    if parsed.scheme in {"http", "https"}:
        return "page"
    return "other"


def github_repo_from_url(url: str) -> tuple[str, str] | None:
    """Return ``(owner, repo)`` for any GitHub URL that points inside a repo."""
    for pattern in (_GITHUB_REPO_RE, _GITHUB_IN_REPO_RE, _RAW_GITHUB_RE):
        match = pattern.match(url)
        if match:
            owner, name = match.group("owner"), match.group("repo")
            # `github.com/orgs/<org>/projects` is an org tab, not a repository.
            if owner.lower() in {"orgs", "users"}:
                continue
            if name.endswith(".git"):
                name = name[:-4]
            return owner, name
    return None


def _iter_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_strings(item)


def collect_github_urls(payload: Mapping[str, Any]) -> list[str]:
    """Every GitHub URL anywhere in a program payload, deduplicated."""
    urls: list[str] = []
    seen: set[str] = set()
    for text in _iter_strings(payload):
        for url in all_urls(text):
            host = urlparse(url).netloc.lower()
            if (
                host in {"github.com", "www.github.com"}
                or host.endswith("githubusercontent.com")
            ) and url not in seen:
                seen.add(url)
                urls.append(url)
    return urls


def github_repo_urls(urls: Iterable[str]) -> list[str]:
    """Collapse GitHub file/commit/issue URLs to their repository roots."""
    repos: list[str] = []
    seen: set[str] = set()
    for url in urls:
        repo = github_repo_from_url(url)
        if not repo:
            continue
        owner, name = repo
        root = f"https://github.com/{owner}/{name}"
        if root not in seen:
            seen.add(root)
            repos.append(root)
    return repos


def _chain_from_url(url: str) -> str | None:
    host = urlparse(url).netloc.lower()
    if host == "www.oklink.com":
        segments = [part for part in urlparse(url).path.split("/") if part]
        for segment in segments:
            if segment.lower() in _OKLINK_LOCALES:
                continue
            chain = _OKLINK_CHAINS.get(segment.lower())
            if chain:
                return chain
        return None
    if host == "blockscout.com" and "/xdai/" in url:
        return "Gnosis"
    return _EXPLORER_CHAINS.get(host)


def _address_from_url(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.netloc.lower() not in _ADDRESS_HOSTS:
        return None
    match = _ADDRESS_PATH_RE.search(parsed.path) or _ADDRESS_PATH_RE.search(parsed.fragment)
    if match:
        return match.group(1)
    # TON explorers put the address directly in the path.
    if parsed.netloc.lower() in {"tonviewer.com", "tonscan.org"}:
        segments = [part for part in parsed.path.split("/") if part]
        if segments:
            return segments[-1]
    return None


def _coalesce(*values: Any) -> Any:
    """Return the first value that is not ``None``.

    ``dict.get(key, default)`` does not fall back when the key exists with a
    ``None`` value, which is exactly what Immunefi's payloads do for unset fields.
    """
    for value in values:
        if value is not None:
            return value
    return None


def _normalize_asset(asset: Mapping[str, Any]) -> dict[str, Any]:
    urls: list[str] = []
    for value in (asset.get("url"), asset.get("urls")):
        if isinstance(value, str):
            urls.extend(all_urls(value) or ([value] if value.startswith("http") else []))
        elif isinstance(value, (list, tuple)):
            for item in value:
                if isinstance(item, str) and item:
                    urls.extend(all_urls(item) or ([item] if item.startswith("http") else []))
    urls = dedupe(urls)
    url = urls[0] if urls else None
    # A scope may list a frontend first and the explorer second; derive the
    # chain/address from whichever URL actually carries them.
    address = next((found for found in map(_address_from_url, urls) if found), None)
    chain = next((found for found in map(_chain_from_url, urls) if found), None)
    return {
        "type": asset.get("type"),
        "url": url,
        "urls": urls,
        "address": address,
        "chain": chain,
        "description": clean_text(asset.get("description")),
        "added_at": iso_date(asset.get("addedAt")),
        "is_safe_harbor": bool(asset.get("isSafeHarbor")),
        "is_primacy_of_impact": bool(asset.get("isPrimacyOfImpact")),
        "info": clean_text(asset.get("info")),
        "fund": asset.get("fund"),
    }


def _normalize_reward(reward: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "severity": reward.get("severity"),
        "asset_type": reward.get("assetType"),
        "model": reward.get("rewardModel"),
        "min_reward": reward.get("minReward"),
        "max_reward": reward.get("maxReward"),
        "fixed_reward": reward.get("fixedReward"),
        "calculation_percentage": reward.get("rewardCalculationPercentage"),
        "primacy": reward.get("primacy"),
    }


def _normalize_impact(impact: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": impact.get("id"),
        "severity": impact.get("severity"),
        "asset_type": impact.get("assetType") or impact.get("type"),
        "description": clean_text(impact.get("description")) or clean_text(impact.get("title")),
        "predefined": impact.get("isPredefined"),
        "discretionary_reward": impact.get("discretionaryRewardAmount"),
    }


def _normalize_audit(audit: Mapping[str, Any]) -> dict[str, Any]:
    raw_url = audit.get("url")
    urls = all_urls(raw_url) or ([raw_url] if isinstance(raw_url, str) and raw_url else [])
    return {
        "auditor": audit.get("auditor"),
        "date": iso_date(audit.get("date")),
        "url": urls[0] if urls else None,
        "urls": urls,
    }


def _normalize_reference(entry: Mapping[str, Any]) -> dict[str, Any]:
    raw_url = entry.get("url")
    urls = all_urls(raw_url) or ([raw_url] if isinstance(raw_url, str) and raw_url else [])
    return {
        "title": clean_text(entry.get("title")),
        "url": urls[0] if urls else None,
        "urls": urls,
        "description": clean_text(entry.get("description")),
    }


def _dedupe_dicts(items: Iterable[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    seen: set[Any] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        marker = item.get(key)
        if not marker or marker in seen:
            continue
        seen.add(marker)
        result.append(item)
    return result


def _severity_summary(rewards: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    summary: dict[str, dict[str, Any]] = {}
    for reward in rewards:
        severity = reward.get("severity")
        if not severity:
            continue
        amount = reward.get("max_reward") or reward.get("fixed_reward")
        entry = summary.setdefault(severity, {"max_reward": 0, "asset_types": []})
        if isinstance(amount, (int, float)):
            entry["max_reward"] = max(entry["max_reward"], amount)
        if reward.get("asset_type") and reward["asset_type"] not in entry["asset_types"]:
            entry["asset_types"].append(reward["asset_type"])
    return summary


def collect_document_links(record: Mapping[str, Any]) -> list[dict[str, str]]:
    """Collect fetchable documentation links for one program, best first."""
    candidates: list[dict[str, str]] = []

    def add(url: Any, title: Any, category: str) -> None:
        values = url if isinstance(url, (list, tuple)) else [url]
        for value in values:
            resolved_urls = all_urls(value)
            if not resolved_urls and isinstance(value, str) and value.startswith("http"):
                resolved_urls = [value]
            for resolved in resolved_urls:
                candidates.append(
                    {
                        "url": resolved,
                        "title": clean_text(title) or resolved,
                        "category": category,
                    }
                )

    for entry in record.get("documentation") or []:
        add(entry.get("urls") or entry.get("url"), entry.get("title"), "documentation")
    for entry in record.get("codebases") or []:
        add(entry.get("urls") or entry.get("url"), entry.get("title"), "codebase")
    links = record.get("links") or {}
    add(links.get("website"), "Project website", "website")
    add(links.get("github"), "Project GitHub", "codebase")
    add(record.get("github_repos") or links.get("github_repos"), "Project GitHub repository", "codebase")
    add(links.get("findings"), "Published findings", "findings")
    for audit in record.get("audits") or []:
        add(audit.get("urls") or audit.get("url"), f"Audit by {audit.get('auditor') or 'unknown'}", "audit")
    for asset in record.get("assets") or []:
        if not isinstance(asset, Mapping):
            continue
        asset_urls = asset.get("urls")
        if isinstance(asset_urls, str):
            asset_urls = [asset_urls]
        for url in asset_urls or [asset.get("url") or ""]:
            if isinstance(url, str) and classify_url(url) in {"repo", "github_file"}:
                add(url, asset.get("description") or "Asset repository", "asset_repo")

    deduped: list[dict[str, str]] = []
    seen: set[str] = set()
    for candidate in candidates:
        if candidate["url"] in seen:
            continue
        seen.add(candidate["url"])
        deduped.append(candidate)
    return deduped


def normalize_program(
    payload: Mapping[str, Any],
    *,
    summary: Mapping[str, Any] | None = None,
    scraped_at: str | None = None,
    include_raw: bool = False,
) -> dict[str, Any]:
    """Build the public record for one bounty program."""
    summary = summary or {}
    slug = payload.get("slug") or summary.get("slug")
    tags = payload.get("tags") or summary.get("tags") or {}
    rewards = [_normalize_reward(item) for item in payload.get("rewards") or []]
    impacts_source = payload.get("programImpacts") or payload.get("impacts") or []
    impacts = [_normalize_impact(item) for item in impacts_source]
    assets = [_normalize_asset(item) for item in payload.get("assets") or []]
    assets_by_type: dict[str, int] = {}
    for asset in assets:
        key = asset.get("type") or "unknown"
        assets_by_type[key] = assets_by_type.get(key, 0) + 1

    github_urls = collect_github_urls(payload)
    github_repos = github_repo_urls(github_urls)

    ecosystems = [
        str(item) for item in as_list(tags.get("ecosystem")) if str(item).strip()
    ]
    chains = ecosystems or dedupe(asset.get("chain") or "" for asset in assets)

    documentation = _dedupe_dicts(
        [_normalize_reference(item) for item in payload.get("programDocumentations") or []], "url"
    )
    codebases = _dedupe_dicts(
        [_normalize_reference(item) for item in payload.get("programCodebases") or []], "url"
    )
    audits = _dedupe_dicts([_normalize_audit(item) for item in payload.get("audits") or []], "url")

    paused_at = _coalesce(payload.get("pausedAt"), summary.get("pausedAt"))
    paused_message = clean_text(_coalesce(payload.get("pausedMessage"), summary.get("pausedMessage")))
    is_pay_to_submit = _coalesce(payload.get("isPayToSubmit"), summary.get("isPayToSubmit"))
    free_submission = None if is_pay_to_submit is None else not bool(is_pay_to_submit)
    out_of_scope_parts = [
        clean_text(payload.get(key))
        for key in (
            "outOfScopeAndRules",
            "customOutOfScopeInformation",
            "defaultOutOfScopeGeneral",
            "defaultOutOfScopeSmartContract",
            "defaultOutOfScopeWebAndApplications",
            "defaultOutOfScopeBlockchain",
        )
    ]
    out_of_scope = [part for part in out_of_scope_parts if part]
    prohibited = dedupe(
        [
            clean_text(payload.get("defaultProhibitedActivities")) or "",
            clean_text(payload.get("prohibitedActivites")) or "",
            *[
                clean_text(item) or ""
                for item in as_list(payload.get("customProhibitedActivities"))
                if isinstance(item, str)
            ],
        ]
    )

    record: dict[str, Any] = {
        "schema_version": config.SCHEMA_VERSION,
        "project": _coalesce(payload.get("project"), summary.get("project")),
        "slug": slug,
        "url": f"https://immunefi.com/bug-bounty/{slug}/" if slug else None,
        "status": "paused" if paused_at else "active",
        "paused": bool(paused_at),
        "paused_at": iso_date(paused_at),
        "paused_message": paused_message,
        "launch_date": iso_date(_coalesce(payload.get("launchDate"), summary.get("launchDate"))),
        "updated_date": iso_date(_coalesce(payload.get("updatedDate"), summary.get("updatedDate"))),
        "end_date": iso_date(payload.get("endDate")),
        "max_bounty": _coalesce(payload.get("maxBounty"), summary.get("maxBounty")),
        "max_bounty_usd": _coalesce(payload.get("maxBounty"), summary.get("maxBounty")),
        "kyc_required": bool(_coalesce(payload.get("kyc"), summary.get("kyc"))),
        "kyc_level": _coalesce(payload.get("kycLevel"), summary.get("kycLevel")),
        "free_submission": free_submission,
        "pay_to_submit": None if is_pay_to_submit is None else bool(is_pay_to_submit),
        "pay_to_submit_fee_usdc": _coalesce(
            payload.get("payToSubmitFeeUsdc"), summary.get("payToSubmitFeeUsdc")
        ),
        "invite_only": bool(_coalesce(payload.get("inviteOnly"), summary.get("inviteOnly"))),
        "proof_of_concept_type": _coalesce(
            payload.get("proofOfConceptType"), summary.get("proofOfConceptType")
        ),
        "primacy": _coalesce(payload.get("primacy"), summary.get("primacy")),
        "network_type": _coalesce(payload.get("networkType"), summary.get("networkType")),
        "immunefi_standard": bool(
            _coalesce(payload.get("immunefiStandard"), summary.get("immunefiStandard"))
        ),
        "safe_harbor": bool(
            _coalesce(payload.get("isSafeHarborActive"), summary.get("isSafeHarborActive"))
        ),
        "premium_triaging": bool(
            _coalesce(payload.get("premiumTriaging"), summary.get("premiumTriaging"))
        ),
        "has_native_token": _coalesce(payload.get("hasNativeToken"), summary.get("hasNativeToken")),
        "rewards_token": clean_text(_coalesce(payload.get("rewardsToken"), summary.get("rewardsToken"))),
        "rewards_token_network": _coalesce(
            payload.get("rewardsTokenNetwork"), summary.get("rewardsTokenNetwork")
        ),
        "responsible_publication_category": _coalesce(
            payload.get("responsiblePublicationCategory"), summary.get("responsiblePublicationCategory")
        ),
        "tags": tags,
        "languages": tags.get("language", []),
        "ecosystems": ecosystems,
        "chains": chains,
        "chain": chains[0] if len(chains) == 1 else None,
        "product_types": tags.get("productType", []),
        "program_types": tags.get("programType", []),
        "project_types": tags.get("projectType", []),
        "features": payload.get("features") or summary.get("features") or [],
        "technologies": payload.get("technologies") or summary.get("technologies") or [],
        "description": clean_text(payload.get("description")),
        "overview": clean_text(payload.get("programOverview")),
        "prioritized_vulnerabilities": clean_text(payload.get("prioritizedVulnerabilities")),
        "rewards": rewards,
        "rewards_by_severity": _severity_summary(rewards),
        "legacy_rewards": payload.get("legacy"),
        "impacts": impacts,
        "impacts_intro": clean_text(payload.get("impactsBody")),
        "assets_count": len(assets) or payload.get("assetsCount") or summary.get("assetsCount") or 0,
        "assets_by_type": assets_by_type,
        "assets": assets,
        "out_of_scope": out_of_scope,
        "prohibited_activities": [item for item in prohibited if item],
        "feasibility_limitations": clean_text(payload.get("defaultFeasibilityLimitations")),
        "eligibility_criteria": payload.get("eligibilityCriteria") or [],
        "eligibility_criteria_notes": clean_text(
            payload.get("eligibilityCriteriaAdditionalInformation")
        ),
        "known_issues": payload.get("knownIssues") or [],
        "audits": audits,
        "codebases": codebases,
        "documentation": documentation,
        "github_urls": github_urls,
        "github_repos": github_repos,
        "links": {
            "website": first_url(payload.get("websiteUrl")),
            "github": first_url(payload.get("githubUrl")) or (github_repos[0] if github_repos else None),
            "github_urls": github_urls,
            "github_repos": github_repos,
            "findings": first_url(payload.get("findingsUrl")),
            "findings_urls": all_urls(payload.get("findingsUrl")),
            "documentation": dedupe(url for item in documentation for url in item["urls"]),
            "codebases": dedupe(url for item in codebases for url in item["urls"]),
            "audits": dedupe(url for item in audits for url in item["urls"]),
        },
        "performance_metrics": _coalesce(
            payload.get("performanceMetrics"), summary.get("performanceMetrics")
        )
        or {},
        "logo": _coalesce(payload.get("logo"), summary.get("logo")),
        "scraped_at": scraped_at or utc_now(),
        "source_url": f"https://immunefi.com/bug-bounty/{slug}/scope/" if slug else None,
    }
    if include_raw:
        record["raw"] = dict(payload)
    return record
