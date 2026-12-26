"""Chain aliases, ids and explorer URLs used by historical Foundry PoCs."""

from __future__ import annotations

import re
from typing import Dict, Iterable, Optional

CHAIN_ALIASES: Dict[str, str] = {
    "mainnet": "Ethereum",
    "ethereum": "Ethereum",
    "eth": "Ethereum",
    "bsc": "BSC",
    "bnb": "BSC",
    "binance": "BSC",
    "base": "Base",
    "arbitrum": "Arbitrum",
    "arb": "Arbitrum",
    "polygon": "Polygon",
    "matic": "Polygon",
    "avalanche": "Avalanche",
    "avax": "Avalanche",
    "optimism": "Optimism",
    "op": "Optimism",
    "fantom": "Fantom",
    "ftm": "Fantom",
    "gnosis": "Gnosis",
    "xdai": "Gnosis",
    "celo": "Celo",
    "moonbeam": "Moonbeam",
    "moonriver": "Moonriver",
    "linea": "Linea",
    "scroll": "Scroll",
    "zksync": "zkSync",
    "zksync-era": "zkSync",
    "blast": "Blast",
    "mantle": "Mantle",
    "berachain": "Berachain",
    "sonic": "Sonic",
    "unichain": "Unichain",
    "world": "World",
    "ink": "Ink",
    "mode": "Mode",
    "sei": "Sei",
    "cronos": "Cronos",
    "kava": "Kava",
    "metis": "Metis",
    "manta": "Manta",
    "opbnb": "opBNB",
    "polygon-zkevm": "Polygon zkEVM",
    "zkevm": "Polygon zkEVM",
    "filecoin": "Filecoin",
    "fuse": "Fuse",
    "harmony": "Harmony",
    "aurora": "Aurora",
    "telos": "Telos",
    "boba": "Boba",
    "klaytn": "Kaia",
    "kaia": "Kaia",
    "rsk": "Rootstock",
    "rootstock": "Rootstock",
    "evmos": "Evmos",
    "hyperevm": "HyperEVM",
    "hyperliquid": "HyperEVM",
    "plasma": "Plasma",
    "monad": "Monad",
    "citrea": "Citrea",
    "xdc": "XDC",
    "core": "Core",
    "apechain": "ApeChain",
    "abstract": "Abstract",
    "story": "Story",
    "b3": "B3",
    "zora": "Zora",
    "soneium": "Soneium",
    "etherlink": "Etherlink",
    "lightlink": "LightLink",
    "redstone": "Redstone",
    "lisk": "Lisk",
    "fraxtal": "Fraxtal",
    "mint": "Mint",
    "zkfair": "ZKFair",
    "flow": "Flow",
    "gravity": "Gravity",
    "hemi": "Hemi",
    "iota": "IOTA",
    "kroma": "Kroma",
    "morph": "Morph",
    "neo": "Neo X",
    "neox": "Neo X",
    "omni": "Omni",
    "plume": "Plume",
    "ronin": "Ronin",
    "saakuru": "Saakuru",
    "swell": "Swell",
    "taiko": "Taiko",
    "treasure": "Treasure",
    "zircuit": "Zircuit",
    "zk": "zkSync",
    "era": "zkSync",
}

CHAIN_IDS: Dict[str, int] = {
    "Ethereum": 1,
    "BSC": 56,
    "Base": 8453,
    "Arbitrum": 42161,
    "Polygon": 137,
    "Avalanche": 43114,
    "Optimism": 10,
    "Fantom": 250,
    "Gnosis": 100,
    "Celo": 42220,
    "Moonbeam": 1284,
    "Moonriver": 1285,
    "Linea": 59144,
    "Scroll": 534352,
    "zkSync": 324,
    "Blast": 81457,
    "Mantle": 5000,
    "Berachain": 80094,
    "Sonic": 146,
    "Unichain": 130,
    "World": 480,
    "Ink": 57073,
    "Mode": 34443,
    "Sei": 1329,
    "Cronos": 25,
    "Kava": 2222,
    "Metis": 1088,
    "Manta": 169,
    "opBNB": 204,
    "Polygon zkEVM": 1101,
    "Filecoin": 314,
    "Fuse": 122,
    "Harmony": 1666600000,
    "Aurora": 1313161554,
    "Telos": 40,
    "Boba": 288,
    "Kaia": 8217,
    "Rootstock": 30,
    "Evmos": 9001,
    "HyperEVM": 999,
    "Plasma": 9745,
    "Monad": 143,
    "Citrea": 4114,
    "XDC": 50,
    "Core": 1116,
    "ApeChain": 33139,
    "Abstract": 2741,
    "Story": 1514,
    "B3": 8333,
    "Zora": 7777777,
    "Soneium": 1868,
    "Etherlink": 42793,
    "LightLink": 1890,
    "Redstone": 690,
    "Lisk": 1135,
    "Fraxtal": 252,
    "Mint": 185,
    "ZKFair": 42766,
    "Flow": 747,
    "Gravity": 1625,
    "Hemi": 43111,
    "IOTA": 8822,
    "Kroma": 255,
    "Morph": 2818,
    "Neo X": 47763,
    "Omni": 166,
    "Plume": 98865,
    "Ronin": 2020,
    "Saakuru": 7225878,
    "Swell": 1923,
    "Taiko": 167000,
    "Treasure": 61166,
    "Zircuit": 48900,
}

