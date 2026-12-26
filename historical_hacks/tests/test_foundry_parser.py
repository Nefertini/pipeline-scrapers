from __future__ import annotations

import os
import unittest
from pathlib import Path

from historical_hacks.parser import (
    parse_foundry_source,
    parse_standalone_source,
    resolve_int,
    strip_comments,
)


def parse(text: str, path: str = "src/test/2024-01/Example_exp.sol"):
    return parse_foundry_source(text, path, source="defihacklabs")


class FoundryForkParsingTests(unittest.TestCase):
    def test_named_rpc_constant_and_attack_block_minus_one(self):
        source = """
        // @Summary flash loan price manipulation
        interface IERC20 { function balanceOf(address) external view returns (uint256); }
        contract ContractTest {
            uint256 internal constant ATTACK_BLOCK = 19_000_000;
            string internal constant MAINNET_ARCHIVE = "https://eth-mainnet.example/v1/key";
            IERC20 internal constant DAI = IERC20(0x6B175474E89094C44Da98b954EedeAC495271d0F);
            address internal constant ATTACKER = 0x1111111111111111111111111111111111111111;
            address internal constant Vault = 0x2222222222222222222222222222222222222222;
            function setUp() public { vm.createSelectFork(MAINNET_ARCHIVE, ATTACK_BLOCK - 1); }
        }
        """
        outcome = parse(source)
        self.assertTrue(outcome.ok, outcome.skipped_reason)
        record = outcome.record
        assert record is not None
        self.assertEqual(record.chain, "Ethereum")
        self.assertEqual(record.chain_id, 1)
        self.assertEqual(record.fork_block, 18_999_999)
        self.assertEqual(record.hack_block, 19_000_000)
        self.assertTrue(record.block_inferred)
        # The block came from this PoC's own cheatcode, so it may be forked.
        self.assertEqual(record.block_provenance, "fork_call")
        self.assertEqual(record.parse_diagnostics["block_provenance"], "fork_call")
        self.assertEqual(record.targets[0].address, "0x2222222222222222222222222222222222222222")
        self.assertEqual(record.targets[0].label, "Vault")
        self.assertEqual(record.token_hints[0].label, "DAI")
        self.assertEqual(record.exploit_category, "flash_loan")

    def test_url_string_selects_chain_and_underscored_block(self):
        source = """
        contract T {
            address constant Target = 0x3333333333333333333333333333333333333333;
            function setUp() public { cheats.createSelectFork("https://bsc-mainnet.public.blastapi.io", 29_365_171); }
        }
        """
        outcome = parse(source)
        self.assertTrue(outcome.ok, outcome.skipped_reason)
        record = outcome.record
        assert record is not None
        self.assertEqual(record.chain, "BSC")
        self.assertEqual(record.fork_block, 29_365_171)

    def test_roll_fork_sets_the_pinned_block(self):
        source = """
        contract T {
            address constant Target = 0x4444444444444444444444444444444444444444;
            function setUp() public {
                vm.createSelectFork("mainnet");
                vm.rollFork(18_000_000);
            }
        }
        """
        outcome = parse(source)
        self.assertTrue(outcome.ok, outcome.skipped_reason)
        record = outcome.record
        assert record is not None
        self.assertEqual(record.fork_block, 18_000_000)
        self.assertEqual(record.block_expression, "18_000_000")

    def test_hex_block_literal_with_underscores(self):
        source = """
        contract T {
            address constant Target = 0x5555555555555555555555555555555555555555;
            function setUp() public { vm.createSelectFork("base", 0x1_2_3); }
        }
        """
        outcome = parse(source)
        self.assertTrue(outcome.ok, outcome.skipped_reason)
        record = outcome.record
        assert record is not None
        self.assertEqual(record.chain, "Base")
        self.assertEqual(record.fork_block, 0x123)

    def test_env_or_alias_and_multiline_call(self):
        source = """
        contract T {
            address constant Target = 0x6666666666666666666666666666666666666666;
            function setUp() public {
                vm.createSelectFork(
                    vm.envOr("BSC_RPC_URL", string("bsc")),
                    12_345_678
                );
            }
        }
        """
        outcome = parse(source)
        self.assertTrue(outcome.ok, outcome.skipped_reason)
        record = outcome.record
        assert record is not None
        self.assertEqual(record.chain, "BSC")
        self.assertEqual(record.fork_block, 12_345_678)

    def test_create_fork_plus_select_fork(self):
        source = """
        contract T {
            address constant Target = 0x7777777777777777777777777777777777777777;
            function setUp() public {
                uint256 forkId = vm.createFork("bsc", 29_554_461);
                vm.selectFork(forkId);
            }
        }
        """
        outcome = parse(source)
        self.assertTrue(outcome.ok, outcome.skipped_reason)
        record = outcome.record
        assert record is not None
        self.assertEqual(record.chain, "BSC")
        self.assertEqual(record.fork_block, 29_554_461)

    def test_tx_hash_only_fork_is_reported_not_guessed(self):
        source = """
        contract T {
            bytes32 private constant attackTx = hex"247f4b3dbde9d8ab95c9766588d80f8dae835129225775ebd05a6dd2c69cd79f";
            address constant Target = 0x8888888888888888888888888888888888888888;
            function setUp() public { vm.createSelectFork("bsc", attackTx); }
        }
        """
        outcome = parse(source)
        self.assertFalse(outcome.ok)
        self.assertEqual(outcome.skipped_reason, "tx_hash_only")
        self.assertIn("0x247f4b3d", outcome.detail)

    def test_no_block_and_unknown_chain_are_distinct(self):
        no_block = parse(
            """
            contract T {
                address constant Target = 0x9999999999999999999999999999999999999999;
                function setUp() public { vm.createSelectFork("mainnet"); }
            }
            """
        )
        self.assertEqual(no_block.skipped_reason, "no_block_number")
        unknown = parse(
            """
            contract T {
                address constant Target = 0x9999999999999999999999999999999999999999;
                function setUp() public { vm.createSelectFork("not-a-chain", 123); }
            }
            """
        )
        self.assertEqual(unknown.skipped_reason, "unknown_chain")

    def test_corrupt_and_non_fork_files_do_not_raise(self):
        self.assertEqual(parse("").skipped_reason, "empty_file")
        self.assertEqual(parse("contract X { uint256 a; }").skipped_reason, "no_fork_call")
        # Unbalanced Solidity must not crash the batch parser.
        broken = parse('contract X { function setUp() public { vm.createSelectFork("mainnet", ')
        self.assertFalse(broken.ok)
        self.assertIn(broken.skipped_reason, {"no_block_number", "no_fork_call", "no_target_address"})

    def test_comment_target_fallback(self):
        source = """
        // Vulnerable Contract : 0xAbCdEf0000000000000000000000000000000001
        contract T {
            function setUp() public { vm.createSelectFork("mainnet", 1_000); }
        }
        """
        outcome = parse(source)
        self.assertTrue(outcome.ok, outcome.skipped_reason)
        record = outcome.record
        assert record is not None
        self.assertEqual(record.targets[0].address, "0xabcdef0000000000000000000000000000000001")

    def test_comments_and_strings_are_not_treated_as_code(self):
        text = '// createSelectFork("bsc", 1)\nstring x = "createSelectFork"; /* block */ address a;'
        code = strip_comments(text)
        self.assertNotIn("//", code)
        self.assertIn('"createSelectFork"', code)
        self.assertNotIn("block", code)

    def test_resolve_int_rejects_env_and_accepts_nested_constants(self):
        declarations = {"ATTACK_BLOCK": "19_000_000", "FORK_BLOCK": "ATTACK_BLOCK - 1"}
        self.assertEqual(resolve_int("FORK_BLOCK", declarations), 18_999_999)
        self.assertIsNone(resolve_int('vm.envUint("FORK_BLOCK")', declarations))
        self.assertIsNone(resolve_int("block.number", declarations))


