"""Offline tests for record normalisation."""

from __future__ import annotations

import unittest

from immunefi import parsers


class UrlHelperTests(unittest.TestCase):
    def test_first_url_handles_pasted_markdown_links(self):
        raw = "https://devs.spark.fi/](https://devs.spark.fi/"
        self.assertEqual(parsers.first_url(raw), "https://devs.spark.fi/")

    def test_first_url_returns_none_for_plain_text(self):
        self.assertIsNone(parsers.first_url("no link here"))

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


if __name__ == "__main__":
    unittest.main()