EXPLORERS: Dict[str, str] = {
    "Ethereum": "https://etherscan.io",
    "BSC": "https://bscscan.com",
    "Base": "https://basescan.org",
    "Arbitrum": "https://arbiscan.io",
    "Polygon": "https://polygonscan.com",
    "Avalanche": "https://snowtrace.io",
    "Optimism": "https://optimistic.etherscan.io",
    "Fantom": "https://ftmscan.com",
    "Gnosis": "https://gnosisscan.io",
    "Celo": "https://celoscan.io",
    "Moonbeam": "https://moonscan.io",
    "Moonriver": "https://moonriver.moonscan.io",
    "Linea": "https://lineascan.build",
    "Scroll": "https://scrollscan.com",
    "zkSync": "https://explorer.zksync.io",
    "Blast": "https://blastscan.io",
    "Mantle": "https://mantlescan.xyz",
    "Berachain": "https://berascan.com",
    "Sonic": "https://sonicscan.org",
    "Unichain": "https://uniscan.xyz",
    "World": "https://worldscan.org",
    "Ink": "https://explorer.inkonchain.com",
    "Mode": "https://explorer.mode.network",
    "Sei": "https://seiscan.io",
    "Cronos": "https://cronoscan.com",
    "Kava": "https://kavascan.com",
    "Metis": "https://andromeda-explorer.metis.io",
    "Manta": "https://mantascan.io",
    "opBNB": "https://opbnbscan.com",
    "Polygon zkEVM": "https://zkevm.polygonscan.com",
    "Filecoin": "https://filfox.info",
    "Fuse": "https://explorer.fuse.io",
    "Harmony": "https://explorer.harmony.one",
    "Aurora": "https://explorer.aurora.dev",
    "Telos": "https://teloscan.io",
    "Boba": "https://bobascan.com",
    "Kaia": "https://kaiascan.io",
    "Rootstock": "https://explorer.rootstock.io",
    "Evmos": "https://escan.live",
    "HyperEVM": "https://hyperevmscan.io",
    "Plasma": "https://plasmascan.to",
    "Monad": "https://monadvision.com",
    "Citrea": "https://explorer.citrea.xyz",
    "XDC": "https://xdcscan.com",
    "Core": "https://scan.coredao.org",
    "ApeChain": "https://apescan.io",
    "Abstract": "https://abscan.org",
    "Story": "https://storyscan.xyz",
    "B3": "https://b3scan.xyz",
    "Zora": "https://explorer.zora.energy",
    "Soneium": "https://soneium.blockscout.com",
    "Etherlink": "https://explorer.etherlink.com",
    "LightLink": "https://phronscan.org",
    "Redstone": "https://explorer.redstone.xyz",
    "Lisk": "https://blockscout.lisk.com",
    "Fraxtal": "https://fraxscan.com",
    "Mint": "https://explorer.mintchain.io",
    "ZKFair": "https://scan.zkfair.io",
    "Flow": "https://evm.flowscan.io",
    "Gravity": "https://explorer.gravity.xyz",
    "Hemi": "https://explorer.hemi.xyz",
    "IOTA": "https://explorer.iota.org",
    "Kroma": "https://blockscout.kroma.network",
    "Morph": "https://explorer.morphl2.io",
    "Neo X": "https://explorer.neo-x.xyz",
    "Omni": "https://explorer.omni.network",
    "Plume": "https://explorer.plume.org",
    "Ronin": "https://app.roninchain.com",
    "Saakuru": "https://explorer.saakuru.app",
    "Swell": "https://explorer.swellnetwork.io",
    "Taiko": "https://taikoscan.io",
    "Treasure": "https://explorer.treasure.lol",
    "Zircuit": "https://explorer.zircuit.com",
}

