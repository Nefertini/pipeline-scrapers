"""Regression tests for the S10 audit findings (S10-1 … S10-6).

Each test is the audited reproducer turned into an assertion about the correct
behaviour, using the real DeFiHackLabs fixture (header + declarations + fork
call) so the corpus layouts that triggered the defect stay covered.  Nothing is
written to disk and no network call is made.
"""

from __future__ import annotations

import re
import unittest

from historical_hacks.chains import (
    CHAIN_IDS,
    CHAIN_SLUGS,
    CONSUMER_CHAIN_KEYS,
    EXPLORERS,
    canonical_chain,
    chain_id_for,
    chain_supported,
    normalize_chain,
)
from historical_hacks.export import bounty_record, build_manifest
from historical_hacks.parser import parse_foundry_source

MYCOINMASTER_POC = """
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.10;

import "../basetest.sol";
import "../interface.sol";

// @KeyInfo - Total Lost : 653.49 USD
// Attacker : 0xEBE15A67e37203563d0D99AafAf06eCf41305FbA
// Attack Contract : 0x436322d4a854E89cDdaFF00C2c1cB72015f37ca1
// Vulnerable Contract : 0xEF9A10D6abFd5D3aA345a008c0F9132Ce4b23E70
// Attack Tx : https://bscscan.com/tx/0x57865009e1cfb7516240eb901342f3b434c2a2754e14604c838024ffe2e191a7

address constant ATTACKER = 0xEBE15A67e37203563d0D99AafAf06eCf41305FbA;
address constant ATTACK_CONTRACT = 0x436322d4a854E89cDdaFF00C2c1cB72015f37ca1;
address constant MYCOINMASTER = 0xEF9A10D6abFd5D3aA345a008c0F9132Ce4b23E70;
address constant MYC = 0x0f1c6638561F29F489E24D234014F4dEba1A9ABd;
address constant USDT_TOKEN = 0x55d398326f99059fF775485246999027B3197955;

contract ContractTest is BaseTestWithBalanceLog {
    function setUp() public {
        uint256 forkBlock = 56_555_696;
        vm.createSelectFork("bsc", forkBlock);
    }
}
"""

BEGO_POC = """
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.10;

import "forge-std/Test.sol";
import "./../interface.sol";

// @KeyInfo - Total Lost : ~12 WBNB
// Attacker : 0xde01f6Ce91E4F4bdB94BB934d30647d72182320F
// Attack Contract : 0x08a525104Ea2A92aBbcE8e4e61C667eED56f3B42
// Vulnerable Contract : 0xc342774492b54ce5F8ac662113ED702Fc1b34972
// Attack Tx : https://bscscan.com/tx/0x9f4ef3cc55b016ea6b867807a09f80d1b2e36f6cd6fccfaf0182f46060332c57

interface BEGO20 is IERC20 {
    function mint(uint256, string memory, address, bytes32[] memory, bytes32[] memory, uint8[] memory) external;
}

contract ContractTest is Test {
    BEGO20 constant BEGO_TOKEN = BEGO20(0xc342774492b54ce5F8ac662113ED702Fc1b34972);
    IWBNB constant WBNB_TOKEN = IWBNB(payable(0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c));
    Uni_Router_V2 constant PS_ROUTER = Uni_Router_V2(0x10ED43C718714eb63d5aA57B78B54704E256024E);

    function setUp() public {
        vm.createSelectFork("bsc", 22_315_679);
        vm.label(0x88503F48e437a377f1aC2892cBB3a5b09949faDd, "WBNB_BEGO_PAIR");
    }
}
"""

CURVE_POC = """
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.10;

import "forge-std/Test.sol";
import "./../interface.sol";

// @KeyInfo - Total Lost : ~41M USD$
// Attacker : https://etherscan.io/address/0x6ec21d1868743a44318c3c259a6d4953f9978538
// Attack Contract : https://etherscan.io/address/0x466b85b49ec0c5c1eb402d5ea3c4b88864ea0f04
// Vulnerable Contract : https://etherscan.io/address/0x6326debbaa15bcfe603d831e7d75f4fc10d9b43e
// Attack Tx : https://etherscan.io/tx/0xa84aa065ce61dbb1eb50ab6ae67fc31a9da50dd2c74eefd561661bfce2f1620c

interface ICurve {
    function exchange(int128 i, int128 j, uint256 dx, uint256 min_dy) external payable returns (uint256);
}

contract ContractTest is Test {
    IWFTM WETH = IWFTM(payable(0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2));
    IERC20 pETH = IERC20(0x836A808d4828586A69364065A1e064609F5078c7);
    IERC20 LP = IERC20(0x9848482da3Ee3076165ce6497eDA906E66bB85C5);
    ICurve CurvePool = ICurve(0x9848482da3Ee3076165ce6497eDA906E66bB85C5);
    IBalancerVault Balancer = IBalancerVault(0xBA12222222228d8Ba445958a75a0704d566BF2C8);
    uint256 nonce;

    function setUp() public {
        vm.createSelectFork("mainnet", 17_806_055);
    }
}
"""

