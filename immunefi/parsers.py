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

_URL_RE = re.compile(r"https?://[^\s)\]|<>\"'`,]+")
_REF_LIKE = re.compile(r"^\$[0-9a-zA-Z]+$")
_GITHUB_REPO_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?$"
)
_GITHUB_PATH_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)/"
    r"(?P<kind>blob|tree|raw)/(?P<ref>[^/]+)/(?P<path>.*)$"
)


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


def first_url(value: Any) -> str | None:
    """Return the first http(s) URL inside ``value``.

    Several Immunefi documentation entries contain pasted Markdown links such as
    ``https://devs.spark.fi/](https://devs.spark.fi/``; the first match wins.
    """
    if not isinstance(value, str):
        return None
    match = _URL_RE.search(value)
    return match.group(0).rstrip(".,;") if match else None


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
    for pattern in (_GITHUB_REPO_RE, _GITHUB_PATH_RE):
        match = pattern.match(url)
        if match:
            return match.group("owner"), match.group("repo")
    return None


def _normalize_asset(asset: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "type": asset.get("type"),
        "url": first_url(asset.get("url")) or asset.get("url"),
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
    return {
        "auditor": audit.get("auditor"),
        "date": iso_date(audit.get("date")),
        "url": first_url(audit.get("url")) or audit.get("url"),
    }


def _normalize_reference(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "title": clean_text(entry.get("title")),
        "url": first_url(entry.get("url")) or entry.get("url"),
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
        resolved = first_url(url)
        if not resolved:
            return
        candidates.append(
            {"url": resolved, "title": clean_text(title) or resolved, "category": category}
        )

    for entry in record.get("documentation") or []:
        add(entry.get("url"), entry.get("title"), "documentation")
    for entry in record.get("codebases") or []:
        add(entry.get("url"), entry.get("title"), "codebase")
    links = record.get("links") or {}
    add(links.get("website"), "Project website", "website")
    add(links.get("github"), "Project GitHub", "codebase")
    add(links.get("findings"), "Published findings", "findings")
    for audit in record.get("audits") or []:
        add(audit.get("url"), f"Audit by {audit.get('auditor') or 'unknown'}", "audit")
    for asset in record.get("assets") or []:
        url = asset.get("url") or ""
        if classify_url(url) in {"repo", "github_file"}:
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

    documentation = _dedupe_dicts(
        [_normalize_reference(item) for item in payload.get("programDocumentations") or []], "url"
    )
    codebases = _dedupe_dicts(
        [_normalize_reference(item) for item in payload.get("programCodebases") or []], "url"
    )
    audits = _dedupe_dicts([_normalize_audit(item) for item in payload.get("audits") or []], "url")

    paused_at = payload.get("pausedAt") or summary.get("pausedAt")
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
        "project": payload.get("project") or summary.get("project"),
        "slug": slug,
        "url": f"https://immunefi.com/bug-bounty/{slug}/" if slug else None,
        "status": "paused" if paused_at else "active",
        "paused_at": iso_date(paused_at),
        "launch_date": iso_date(payload.get("launchDate") or summary.get("launchDate")),
        "updated_date": iso_date(payload.get("updatedDate") or summary.get("updatedDate")),
        "end_date": iso_date(payload.get("endDate")),
        "max_bounty": payload.get("maxBounty") or summary.get("maxBounty"),
        "max_bounty_usd": payload.get("maxBounty") or summary.get("maxBounty"),
        "kyc_required": bool(payload.get("kyc", summary.get("kyc"))),
        "kyc_level": payload.get("kycLevel"),
        "invite_only": bool(payload.get("inviteOnly", summary.get("inviteOnly"))),
        "proof_of_concept_type": payload.get("proofOfConceptType"),
        "primacy": payload.get("primacy"),
        "network_type": payload.get("networkType"),
        "immunefi_standard": bool(payload.get("immunefiStandard", summary.get("immunefiStandard"))),
        "safe_harbor": bool(payload.get("isSafeHarborActive", summary.get("isSafeHarborActive"))),
        "premium_triaging": bool(payload.get("premiumTriaging", summary.get("premiumTriaging"))),
        "has_native_token": payload.get("hasNativeToken"),
        "rewards_token": clean_text(payload.get("rewardsToken")),
        "rewards_token_network": payload.get("rewardsTokenNetwork"),
        "responsible_publication_category": payload.get("responsiblePublicationCategory"),
        "tags": tags,
        "languages": tags.get("language", []),
        "ecosystems": tags.get("ecosystem", []),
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
        "links": {
            "website": first_url(payload.get("websiteUrl")),
            "github": first_url(payload.get("githubUrl")),
            "findings": first_url(payload.get("findingsUrl")),
            "documentation": [item["url"] for item in documentation],
            "codebases": [item["url"] for item in codebases],
            "audits": [item['url'] for item in audits],
        },
        "performance_metrics": payload.get("performanceMetrics")
        or summary.get("performanceMetrics")
        or {},
        "logo": payload.get("logo") or summary.get("logo"),
        "scraped_at": scraped_at or utc_now(),
        "source_url": f"https://immunefi.com/bug-bounty/{slug}/scope/" if slug else None,
    }
    if include_raw:
        record["raw"] = dict(payload)
    return record