#: RPC endpoints whose labels are not chain aliases (``mainnet.base.org`` has a
#: generic ``mainnet`` label plus a chain label, and the generic one must never
#: win), or whose chain label is not in ``CHAIN_ALIASES`` at all.
_RPC_HOST_HINTS: Dict[str, str] = {
    "mainnet.base.org": "Base",
    "mainnet.optimism.io": "Optimism",
    "mainnet.unichain.org": "Unichain",
    "mainnet.era.zksync.io": "zkSync",
    "mainnet.mode.network": "Mode",
    "mainnet.gnosischain.com": "Gnosis",
    "rpc.gnosischain.com": "Gnosis",
    "mainnet.citrea.xyz": "Citrea",
    "mainnet.plasma.to": "Plasma",
    "rpc.monad.xyz": "Monad",
    "mainnet.berachain.com": "Berachain",
    "mainnet.ink": "Ink",
    "mainnet.worldchain.xyz": "World",
}

#: Tokens that name Ethereum only because it is the default chain; a chain
#: token elsewhere in the same string is more specific and has to win.
_GENERIC_ETH_TOKENS = frozenset({"mainnet", "main", "eth", "ethereum"})

_URL_HINTS: Dict[str, str] = {
    **_RPC_HOST_HINTS,
    "etherscan.io": "Ethereum",
    "bscscan.com": "BSC",
    "basescan.org": "Base",
    "arbiscan.io": "Arbitrum",
    "polygonscan.com": "Polygon",
    "snowtrace.io": "Avalanche",
    "snowscan.xyz": "Avalanche",
    "optimistic.etherscan.io": "Optimism",
    "ftmscan.com": "Fantom",
    "gnosisscan.io": "Gnosis",
    "celoscan.io": "Celo",
    # The Moon-family shares ``moonscan.io``; the chain-specific hosts must be
    # matched before the generic one or every Moonriver URL resolves to
    # Moonbeam (and exports a chain/URL pair that disagree with each other).
    "moonriver.moonscan.io": "Moonriver",
    "moonbeam.moonscan.io": "Moonbeam",
    "moonscan.io": "Moonbeam",
    "lineascan.build": "Linea",
    "scrollscan.com": "Scroll",
    "explorer.zksync.io": "zkSync",
    "blastscan.io": "Blast",
    "mantlescan.xyz": "Mantle",
    "berascan.com": "Berachain",
    "sonicscan.org": "Sonic",
    "uniscan.xyz": "Unichain",
    "worldscan.org": "World",
    "explorer.inkonchain.com": "Ink",
    "explorer.mode.network": "Mode",
    "seiscan.io": "Sei",
    "cronoscan.com": "Cronos",
    "kavascan.com": "Kava",
    "andromeda-explorer.metis.io": "Metis",
    "mantascan.io": "Manta",
    "opbnbscan.com": "opBNB",
    "zkevm.polygonscan.com": "Polygon zkEVM",
    "filfox.info": "Filecoin",
    "explorer.fuse.io": "Fuse",
    "explorer.harmony.one": "Harmony",
    "explorer.aurora.dev": "Aurora",
    "teloscan.io": "Telos",
    "bobascan.com": "Boba",
    "kaiascan.io": "Kaia",
    "explorer.rootstock.io": "Rootstock",
    "escan.live": "Evmos",
    "hyperevmscan.io": "HyperEVM",
    "plasmascan.to": "Plasma",
    "monadvision.com": "Monad",
    "xdcscan.com": "XDC",
    "scan.coredao.org": "Core",
    "apescan.io": "ApeChain",
    "abscan.org": "Abstract",
    "storyscan.xyz": "Story",
    "b3scan.xyz": "B3",
    "explorer.zora.energy": "Zora",
    "soneium.blockscout.com": "Soneium",
    "explorer.etherlink.com": "Etherlink",
    "phronscan.org": "LightLink",
    "explorer.redstone.xyz": "Redstone",
    "blockscout.lisk.com": "Lisk",
    "fraxscan.com": "Fraxtal",
    "explorer.mintchain.io": "Mint",
    "scan.zkfair.io": "ZKFair",
    "evm.flowscan.io": "Flow",
    "explorer.gravity.xyz": "Gravity",
    "explorer.hemi.xyz": "Hemi",
    "explorer.iota.org": "IOTA",
    "blockscout.kroma.network": "Kroma",
    "explorer.morphl2.io": "Morph",
    "explorer.neo-x.xyz": "Neo X",
    "explorer.omni.network": "Omni",
    "explorer.plume.org": "Plume",
    "app.roninchain.com": "Ronin",
    "explorer.saakuru.app": "Saakuru",
    "explorer.swellnetwork.io": "Swell",
    "taikoscan.io": "Taiko",
    "explorer.treasure.lol": "Treasure",
    "explorer.zircuit.com": "Zircuit",
}