class StandaloneParsingTests(unittest.TestCase):
    def test_standalone_contract_pack(self):
        source = """
        // Reentrancy vault challenge
        contract Vault {
            address public owner;
            mapping(address => uint256) public balances;
            function withdraw() external { (bool ok,) = msg.sender.call{value: balances[msg.sender]}(""); require(ok); }
        }
        """
        outcome = parse_standalone_source(
            source, "src/Vault.sol", source="damn-vulnerable-defi", repo_url="https://example.test/repo"
        )
        self.assertTrue(outcome.ok, outcome.skipped_reason)
        record = outcome.record
        assert record is not None
        self.assertFalse(record.forkable)
        self.assertIsNone(record.fork_block)
        self.assertEqual(record.project, "Vault")
        self.assertEqual(record.exploit_category, "reentrancy")
        self.assertEqual(record.targets[0].label, "Vault")

    def test_standalone_file_without_contract_is_skipped(self):
        outcome = parse_standalone_source(
            "// just a comment\n", "src/Empty.sol", source="smartbugs", repo_url="https://example.test"
        )
        self.assertEqual(outcome.skipped_reason, "no_contract")


class CommentStrippingTests(unittest.TestCase):
    def test_single_quoted_string_with_double_quote_does_not_desync(self):
        source = (
            "contract T {\n"
            "    string s = 'a\"b';\n"
            "    // vm.createSelectFork(\"mainnet\", 123);\n"
            "    address constant Target = 0x1111111111111111111111111111111111111111;\n"
            "}\n"
        )
        self.assertNotIn("createSelectFork", strip_comments(source))
        outcome = parse_foundry_source(source, "src/test/2024-01/Fake_exp.sol")
        self.assertFalse(outcome.ok)
        self.assertIsNone(outcome.record)
        self.assertEqual(outcome.skipped_reason, "no_fork_call")

    def test_string_literal_contents_are_preserved(self):
        source = "contract T { string s = 'a\"b'; }"
        self.assertEqual(strip_comments(source), source)


