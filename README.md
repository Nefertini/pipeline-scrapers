# pipeline-scrapers

## Historical exploit corpus

`historical_hacks/` exports cached historical DeFi exploit PoCs for
`neural-evm-hunter`. It clones public repositories shallowly and bloblessly
(`git clone --filter=blob:none --depth=1`), parses Foundry `createSelectFork` /
`createFork` / `rollFork` calls, and writes deterministic JSON.

```bash
# default: SunWeb3Sec/DeFiHackLabs, 20-record random sample
python3 -m historical_hacks --sample 20 --seed 7 --out-dir data/historical

# every parsed record
python3 -m historical_hacks --all --out-dir data/historical

# standalone vulnerable Solidity packs
python3 -m historical_hacks --source smartbugs --all --out-dir data/historical

# parse an existing checkout without touching the network
python3 -m historical_hacks --repo-dir /path/to/DeFiHackLabs --all
```

Outputs:

- `historical_bounties.json` — accepted directly by
  `neural-evm-hunter/run_pipeline.py --bounties-json`. `block_number` is the
  hack block; `fork_block` is the pinned fork block (the hack block minus one
  when the PoC itself forks at `ATTACK_BLOCK - 1`).
- `historical_manifest.json` — ground truth (fork/hack block, chain, targets,
  token hints, category, reference `.sol` path) plus every skipped file and the
  parser reason, so recall is auditable.

The parser never executes Solidity. It resolves `uint256`/`int`/`string`/`bytes32`
constants, named RPC aliases, URL chains, `vm.envOr`/`vm.envString` hints,
hex/underscore block literals, and reports transaction-hash-only forks instead
of guessing a block.