JULSWAP_POC = """
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.15;

import "../basetest.sol";
import "../interface.sol";

// @KeyInfo - Total Lost : 1.5M
// Attacker : https://bscscan.com/address/0xc3bc29941677db01b9645f7b8b72d27e3ba75372
// Attack Contract : https://bscscan.com/address/0x7c591aab9429af81287951872595a17d5837ce03
// Vulnerable Contract : https://bscscan.com/address/0x32dffc3fe8e3ef3571bf8a72c0d0015c5373f41d
// Attack Tx : https://bscscan.com/tx/0x1751268e620767ff117c5c280e9214389b7c1961c42e77fc704fd88e22f4f77a

contract ContractTest is Test {
    IERC20 JulD = IERC20(0x0fC1cE46624f7C1E9713b1D8C4FC96b5f0D22e0a);
    address constant JULSWAP_PAIR = 0x0242C5c11E3EaEb53298B45C7395dBadc8A120e7;

    function setUp() public {
        vm.createSelectFork("bsc", 7_785_586);
    }
}
"""

METER_POC = """
// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.10;

import "forge-std/Test.sol";
import "./../interface.sol";

contract ContractTest is Test {
    CheatCodes cheat = CheatCodes(0x7109709ECfa91a80626fF3989D68f67F5b1DD12D);
    address attacker = 0x8d3d13cac607B7297Ff61A5E1E71072758AF4D01;
    address sushiSwapRouter = 0x1b02dA8Cb0d097eB8D57A175b88c7D8b47997506;

    function setUp() public {
        cheat.createSelectFork("moonriver", 1_442_490);
    }

    function testExploit() public {
        cheat.startPrank(attacker);
    }
}
"""

MOON_FORK_TEMPLATE = """
pragma solidity 0.8.10;

contract ContractTest is Test {
    address constant SOLARBEAM_ROUTER = 0xAA30eF758139ae4a7f798112902Bf6d65612045f;

    function setUp() public {
        vm.createSelectFork(FORK, 1_442_490);
    }
}
"""

MYCOINMASTER = "0xef9a10d6abfd5d3aa345a008c0f9132ce4b23e70"
ATTACK_CONTRACT = "0x436322d4a854e89cddaff00c2c1cb72015f37ca1"
BEGO = "0xc342774492b54ce5f8ac662113ed702fc1b34972"
CURVE_POOL = "0x6326debbaa15bcfe603d831e7d75f4fc10d9b43e"
BALANCER_VAULT = "0xba12222222228d8ba445958a75a0704d566bf2c8"


def parse(text: str, path: str):
    outcome = parse_foundry_source(text, path)
    assert outcome.record is not None, outcome.skipped_reason
    return outcome.record