class AttackerLabelTests(unittest.TestCase):
    def test_legit_target_names_are_not_hidden(self):
        from historical_hacks.parser import extract_addresses

        code = (
            "CheatPool internal constant cheatPool = "
            "CheatPool(0x2222222222222222222222222222222222222222);\n"
            "ConsoleVault internal constant consoleVault = "
            "ConsoleVault(0x3333333333333333333333333333333333333333);\n"
            "address internal constant attacker = 0x4444444444444444444444444444444444444444;\n"
        )
        targets, _tokens, _meta = extract_addresses("", code)
        addresses = {target.address for target in targets}
        self.assertIn("0x2222222222222222222222222222222222222222", addresses)
        self.assertIn("0x3333333333333333333333333333333333333333", addresses)
        self.assertNotIn("0x4444444444444444444444444444444444444444", addresses)


def _defihacklabs_checkout() -> Path | None:
    """A real corpus checkout, from a local clone or the CLI's cache directory."""
    candidates = [Path("/tmp/DeFiHackLabs")]
    cache = os.environ.get("HISTORICAL_HACKS_CACHE")
    if cache:
        candidates.append(Path(cache) / "defihacklabs")
    else:
        from historical_hacks.cli import DEFAULT_CACHE

        candidates.append(Path(DEFAULT_CACHE) / "defihacklabs")
    for candidate in candidates:
        if (candidate / "src" / "test").is_dir():
            return candidate
    return None


DEHACKLABS_ROOT = _defihacklabs_checkout()


class RealWorldSmokeTests(unittest.TestCase):
    @unittest.skipUnless(
        DEHACKLABS_ROOT is not None,
        "real DeFiHackLabs checkout is not present (run the CLI once to warm the cache)",
    )
    def test_real_defihacklabs_parser_recall(self):
        from historical_hacks.collect import collect_source
        from historical_hacks.sources import get_source

        assert DEHACKLABS_ROOT is not None
        collection = collect_source(get_source("defihacklabs"), DEHACKLABS_ROOT)
        self.assertGreater(len(collection.records), 900)
        self.assertTrue(any("Euler" in record.path for record in collection.records))


if __name__ == "__main__":
    unittest.main()
