from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import List, Sequence

from historical_hacks.cli import run
from historical_hacks.export import (
    BOUNTIES_NAME,
    MANIFEST_NAME,
    sample_records,
    write_exports,
)
from historical_hacks.models import HistoricalHack, TargetAddress, TokenHint
from historical_hacks.sources import clone_or_update


def make_record(index: int, *, forkable: bool = True) -> HistoricalHack:
    return HistoricalHack(
        source="defihacklabs",
        path=f"src/test/2024-01/Project{index}_exp.sol",
        project=f"Project{index}",
        date="2024-01",
        chain="Ethereum" if forkable else None,
        fork_block=1_000 + index if forkable else None,
        hack_block=1_001 + index if forkable else None,
        block_expression=f"{1_000 + index}",
        # A parsed PoC whose cheatcode named the block: the only kind that may
        # be forked.
        block_provenance="fork_call" if forkable else "none",
        tx_hash="",
        targets=[TargetAddress(address=f"0x{index:040x}", label="Vault")],
        token_hints=[TokenHint(address="0x" + "11" * 20, label="DAI")],
        exploit_category="reentrancy",
        exploit_categories=["reentrancy"],
        reference_poc_path=f"src/test/2024-01/Project{index}_exp.sol",
        url="https://github.com/SunWeb3Sec/DeFiHackLabs/blob/main/x.sol",
        forkable=forkable,
    )


class SamplingTests(unittest.TestCase):
    def test_sample_is_reproducible_and_ordered(self):
        records = [make_record(index) for index in range(40)]
        first = sample_records(records, sample=12, seed=7)
        second = sample_records(list(reversed(records)), sample=12, seed=7)
        self.assertEqual([record.path for record in first], [record.path for record in second])
        self.assertEqual(len(first), 12)
        self.assertEqual(first, sorted(first, key=lambda record: f"{record.chain}:{record.fork_block:012d}:{record.path}"))

    def test_different_seed_changes_the_sample(self):
        records = [make_record(index) for index in range(40)]
        first = {record.path for record in sample_records(records, sample=12, seed=1)}
        second = {record.path for record in sample_records(records, sample=12, seed=2)}
        self.assertNotEqual(first, second)

    def test_sample_larger_than_corpus_returns_everything(self):
        records = [make_record(index) for index in range(3)]
        self.assertEqual(len(sample_records(records, sample=20, seed=0)), 3)
        self.assertEqual(len(sample_records(records, sample=None, seed=0)), 3)


class ExportTests(unittest.TestCase):
    def test_bounties_are_pipeline_compatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_exports(
                [make_record(1), make_record(2)],
                {"parsed": 2, "skipped": []},
                Path(tmp),
                sample=None,
                seed=0,
            )
            payload = json.loads(paths["bounties"].read_text())
            self.assertEqual(payload["count"], 2)
            self.assertIn("programs", payload)
            bounty = payload["programs"][0]
            self.assertEqual(bounty["assets"][0]["type"], "smart_contract")
            self.assertTrue(bounty["assets"][0]["url"].startswith("https://etherscan.io/address/"))
            self.assertEqual(bounty["block_number"], bounty["fork_block"] + 1)
            self.assertEqual(bounty["historical"]["source"], "defihacklabs")

    def test_manifest_contains_ground_truth_and_skipped_reasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnostics = {
                "parsed": 1,
                "skipped_count": 1,
                "skipped": [{"path": "bad.sol", "reason": "no_fork_call"}],
            }
            paths = write_exports(
                [make_record(1)], diagnostics, Path(tmp), sample=1, seed=4
            )
            manifest = json.loads(paths["manifest"].read_text())
            self.assertEqual(manifest["count"], 1)
            self.assertEqual(manifest["seed"], 4)
            record = manifest["records"][0]
            self.assertEqual(record["fork_block"], 1_001)
            self.assertEqual(record["hack_block"], 1_002)
            self.assertEqual(record["reference_poc_path"], record["path"])
            self.assertEqual(manifest["diagnostics"]["skipped"][0]["reason"], "no_fork_call")
            self.assertTrue((Path(tmp) / BOUNTIES_NAME).exists())
            self.assertTrue((Path(tmp) / MANIFEST_NAME).exists())

    def test_standalone_records_are_manifest_only_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_exports(
                [make_record(1, forkable=False)],
                {"parsed": 1, "skipped": []},
                Path(tmp),
                sample=None,
                seed=0,
            )
            bounties = json.loads(paths["bounties"].read_text())
            manifest = json.loads(paths["manifest"].read_text())
            self.assertEqual(bounties["count"], 0)
            self.assertEqual(manifest["count"], 1)
            self.assertFalse(manifest["records"][0]["forkable"])