_ENV_HINTS: Dict[str, str] = {
    "ETH": "Ethereum",
    "MAINNET": "Ethereum",
    "ETHEREUM": "Ethereum",
    "BSC": "BSC",
    "BNB": "BSC",
    "BASE": "Base",
    "ARB": "Arbitrum",
    "ARBITRUM": "Arbitrum",
    "POLYGON": "Polygon",
    "MATIC": "Polygon",
    "AVAX": "Avalanche",
    "AVALANCHE": "Avalanche",
    "OP": "Optimism",
    "OPTIMISM": "Optimism",
    "FANTOM": "Fantom",
    "FTM": "Fantom",
    "GNOSIS": "Gnosis",
    "CELO": "Celo",
    "LINEA": "Linea",
    "SCROLL": "Scroll",
    "ZKSYNC": "zkSync",
    "BLAST": "Blast",
    "MANTLE": "Mantle",
    "BERACHAIN": "Berachain",
    "SONIC": "Sonic",
    "UNICHAIN": "Unichain",
    "WORLD": "World",
    "INK": "Ink",
    "MODE": "Mode",
    "SEI": "Sei",
    "CRONOS": "Cronos",
    "KAVA": "Kava",
    "METIS": "Metis",
    "MANTA": "Manta",
    "OPBNB": "opBNB",
    "FLOW": "Flow",
    "MONAD": "Monad",
    "CITREA": "Citrea",
    "XDC": "XDC",
    "CORE": "Core",
    "ZORA": "Zora",
    "TAIKO": "Taiko",
    "PLUME": "Plume",
    "RONIN": "Ronin",
}


def _token_chain(token: str) -> Optional[str]:
    chain = CHAIN_ALIASES.get(token)
    if chain is None:
        chain = _ENV_HINTS.get(token.upper())
    return chain


def _chain_from_tokens(text: str) -> Optional[str]:
    """Chain named by ``text``'s tokens, preferring a specific chain over Ethereum.

    ``https://mainnet.base.org`` carries both a generic ``mainnet`` label and a
    chain label; reading the first match made every ``mainnet.*`` endpoint
    Ethereum, which exported PoCs on the wrong network.
    """
    generic: Optional[str] = None
    for token in re.split(r"[^a-z0-9]+", text):
        chain = _token_chain(token)
        if chain is None:
            continue
        if token in _GENERIC_ETH_TOKENS:
            generic = generic or chain
            continue
        return chain
    return generic


def _host_of(value: str) -> str:
    match = re.match(r"(?i)^(?:[a-z][a-z0-9+.-]*://)?([^/\s?#]+)", value.strip())
    if not match:
        return ""
    return match.group(1).rsplit("@", 1)[-1].split(":", 1)[0].lower()


def normalize_chain(value: str) -> Optional[str]:
    text = value.strip().strip("\"'").lower()
    if not text:
        return None
    if text in CHAIN_ALIASES:
        return CHAIN_ALIASES[text]
    for chain in CHAIN_IDS:
        if text == chain.lower():
            return chain
    # A canonical key we publish must also be a key we accept, otherwise
    # ``chain_supported(bounty["chain"])`` contradicts the flag the same export
    # wrote.  ``worldchain`` was the one key that failed this round trip.
    for label, slug in CHAIN_SLUGS.items():
        if text == slug:
            return label
    # An exact explorer host is authoritative: ``moonriver.moonscan.io`` names
    # Moonriver even though the generic ``moonscan.io`` suffix says Moonbeam.
    host = _host_of(text)
    if host in _URL_HINTS:
        return _URL_HINTS[host]
    # Longest host first: ``optimistic.etherscan.io`` must beat ``etherscan.io``.
    for hint_host, chain in sorted(_URL_HINTS.items(), key=lambda item: -len(item[0])):
        if hint_host in text:
            return chain
    return _chain_from_tokens(text)