class S10_1_AttackerContractTests(unittest.TestCase):
    """The attacker's own contract (or EOA) must never be a scope target."""

    def test_attack_contract_is_not_the_primary_target(self):
        record = parse(MYCOINMASTER_POC, "src/test/2025-08/MyCoinMaster_exp.sol")
        bounty = bounty_record(record)
        self.assertEqual(bounty["assets"][0]["address"], MYCOINMASTER)
        addresses = {asset["address"] for asset in bounty["assets"]}
        self.assertNotIn(ATTACK_CONTRACT, addresses)
        self.assertNotIn("0xebe15a67e37203563d0d99aafaf06ecf41305fba", addresses)

    def test_camel_case_and_compound_spellings_are_all_attacker_markers(self):
        source = """
        contract ContractTest {
            address constant attackContract = 0x1111111111111111111111111111111111111111;
            address constant exploitContract = 0x2222222222222222222222222222222222222222;
            address constant attackerEOA = 0x3333333333333333333333333333333333333333;
            address constant AttackDeployer = 0x4444444444444444444444444444444444444444;
            address constant victimVault = 0x5555555555555555555555555555555555555555;
            function setUp() public { vm.createSelectFork("mainnet", 1_000); }
        }
        """
        record = parse(source, "src/test/2024-01/Camel_exp.sol")
        addresses = {target.address for target in record.targets}
        self.assertEqual(addresses, {"0x5555555555555555555555555555555555555555"})

    def test_attacker_declared_in_the_header_is_dropped_even_with_an_innocuous_label(self):
        source = """
        // Attacker : https://bscscan.com/address/0x6666666666666666666666666666666666666666
        // Attack Contract : https://bscscan.com/address/0x7777777777777777777777777777777777777777
        // Vulnerable Contract : https://bscscan.com/address/0x8888888888888888888888888888888888888888
        contract ContractTest {
            address constant pool = 0x7777777777777777777777777777777777777777;
            address constant market = 0x8888888888888888888888888888888888888888;
            function setUp() public {
                vm.startPrank(0x6666666666666666666666666666666666666666);
                vm.createSelectFork("mainnet", 1_000);
            }
        }
        """
        record = parse(source, "src/test/2024-01/HeaderExp_exp.sol")
        addresses = {target.address for target in record.targets}
        self.assertEqual(record.targets[0].address, "0x8888888888888888888888888888888888888888")
        self.assertNotIn("0x7777777777777777777777777777777777777777", addresses)
        self.assertNotIn("0x6666666666666666666666666666666666666666", addresses)

    def test_a_genuine_target_name_is_still_kept(self):
        source = """
        contract ContractTest {
            CheatPool internal constant cheatPool = CheatPool(0x9999999999999999999999999999999999999999);
            ConsoleVault internal constant consoleVault = ConsoleVault(0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa);
            function setUp() public { vm.createSelectFork("mainnet", 1_000); }
        }
        """
        record = parse(source, "src/test/2024-01/CheatPool_exp.sol")
        addresses = {target.address for target in record.targets}
        self.assertIn("0x9999999999999999999999999999999999999999", addresses)
        self.assertIn("0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", addresses)


class S10_2_TokenVictimTests(unittest.TestCase):
    """A token that the PoC annotates as the victim stays a scope target."""

    def test_annotated_token_is_the_primary_target_not_a_hint(self):
        record = parse(BEGO_POC, "src/test/2022-10/BEGO_exp.sol")
        bounty = bounty_record(record)
        self.assertEqual(bounty["assets"][0]["address"], BEGO)
        self.assertEqual(bounty["assets"][0]["label"], "BEGO_TOKEN")
        hint_addresses = {hint.address for hint in record.token_hints}
        self.assertNotIn(BEGO, hint_addresses)

    def test_manifest_token_hints_exclude_the_victim(self):
        record = parse(BEGO_POC, "src/test/2022-10/BEGO_exp.sol")
        manifest = build_manifest([record], {}, sample=None, seed=0)
        hints = [hint["address"] for hint in manifest["records"][0]["token_hints"]]
        self.assertNotIn(BEGO, hints)
        targets = [target["address"] for target in manifest["records"][0]["targets"]]
        self.assertEqual(targets[0], BEGO)


class S10_3_VulnerableContractAnnotationTests(unittest.TestCase):
    """The PoC's own ``// Vulnerable Contract`` annotation is ground truth."""

    def test_explorer_url_annotation_is_parsed_and_exported_first(self):
        record = parse(CURVE_POC, "src/test/2023-07/Curve_exp01.sol")
        self.assertEqual(record.parse_diagnostics["comment_target_count"], 1)
        bounty = bounty_record(record)
        self.assertEqual(bounty["assets"][0]["address"], CURVE_POOL)
        addresses = [asset["address"] for asset in bounty["assets"]]
        self.assertIn(BALANCER_VAULT, addresses)
        self.assertNotEqual(addresses[0], BALANCER_VAULT)

    def test_annotation_survives_the_ten_target_cap(self):
        literals = "\n".join(
            f"    address constant Vault{index} = 0x{0xDEAD0000 + index:040x};"
            for index in range(20)
        )
        source = f"""
        // Vulnerable Contract : 0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
        contract ContractTest {{
        {literals}
            address constant Detour = 0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb;
            function setUp() public {{ vm.createSelectFork("mainnet", 1_000); }}
        }}
        """
        record = parse(source, "src/test/2024-01/Capped_exp.sol")
        self.assertEqual(record.targets[0].address, "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")
        self.assertLessEqual(len(record.targets), 11)