class TokenHintContractTests(unittest.TestCase):
    """``manifest["records"][i]["token_hints"]`` is what the gauntlet loads.

    ``run_historical_gauntlet.HistoricalTarget.token_hints()`` reads the manifest
    ``token_hints`` entries (dicts with ``address``, or bare strings) and never
    treats bounty ``assets`` -- which the exporter fills with target contracts --
    as tokens.  Pin that shape here so the two repos cannot drift.
    """

    def test_manifest_records_carry_addressable_token_hints(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_exports(
                [make_record(1)], {"parsed": 1, "skipped": []}, Path(tmp), sample=1, seed=0
            )
            manifest = json.loads(paths["manifest"].read_text())
            bounties = json.loads(paths["bounties"].read_text())
            record = manifest["records"][0]

            hints = record["token_hints"]
            self.assertEqual([hint["address"] for hint in hints], ["0x" + "11" * 20])
            self.assertTrue(all(isinstance(hint, dict) for hint in hints))

            # The gauntlet's loader, verbatim: dict entries and bare strings.
            loaded = []
            for hint in hints:
                address = hint.get("address") if isinstance(hint, dict) else hint
                if address:
                    loaded.append(address.lower())
            self.assertEqual(loaded, ["0x" + "11" * 20])

            # Bounty assets are target contracts, never the drained token.
            assets = bounties["programs"][0]["assets"]
            self.assertEqual([asset["address"] for asset in assets], ["0x" + f"{1:040x}"])


class SourceCacheTests(unittest.TestCase):
    class RecordingRunner:
        def __init__(self) -> None:
            self.commands: List[List[str]] = []

        def __call__(self, command: Sequence[str], **_kwargs: object) -> object:
            self.commands.append(list(command))
            destination = Path(command[-1])
            if command[1] == "clone":
                (destination / ".git").mkdir(parents=True)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

    def test_clone_is_shallow_and_blobless(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = self.RecordingRunner()
            destination = Path(tmp) / "repo"
            clone_or_update("https://example.test/repo.git", destination, runner=runner)
            command = runner.commands[0]
            self.assertIn("--filter=blob:none", command)
            self.assertIn("--depth=1", command)
            self.assertEqual(command[0], "git")
            self.assertEqual(command[1], "clone")

    def test_update_uses_fetch_and_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "repo"
            (destination / ".git").mkdir(parents=True)
            runner = self.RecordingRunner()
            clone_or_update("https://example.test/repo.git", destination, runner=runner)
            self.assertEqual(len(runner.commands), 2)
            self.assertEqual(runner.commands[0][-1], "origin")
            self.assertEqual(runner.commands[1][-1], "FETCH_HEAD")


def _write_foundry_repo(root: Path, count: int) -> None:
    base = root / "src" / "test" / "2024-01"
    base.mkdir(parents=True)
    for index in range(count):
        (base / f"Project{index}_exp.sol").write_text(
            f"""
            contract T {{
                address constant Target = 0x{0x1000 + index:040x};
                function setUp() public {{ vm.createSelectFork("mainnet", {1_000 + index}); }}
            }}
            """,
            encoding="utf-8",
        )


class CliTests(unittest.TestCase):
    def test_cli_parses_repo_dir_and_samples_reproducibly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            _write_foundry_repo(root, 8)
            out_a = Path(tmp) / "a"
            out_b = Path(tmp) / "b"
            base_args = [
                "--repo-dir",
                str(root),
                "--sample",
                "3",
                "--seed",
                "9",
                "--quiet",
            ]
            self.assertEqual(run(self._args([*base_args, "--out-dir", str(out_a)])), 0)
            self.assertEqual(run(self._args([*base_args, "--out-dir", str(out_b)])), 0)
            first = json.loads((out_a / MANIFEST_NAME).read_text())
            second = json.loads((out_b / MANIFEST_NAME).read_text())
            self.assertEqual(first["count"], 3)
            self.assertEqual(
                [record["id"] for record in first["records"]],
                [record["id"] for record in second["records"]],
            )

    def test_cli_all_exports_every_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            _write_foundry_repo(root, 5)
            out = Path(tmp) / "out"
            args = self._args(
                ["--repo-dir", str(root), "--all", "--quiet", "--out-dir", str(out)]
            )
            self.assertEqual(run(args), 0)
            payload = json.loads((out / MANIFEST_NAME).read_text())
            self.assertEqual(payload["count"], 5)

    def test_cli_rejects_all_plus_sample(self):
        args = self._args(["--all", "--sample", "2"])
        self.assertEqual(run(args), 2)

    @staticmethod
    def _args(argv: List[str]):
        from historical_hacks.cli import build_parser

        return build_parser().parse_args(argv)


if __name__ == "__main__":
    unittest.main()

class ProvenanceGuardTests(unittest.TestCase):
    """A block with no fork call behind it must never become a bounty."""

    def test_forkable_record_without_provenance_is_dropped(self):
        record = make_record(3)
        record.block_provenance = "none"
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_exports(
                [record],
                {"parsed": 1, "skipped": []},
                Path(tmp),
                sample=None,
                seed=0,
            )
            bounties = json.loads(paths["bounties"].read_text())
            manifest = json.loads(paths["manifest"].read_text())
        self.assertEqual(bounties["count"], 0)
        # The record stays in the manifest so the skip is visible and explained.
        self.assertEqual(manifest["count"], 1)
        self.assertEqual(manifest["records"][0]["block_provenance"], "none")

    def test_provenance_is_exported_in_the_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_exports(
                [make_record(4)],
                {"parsed": 1, "skipped": []},
                Path(tmp),
                sample=None,
                seed=0,
            )
            manifest = json.loads(paths["manifest"].read_text())
        self.assertEqual(manifest["records"][0]["block_provenance"], "fork_call")