def chain_id_for(chain: Optional[str]) -> Optional[int]:
    return CHAIN_IDS.get(chain or "")


def explorer_for(chain: Optional[str]) -> Optional[str]:
    return EXPLORERS.get(chain or "")


def chain_from_env_text(text: str) -> Optional[str]:
    return _chain_from_tokens(text.lower())


#: Canonical, lower-case chain keys shared with the consumer pipeline
#: (``neural-evm-hunter.ingest_encode.CHAIN_IDS`` / ``chain_rpc``).  The package
#: keeps CamelCase labels for humans, but a consumer resolves a chain by its
#: canonical key, so the exporter emits this form.
_SLUG_OVERRIDES: Dict[str, str] = {
    # The consumer spells this one differently from its display label.
    "World": "worldchain",
}


def _slugify(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


CHAIN_SLUGS: Dict[str, str] = {
    label: _SLUG_OVERRIDES.get(label, _slugify(label)) for label in CHAIN_IDS
}


def canonical_chain(chain: Optional[str]) -> Optional[str]:
    """Canonical lower-case key for ``chain`` (a label, alias or URL), if known."""
    if not chain:
        return None
    if chain in CHAIN_SLUGS:
        return CHAIN_SLUGS[chain]
    label = normalize_chain(chain)
    if label is None:
        return None
    return CHAIN_SLUGS.get(label)


#: Canonical keys the consumer pipeline can turn into a chain id and an RPC
#: endpoint: ``neural-evm-hunter`` at ``ae09206``, i.e. ``sourcify.CHAIN_IDS``
#: unioned with ``chain_rpc``'s tables.  A record whose chain is not in here
#: reaches the consumer as a valid bounty it cannot place, so the exporter marks
#: it instead of letting it fail silently.  Keep this in step with that commit:
#: the flag is only useful while it is accurate in both directions.
CONSUMER_CHAIN_KEYS = frozenset(
    {
        "abstract",
        "apechain",
        "arbitrum",
        "aurora",
        "avalanche",
        "b3",
        "base",
        "berachain",
        "blast",
        "bob",
        "boba",
        "bsc",
        "celo",
        "citrea",
        "core",
        "corn",
        "cronos",
        "ethereum",
        "etherlink",
        "evmos",
        "fantom",
        "filecoin",
        "flare",
        "flow",
        "fraxtal",
        "fuse",
        "gnosis",
        "gravity",
        "harmony",
        "hemi",
        "holesky",
        "hyperevm",
        "immutable",
        "ink",
        "intuition",
        "iota",
        "kaia",
        "katana",
        "kava",
        "klaytn",
        "kroma",
        "lightlink",
        "linea",
        "lisk",
        "manta",
        "mantle",
        "megaeth",
        "metis",
        "mint",
        "mode",
        "monad",
        "moonbeam",
        "moonriver",
        "morph",
        "neo-x",
        "omni",
        "opbnb",
        "optimism",
        "plasma",
        "plume",
        "polygon",
        "polygon-zkevm",
        "redstone",
        "ronin",
        "rootstock",
        "saakuru",
        "scroll",
        "sei",
        "sepolia",
        "soneium",
        "sonic",
        "stable",
        "story",
        "swell",
        "tac",
        "taiko",
        "telos",
        "treasure",
        "unichain",
        "world",
        "worldchain",
        "x-layer",
        "xdc",
        "zero",
        "zircuit",
        "zkfair",
        "zksync",
        "zora",
    }
)


def chain_supported(chain: Optional[str]) -> bool:
    """Whether the consumer can resolve ``chain`` to a chain id and an endpoint."""
    return canonical_chain(chain) in CONSUMER_CHAIN_KEYS


def known_chains() -> Iterable[str]:
    return CHAIN_IDS.keys()