class S10_4_HackBlockTests(unittest.TestCase):
    """``block_number`` names the block the exploit ran in, not the pre-attack block."""

    def test_bare_fork_literal_with_attack_tx_exports_fork_block_plus_one(self):
        record = parse(JULSWAP_POC, "src/test/2021-05/JulSwap_exp.sol")
        self.assertEqual(record.fork_block, 7_785_586)
        self.assertEqual(record.hack_block, 7_785_587)
        self.assertFalse(record.block_inferred)
        self.assertEqual(record.hack_block_source, "attack_tx_convention")
        self.assertEqual(bounty_record(record)["block_number"], 7_785_587)

    def test_explicit_minus_one_still_reports_fork_plus_one(self):
        source = """
        contract ContractTest {
            uint256 constant ATTACK_BLOCK = 19_000_000;
            address constant Vault = 0x2222222222222222222222222222222222222222;
            function setUp() public { vm.createSelectFork("mainnet", ATTACK_BLOCK - 1); }
        }
        """
        record = parse(source, "src/test/2024-01/MinusOne_exp.sol")
        self.assertEqual(record.fork_block, 18_999_999)
        self.assertEqual(record.hack_block, 19_000_000)
        self.assertEqual(record.hack_block_source, "fork_literal_minus_one")

    def test_no_attack_tx_leaves_the_fork_block_and_flags_it(self):
        source = """
        contract ContractTest {
            address constant Vault = 0x2222222222222222222222222222222222222222;
            function setUp() public { vm.createSelectFork("mainnet", 19_000_000); }
        }
        """
        record = parse(source, "src/test/2024-01/NoTx_exp.sol")
        self.assertEqual(record.hack_block, 19_000_000)
        self.assertEqual(record.hack_block_source, "fork_literal")

    def test_attack_tx_header_variants_are_recognised(self):
        header = "0x1751268e620767ff117c5c280e9214389b7c1961c42e77fc704fd88e22f4f77a"
        variants = (
            f"// Txhash : https://bscscan.com/tx/{header}",
            f"// TX : https://app.blocksec.com/explorer/tx/optimism/{header}",
            f"/**\n Attack tx: https://bscscan.com/tx/{header}\n */",
            f"// @TX\n// https://snowtrace.io/tx/{header}",
        )
        for variant in variants:
            with self.subTest(header=variant.splitlines()[0]):
                source = (
                    f"{variant}\n"
                    "contract ContractTest {\n"
                    "    address constant Vault = 0x2222222222222222222222222222222222222222;\n"
                    '    function setUp() public { vm.createSelectFork("bsc", 7_785_586); }\n'
                    "}\n"
                )
                record = parse(source, "src/test/2021-05/JulSwap_exp.sol")
                self.assertEqual(record.tx_hash, header)
                self.assertEqual(record.hack_block, 7_785_587)
                self.assertEqual(record.hack_block_source, "attack_tx_convention")


class S10_5_ChainVocabularyTests(unittest.TestCase):
    """Exports carry the consumer's canonical chain key, not a drifting label."""

    def test_canonical_keys_match_the_consumer_vocabulary(self):
        cases = {
            "Moonriver": "moonriver",
            "Moonbeam": "moonbeam",
            "BSC": "bsc",
            "zkSync": "zksync",
            "HyperEVM": "hyperevm",
            "opBNB": "opbnb",
            "Polygon zkEVM": "polygon-zkevm",
            "World": "worldchain",
            "Neo X": "neo-x",
        }
        for label, expected in cases.items():
            with self.subTest(label=label):
                self.assertEqual(canonical_chain(label), expected)

    def test_every_chain_has_one_lower_case_key_and_an_id(self):
        self.assertEqual(set(CHAIN_SLUGS), set(CHAIN_IDS))
        slugs = list(CHAIN_SLUGS.values())
        self.assertEqual(len(slugs), len(set(slugs)))
        for label, slug in CHAIN_SLUGS.items():
            with self.subTest(label=label):
                self.assertRegex(slug, r"^[a-z0-9]+(-[a-z0-9]+)*$")
                self.assertIsInstance(chain_id_for(label), int)

    def test_every_canonical_key_is_accepted_back(self):
        # Feeding the published key back in must agree with the published flag.
        for label, slug in CHAIN_SLUGS.items():
            with self.subTest(label=label):
                self.assertEqual(canonical_chain(slug), slug)
                self.assertTrue(chain_supported(slug))

    def test_consumer_keys_cover_the_chains_the_consumer_knows(self):
        for key in ("ethereum", "bsc", "hyperevm", "opbnb", "polygon-zkevm", "worldchain"):
            self.assertIn(key, CONSUMER_CHAIN_KEYS)
        self.assertTrue(chain_supported("HyperEVM"))
        self.assertTrue(chain_supported("Polygon zkEVM"))
        self.assertTrue(chain_supported("World"))

    def test_no_exported_chain_is_marked_unsupported(self):
        # The consumer resolves these by numeric id since neural-evm-hunter
        # ae09206, so a False here would send 37 records down the "cannot place"
        # path the exporter added for chains it genuinely cannot serve.
        unsupported = [label for label in CHAIN_IDS if not chain_supported(label)]
        self.assertEqual(unsupported, [])
        unkeyed = [
            label for label in CHAIN_IDS if canonical_chain(label) not in CONSUMER_CHAIN_KEYS
        ]
        self.assertEqual(unkeyed, [])

    def test_the_previously_unplaceable_chains_are_now_marked_supported(self):
        for label in (
            "Moonriver",
            "Citrea",
            "Flow",
            "Metis",
            "Kava",
            "Cronos",
            "Manta",
            "Neo X",
            "Taiko",
            "Zircuit",
        ):
            with self.subTest(label=label):
                self.assertTrue(chain_supported(label))

    def test_exported_bounty_uses_the_canonical_key(self):
        record = parse(METER_POC, "src/test/2022-02/Meter_exp.sol")
        bounty = bounty_record(record)
        self.assertEqual(bounty["chain"], "moonriver")
        self.assertEqual(bounty["chain_label"], "Moonriver")
        self.assertEqual(bounty["chain_id"], 1285)
        self.assertTrue(bounty["chain_supported"])
        self.assertEqual(bounty["assets"][0]["chain"], "moonriver")
        manifest = build_manifest([record], {}, sample=None, seed=0)
        entry = manifest["records"][0]
        self.assertEqual(entry["chain_slug"], "moonriver")
        self.assertTrue(entry["chain_supported"])


