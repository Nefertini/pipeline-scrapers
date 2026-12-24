"""Chain resolution for fork endpoints: the chain label must beat ``mainnet``."""

from __future__ import annotations

import unittest

from historical_hacks.chains import (
    chain_from_env_text,
    chain_id_for,
    explorer_for,
    normalize_chain,
)
from historical_hacks.parser import parse_foundry_source

_BASE_POC = """
pragma solidity ^0.8.20;

interface Vm {
    function createSelectFork(string calldata urlOrAlias, uint256 blockNumber)
        external
        returns (uint256);
}

contract BaseVaultExploit {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function testExploit() public {
        vm.createSelectFork("https://mainnet.base.org", 12_345_678);
        address vault = 0x1111111111111111111111111111111111111111;
        require(vault != address(0), "vault");
    }
}
"""


class NormalizeChainTests(unittest.TestCase):
    def test_canonical_rpc_endpoints_resolve_to_their_own_chain(self):
        cases = {
            "https://mainnet.base.org": "Base",
            "https://mainnet.optimism.io": "Optimism",
            "https://mainnet.unichain.org": "Unichain",
            "https://mainnet.era.zksync.io": "zkSync",
            "https://mainnet.gnosischain.com": "Gnosis",
            "https://optimistic.etherscan.io": "Optimism",
        }
        for endpoint, expected in cases.items():
            with self.subTest(endpoint=endpoint):
                self.assertEqual(normalize_chain(endpoint), expected)

    def test_ethereum_endpoints_still_resolve_to_ethereum(self):
        for endpoint in (
            "mainnet",
            "https://rpc.ankr.com/eth",
            "https://ethereum-rpc.publicnode.com",
            "https://mainnet.infura.io/v3/KEY",
            "https://etherscan.io/address/0x0",
        ):
            with self.subTest(endpoint=endpoint):
                self.assertEqual(normalize_chain(endpoint), "Ethereum")

    def test_other_chain_endpoints_keep_their_chain(self):
        self.assertEqual(normalize_chain("base"), "Base")
        self.assertEqual(normalize_chain("https://base-rpc.publicnode.com"), "Base")
        self.assertEqual(normalize_chain("https://bsc-dataseed.bnbchain.org"), "BSC")

    def test_env_names_prefer_the_specific_chain(self):
        self.assertEqual(chain_from_env_text("BASE_RPC_URL"), "Base")
        self.assertEqual(chain_from_env_text("MAINNET_BASE_RPC"), "Base")
        self.assertEqual(chain_from_env_text("ETH_RPC_URL"), "Ethereum")

    def test_a_base_endpoint_exports_base_ids(self):
        self.assertEqual(chain_id_for(normalize_chain("https://mainnet.base.org")), 8453)
        self.assertEqual(explorer_for(normalize_chain("https://mainnet.base.org")), "https://basescan.org")


class ParserChainTests(unittest.TestCase):
    def test_poc_forking_a_base_endpoint_is_exported_on_base(self):
        outcome = parse_foundry_source(_BASE_POC, "src/test/BaseVault_exp.sol")
        record = outcome.record
        self.assertIsNotNone(record, outcome.skipped_reason)
        assert record is not None
        self.assertEqual(record.chain, "Base")
        self.assertEqual(record.chain_id, 8453)


if __name__ == "__main__":
    unittest.main()
