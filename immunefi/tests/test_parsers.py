"""Offline tests for record normalisation."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from immunefi import parsers

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str):
    return json.loads((FIXTURES / name).read_text())


class UrlHelperTests(unittest.TestCase):
    def test_first_url_handles_pasted_markdown_links(self):
        raw = "https://devs.spark.fi/](https://devs.spark.fi/"
        self.assertEqual(parsers.first_url(raw), "https://devs.spark.fi/")

    def test_first_url_returns_none_for_plain_text(self):
        self.assertIsNone(parsers.first_url("no link here"))

    def test_all_urls_returns_every_link(self):
        raw = "See https://a.test/x and https://b.test/y, then https://a.test/x."
        self.assertEqual(
            parsers.all_urls(raw),
            ["https://a.test/x", "https://b.test/y"],
        )

    def test_github_repo_from_raw_url(self):
        self.assertEqual(
            parsers.github_repo_from_url(
                "https://raw.githubusercontent.com/sky-ecosystem/sky/main/README.md"
            ),
            ("sky-ecosystem", "sky"),
        )

    def test_classify_url(self):
        cases = {
            "https://github.com/owner/repo": "repo",
            "https://github.com/owner/repo/tree/main/src": "github_file",
            "https://raw.githubusercontent.com/o/r/main/README.md": "github_file",
            "https://example.com/report.pdf": "pdf",
            "https://docs.example.com/guide": "page",
            "mailto:security@example.com": "other",
        }
        for url, expected in cases.items():
            self.assertEqual(parsers.classify_url(url), expected, url)

    def test_github_repo_from_url(self):
        self.assertEqual(
            parsers.github_repo_from_url("https://github.com/gmx-io/gmx-contracts"),
            ("gmx-io", "gmx-contracts"),
        )
        self.assertEqual(
            parsers.github_repo_from_url("https://github.com/o/r/blob/main/a.sol"), ("o", "r")
        )
        self.assertIsNone(parsers.github_repo_from_url("https://example.com/repo"))
        # An org tab that looks like an in-repo path must not become a repo.
        self.assertIsNone(
            parsers.github_repo_from_url("https://github.com/orgs/acme/projects")
        )

    def test_github_repo_from_in_repo_links(self):
        # A commit/pull/issue/release link still names its repository; the old
        # blob|tree|raw-only matcher dropped these and lost the target.
        for url in (
            "https://github.com/acme/protocol/commit/deadbeef",
            "https://github.com/acme/protocol/pull/7",
            "https://github.com/acme/protocol/issues/3",
            "https://github.com/acme/protocol/releases/tag/v1.0.0",
        ):
            self.assertEqual(
                parsers.github_repo_from_url(url), ("acme", "protocol"), url
            )

    def test_github_repo_urls_collapses_commit_links(self):
        self.assertEqual(
            parsers.github_repo_urls(
                [
                    "https://github.com/acme/protocol/commit/deadbeef",
                    "https://github.com/acme/protocol/issues/3",
                ]
            ),
            ["https://github.com/acme/protocol"],
        )


class MergeTests(unittest.TestCase):
    def test_richer_value_wins_and_empty_values_do_not_override(self):
        scope = {"programOverview": "$65", "assets": [{"id": "1"}], "kyc": True}
        information = {"programOverview": "Long overview text", "assets": [], "kyc": False}
        merged = parsers.merge_programs(scope, information)
        self.assertEqual(merged["programOverview"], "Long overview text")
        self.assertEqual(merged["assets"], [{"id": "1"}])
        self.assertTrue(merged["kyc"])


class NormalizeTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "slug": "demo",
            "project": "Demo",
            "maxBounty": 500000,
            "kyc": True,
            "launchDate": "2024-01-02T10:00:00.000Z",
            "pausedAt": None,
            "tags": {"language": ["Solidity"], "ecosystem": ["ETH"]},
            "rewards": [
                {"severity": "critical", "assetType": "smart_contract", "maxReward": 500000},
                {"severity": "critical", "assetType": "websites_and_applications", "fixedReward": 1000},
            ],
            "programImpacts": [
                {"severity": "critical", "assetType": "smart_contract", "description": "Direct theft"}
            ],
            "assets": [
                {"url": "https://github.com/demo/repo/blob/main/a.sol", "type": "smart_contract"},
                {"url": "https://app.demo.xyz", "type": "websites_and_applications"},
            ],
            "audits": [
                {"auditor": "Trail of Bits", "date": "2023-05-01", "url": "https://x.test/a.pdf"},
                {"auditor": "Trail of Bits", "date": "2023-05-01", "url": "https://x.test/a.pdf"},
            ],
            "programDocumentations": [
                {"title": "Docs", "url": "https://docs.demo.xyz/](https://docs.demo.xyz/"}
            ],
            "programCodebases": [{"title": "Code", "url": "https://github.com/demo/repo"}],
            "outOfScopeAndRules": "Do not test mainnet.",
            "defaultFeasibilityLimitations": "Requires 51% of stake.",
            "rewardsToken": "",
        }

    def test_core_fields(self):
        record = parsers.normalize_program(self.payload)
        self.assertEqual(record["project"], "Demo")
        self.assertEqual(record["status"], "active")
        self.assertEqual(record["launch_date"], "2024-01-02")
        self.assertTrue(record["kyc_required"])
        self.assertEqual(record["assets_count"], 2)
        self.assertEqual(record["assets_by_type"], {"smart_contract": 1, "websites_and_applications": 1})
        self.assertEqual(record["languages"], ["Solidity"])
        self.assertEqual(record["out_of_scope"], ["Do not test mainnet."])
        self.assertIsNone(record["rewards_token"])

    def test_rewards_and_impacts(self):
        record = parsers.normalize_program(self.payload)
        self.assertEqual(len(record["rewards"]), 2)
        self.assertEqual(record["rewards_by_severity"]["critical"]["max_reward"], 500000)
        self.assertEqual(len(record["impacts"]), 1)
        self.assertEqual(record["impacts"][0]["description"], "Direct theft")

    def test_links_and_dedupe(self):
        record = parsers.normalize_program(self.payload)
        self.assertEqual(len(record["audits"]), 1)
        self.assertEqual(record["documentation"][0]["url"], "https://docs.demo.xyz/")
        self.assertEqual(record["links"]["codebases"], ["https://github.com/demo/repo"])

    def test_paused_status(self):
        payload = dict(self.payload, pausedAt="2025-02-03T00:00:00.000Z")
        record = parsers.normalize_program(payload)
        self.assertEqual(record["status"], "paused")
        self.assertEqual(record["paused_at"], "2025-02-03")

    def test_include_raw(self):
        record = parsers.normalize_program(self.payload, include_raw=True)
        self.assertIn("raw", record)
        self.assertNotIn("raw", parsers.normalize_program(self.payload))


class RealPayloadFieldTests(unittest.TestCase):
    def test_all_github_urls_and_repos_are_captured(self):
        payload = fixture("gmx_program_snippet.json")
        record = parsers.normalize_program(payload)
        self.assertGreaterEqual(len(record["github_urls"]), 10)
        self.assertIn("https://github.com/gmx-io/gmx-contracts", record["github_repos"])
        self.assertIn("https://github.com/gmx-io/gmx-synthetics", record["github_repos"])
        self.assertIn("https://github.com/GuardianAudits/Audits", record["github_repos"])
        # The four codebase links live only in the prose field on the live page.
        prose_urls = {
            "https://github.com/gmx-io/gmx-contracts",
            "http://github.com/gmx-io/gmx-synthetics",
            "https://github.com/gmx-io/gmx-synthetics/tree/updates/deployments/arbitrum",
            "https://github.com/gmx-io/gmx-synthetics/tree/updates/deployments/avalanche",
        }
        self.assertTrue(prose_urls.issubset(set(record["github_urls"])))
        self.assertEqual(record["links"]["github_repos"], record["github_repos"])

    def test_address_chain_extraction_from_real_explorer_urls(self):
        expected = {
            "https://arbiscan.io/address/0x489ee077994B6658eAfA855C308275EAd8097C4A": (
                "0x489ee077994B6658eAfA855C308275EAd8097C4A",
                "Arbitrum",
            ),
            "https://solscan.io/account/StaKE6XNKVVhG8Qu9hDJBqCW3eRe7MDGLz17nJZetLT": (
                "StaKE6XNKVVhG8Qu9hDJBqCW3eRe7MDGLz17nJZetLT",
                "Solana",
            ),
            "https://www.oklink.com/fr/x-layer/address/0xfd28f108e95f4d41daae9dbfff707d677985998e/contract": (
                "0xfd28f108e95f4d41daae9dbfff707d677985998e",
                "X Layer",
            ),
            "https://tronscan.org/#/contract/TGjYzgCyPobsNS9n6WcbdLVR9dH7mWqFx7/code": (
                "TGjYzgCyPobsNS9n6WcbdLVR9dH7mWqFx7",
                "Tron",
            ),
        }
        for asset in fixture("assets.json"):
            record = parsers.normalize_program({"assets": [asset]})
            normalized = record["assets"][0]
            if normalized["url"] in expected:
                self.assertEqual(
                    (normalized["address"], normalized["chain"]), expected[normalized["url"]]
                )
            else:
                # A GitHub source path containing /contract/util/ must not be
                # mistaken for an explorer address.
                self.assertIsNone(normalized["address"])
                self.assertIsNone(normalized["chain"])

    def test_address_and_chain_come_from_any_asset_url(self):
        asset = {
            "type": "smart_contract",
            "url": (
                "https://app.example.org/vault "
                "https://arbiscan.io/address/0x489ee077994B6658eAfA855C308275EAd8097C4A"
            ),
        }
        normalized = parsers.normalize_program({"assets": [asset]})["assets"][0]
        self.assertEqual(normalized["url"], "https://app.example.org/vault")
        self.assertEqual(normalized["urls"][1], "https://arbiscan.io/address/0x489ee077994B6658eAfA855C308275EAd8097C4A")
        self.assertEqual(normalized["address"], "0x489ee077994B6658eAfA855C308275EAd8097C4A")
        self.assertEqual(normalized["chain"], "Arbitrum")

    def test_string_ecosystem_tag_is_not_split_into_characters(self):
        record = parsers.normalize_program({"tags": {"ecosystem": "Ethereum"}})
        self.assertEqual(record["ecosystems"], ["Ethereum"])
        self.assertEqual(record["chains"], ["Ethereum"])

    def test_kyc_free_submission_and_paused_flags_from_real_summaries(self):
        summaries = {item["slug"]: item for item in fixture("index_summaries.json")}
        records = {
            slug: parsers.normalize_program({}, summary=summary)
            for slug, summary in summaries.items()
        }

        self.assertTrue(records["balancer"]["paused"])
        self.assertEqual(records["balancer"]["status"], "paused")
        self.assertEqual(records["balancer"]["paused_at"], "2026-10-14")
        self.assertFalse(records["balancer"]["kyc_required"])
        self.assertFalse(records["balancer"]["free_submission"])

        self.assertTrue(records["lido"]["free_submission"])
        self.assertFalse(records["lido"]["pay_to_submit"])
        self.assertFalse(records["lido"]["paused"])

        self.assertTrue(records["arbitrum"]["kyc_required"])
        self.assertEqual(records["arbitrum"]["chains"], ["Arbitrum", "ETH"])
        self.assertIsNone(records["arbitrum"]["chain"])

        self.assertEqual(records["sei"]["chains"], ["Sei"])
        self.assertEqual(records["sei"]["chain"], "Sei")
        self.assertTrue(records["sei"]["free_submission"])

        paused_payload = {
            "slug": "spark-lightspark",
            "project": "Spark (Lightspark)",
            "pausedAt": "2026-12-02T12:10:14.615Z",
            "pausedMessage": "Paused while working on program updates and fixes",
        }
        self.assertEqual(
            parsers.normalize_program(paused_payload)["paused_message"],
            "Paused while working on program updates and fixes",
        )

    def test_payload_none_values_fall_back_to_summary(self):
        payload = {"slug": "demo", "maxBounty": None, "kyc": None, "isPayToSubmit": None}
        summary = {
            "slug": "demo",
            "project": "Demo",
            "maxBounty": 1234,
            "kyc": True,
            "isPayToSubmit": False,
        }
        record = parsers.normalize_program(payload, summary=summary)
        self.assertEqual(record["max_bounty"], 1234)
        self.assertTrue(record["kyc_required"])
        self.assertTrue(record["free_submission"])

    def test_chains_are_derived_from_assets_when_tags_are_empty(self):
        payload = {
            "slug": "demo",
            "project": "Demo",
            "tags": {},
            "assets": [
                {"url": "https://arbiscan.io/address/0x" + "a" * 40},
                {"url": "https://etherscan.io/address/0x" + "b" * 40},
            ],
        }
        record = parsers.normalize_program(payload)
        self.assertEqual(record["ecosystems"], [])
        self.assertEqual(record["chains"], ["Arbitrum", "Ethereum"])
        self.assertIsNone(record["chain"])


class DocumentLinkTests(unittest.TestCase):
    def test_order_and_dedupe(self):
        record = {
            "documentation": [{"title": "Docs", "url": "https://docs.demo.xyz"}],
            "codebases": [{"title": "Code", "url": "https://github.com/demo/repo"}],
            "links": {"website": "https://demo.xyz", "github": "https://github.com/demo/repo"},
            "audits": [{"auditor": "ABC", "url": "https://demo.xyz/report.pdf"}],
            "assets": [{"url": "https://github.com/demo/repo/blob/main/a.sol"}],
        }
        links = parsers.collect_document_links(record)
        self.assertEqual(
            [link["category"] for link in links],
            ["documentation", "codebase", "website", "audit", "asset_repo"],
        )
        urls = [link["url"] for link in links]
        self.assertEqual(len(urls), len(set(urls)))

    def test_multiple_urls_in_one_reference_are_kept(self):
        record = {
            "codebases": [
                {
                    "title": "Code",
                    "url": "https://github.com/demo/one",
                    "urls": ["https://github.com/demo/one", "https://github.com/demo/two"],
                }
            ],
            "links": {"codebases": ["https://github.com/demo/one", "https://github.com/demo/two"]},
        }
        links = parsers.collect_document_links(record)
        self.assertEqual(
            [link["url"] for link in links],
            ["https://github.com/demo/one", "https://github.com/demo/two"],
        )

    def test_prose_github_repos_are_fetchable(self):
        record = {
            "github_repos": ["https://github.com/demo/one", "https://github.com/demo/two"],
            "audits": [{"auditor": "ABC", "url": "https://demo.xyz/report.pdf"}],
        }
        links = parsers.collect_document_links(record)
        self.assertEqual(
            [link["url"] for link in links],
            ["https://github.com/demo/one", "https://github.com/demo/two", "https://demo.xyz/report.pdf"],
        )
        self.assertEqual([link["category"] for link in links], ["codebase", "codebase", "audit"])

    def test_raw_githubusercontent_repo_without_trailing_slash(self):
        self.assertEqual(
            parsers.github_repo_from_url(
                "https://raw.githubusercontent.com/demo/repo"
            ),
            ("demo", "repo"),
        )
        self.assertEqual(
            parsers.github_repo_from_url(
                "https://raw.githubusercontent.com/demo/repo/main/src/a.sol"
            ),
            ("demo", "repo"),
        )

    def test_oklink_chain_is_found_after_locale_and_unknown_segment(self):
        payload = {
            "assets": [
                {
                    "url": "https://www.oklink.com/en/address/0x" + "a" * 40 + "/bsc"
                }
            ]
        }
        record = parsers.normalize_program(payload)
        self.assertEqual(record["chains"], ["BSC"])

    def test_string_asset_urls_are_not_iterated_as_characters(self):
        record = {
            "assets": [
                {
                    "type": "smart_contract",
                    "urls": "https://github.com/demo/repo",
                    "description": "Repo",
                }
            ]
        }
        links = parsers.collect_document_links(record)
        self.assertEqual(
            [link["url"] for link in links],
            ["https://github.com/demo/repo"],
        )


if __name__ == "__main__":
    unittest.main()