class ConsumerSeamContractTests(unittest.TestCase):
    """The export carries every field the consumer's loader reads.

    ``neural-evm-hunter``'s ``load_corpus`` (ae09206) takes the target address
    from ``assets[].address``, the fork height from ``fork_block`` with
    ``block_number - 1`` only as a fallback, the chain from ``chain_id`` first
    and ``chain`` second, and the seed transaction from ``historical.tx_hash``
    so it can resolve the exact pre-attack block itself.  A rename on either
    side breaks the seam silently, so pin the names here.
    """

    def test_bounty_carries_the_fields_the_consumer_reads(self):
        record = parse(JULSWAP_POC, "src/test/2021-05/JulSwap_exp.sol")
        bounty = bounty_record(record)
        self.assertTrue(bounty["assets"][0]["address"].startswith("0x"))
        self.assertIsInstance(bounty["fork_block"], int)
        self.assertIsInstance(bounty["block_number"], int)
        self.assertEqual(bounty["block_number"], bounty["fork_block"] + 1)
        self.assertIsInstance(bounty["chain_id"], int)
        self.assertIsInstance(bounty["chain"], str)
        self.assertRegex(bounty["historical"]["tx_hash"], r"^0x[0-9a-f]{64}$")
        # The consumer forks one block before the transaction it can see; when
        # the export already names the fork block it never has to infer one.
        self.assertLess(bounty["fork_block"], bounty["block_number"])


class S10_6_MoonriverExplorerTests(unittest.TestCase):
    """The package's own Moonriver URL must not resolve one chain over."""

    def test_moon_family_urls_resolve_to_their_own_chain(self):
        self.assertEqual(normalize_chain(EXPLORERS["Moonriver"]), "Moonriver")
        self.assertEqual(normalize_chain(EXPLORERS["Moonbeam"]), "Moonbeam")
        self.assertEqual(normalize_chain("https://moonriver.moonscan.io/address/0x0"), "Moonriver")
        self.assertEqual(normalize_chain("https://moonbeam.moonscan.io/address/0x0"), "Moonbeam")

    def test_every_published_explorer_url_round_trips(self):
        for chain, url in EXPLORERS.items():
            with self.subTest(chain=chain):
                self.assertEqual(normalize_chain(url), chain)

    def test_forking_the_explorer_url_exports_moonriver(self):
        url = EXPLORERS["Moonriver"]
        by_alias = parse(MOON_FORK_TEMPLATE.replace("FORK", '"moonriver"'), "t.sol")
        by_url = parse(MOON_FORK_TEMPLATE.replace("FORK", f'"{url}"'), "t.sol")
        for record in (by_alias, by_url):
            bounty = bounty_record(record)
            self.assertEqual(bounty["chain"], "moonriver")
            self.assertEqual(bounty["chain_id"], 1285)
            self.assertTrue(bounty["assets"][0]["url"].startswith("https://moonriver.moonscan.io/address/"))
        self.assertEqual(bounty_record(by_alias)["chain_id"], bounty_record(by_url)["chain_id"])
        self.assertTrue(re.match(r"^[a-z0-9-]+$", bounty_record(by_url)["chain"]))


if __name__ == "__main__":
    unittest.main()
