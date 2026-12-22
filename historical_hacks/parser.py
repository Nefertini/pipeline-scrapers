"""Parse historical DeFi exploit PoCs without executing Solidity.

The primary source is Foundry test code from SunWeb3Sec/DeFiHackLabs.  The
parser deliberately works on source text (comments stripped for call/address
analysis, original text retained for diagnostics) so it is fast and offline.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .chains import chain_from_env_text, normalize_chain
from .models import HistoricalHack, TargetAddress, TokenHint

_ADDRESS_RE = re.compile(r"0x[a-fA-F0-9]{40}")
_TX_RE = re.compile(r"0x[a-fA-F0-9]{64}")
_HEX_BYTES_RE = re.compile(r'hex"([0-9a-fA-F]{64})"')
_CHEATCODE = "0x7109709ecfa91a80626ff3989d68f67f5b1dd12d"
_INFRA = {_CHEATCODE, "0x" + "00" * 20}
# Attacker labels are matched as standalone tokens so a real target named e.g.
# ``CheatPool`` or ``ConsoleVault`` is not dropped: the word must not be part of
# a longer alphabetic identifier (trailing digits such as ``attacker2`` are ok).
_ATTACKER_RE = re.compile(
    r"(?<![A-Za-z])(?:attacker|hacker|exploiter|badactor|evil|cheat|console|vm)(?![A-Za-z])",
    re.I,
)
_TOKEN_TYPE_RE = re.compile(r"\b(?:IERC20|IERC721|IERC1155|ERC20|ERC721|ERC1155)\b")
_TOKEN_NAME_RE = re.compile(
    r"token|erc20|erc721|erc1155|usdc|usdt|dai|weth|wbtc|busd|usde|usds|"
    r"wbnb|frax|crv|link|shib|pepe|meme|stable|underlying",
    re.I,
)
_TARGET_NAME_RE = re.compile(
    r"protocol|target|victim|vulnerable|vault|pool|market|bridge|router|proxy|"
    r"lending|exchange|staking|implementation|controller|manager|factory|pair",
    re.I,
)
_FORK_NAMES = ("createSelectFork", "createFork", "rollFork")

_CATEGORY_KEYWORDS: Sequence[Tuple[str, Tuple[str, ...]]] = (
    ("reentrancy", ("reentrancy", "reentrant", "re-entrancy")),
    ("flash_loan", ("flash loan", "flashloan", "flash-loan")),
    ("price_manipulation", ("price manipulation", "oracle manipulation", "spot price", "manipulat")),
    ("oracle", ("oracle", "price feed", "chainlink")),
    ("access_control", ("access control", "onlyowner", "permission", "unauthorized", "privilege")),
    ("integer_overflow", ("overflow", "underflow")),
    ("delegatecall", ("delegatecall", "delegate call")),
    ("signature_validation", ("signature", "permit", "ecdsa", "ecrecover")),
    ("bridge", ("bridge", "cross-chain", "cross chain")),
    ("liquidity_removal", ("remove liquidity", "rug pull", "liquidity")),
    ("governance", ("governance", "proposal", "vote")),
    ("approval", ("approval", "allowance", "approve")),
    ("donation", ("donation", "donate")),
    ("inflation", ("inflation", "share price", "first depositor")),
    ("sandwich", ("sandwich", "mev", "front-run", "frontrun")),
    ("logic_error", ("logic", "validation", "bypass", "business")),
)

_DECL_RE = re.compile(
    r"\b(?:uint256|int256|uint|int|bytes32|string|address)\s+"
    r"(?:(?:public|private|internal|constant|immutable)\s+)*"
    r"([A-Za-z_]\w*)\s*=\s*([^;]+);"
)
_ASSIGN_RE = re.compile(r"\b([A-Za-z_]\w*)\s*=\s*([^;]+);")


@dataclass
class ParseOutcome:
    record: Optional[HistoricalHack] = None
    skipped_reason: str = ""
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.record is not None


def strip_comments(text: str) -> str:
    """Remove Solidity comments while preserving string literals."""
    out: List[str] = []
    index = 0
    state = "code"
    quote = ""
    while index < len(text):
        char = text[index]
        nxt = text[index + 1] if index + 1 < len(text) else ""
        if state == "code":
            if char == "/" and nxt == "/":
                state = "line"
                index += 2
                continue
            if char == "/" and nxt == "*":
                state = "block"
                index += 2
                continue
            if char in ('"', "'"):
                state = "string"
                quote = char
                out.append(char)
                index += 1
                continue
            out.append(char)
            index += 1
        elif state == "line":
            if char == "\n":
                out.append(char)
                state = "code"
            index += 1
        elif state == "block":
            if char == "*" and nxt == "/":
                state = "code"
                index += 2
            else:
                index += 1
        else:
            out.append(char)
            if char == "\\" and index + 1 < len(text):
                out.append(text[index + 1])
                index += 2
                continue
            # Close only on the quote that opened the string.  Closing on any
            # double quote desynchronises on a single-quoted string containing
            # ``"`` and lets a commented-out fork call be parsed as real.
            if char == quote:
                state = "code"
            index += 1
    return "".join(out)


def _iter_calls(code: str, name: str) -> Iterable[Tuple[int, List[str]]]:
    pattern = re.compile(r"\b" + re.escape(name) + r"\s*\(")
    for match in pattern.finditer(code):
        args: List[str] = []
        index = match.end()
        depth = 1
        quote = ""
        buffer: List[str] = []
        while index < len(code) and depth > 0:
            char = code[index]
            if quote:
                buffer.append(char)
                if char == "\\" and index + 1 < len(code):
                    buffer.append(code[index + 1])
                    index += 2
                    continue
                if char == quote:
                    quote = ""
                index += 1
                continue
            if char in ('"', "'"):
                quote = char
                buffer.append(char)
                index += 1
                continue
            if char == "(":
                depth += 1
                buffer.append(char)
            elif char == ")":
                depth -= 1
                if depth == 0:
                    break
                buffer.append(char)
            elif char == "," and depth == 1:
                args.append("".join(buffer).strip())
                buffer = []
            else:
                buffer.append(char)
            index += 1
        args.append("".join(buffer).strip())
        yield match.start(), args


def _declarations(code: str) -> Dict[str, str]:
    declarations: Dict[str, str] = {}
    for match in _DECL_RE.finditer(code):
        declarations[match.group(1)] = match.group(2).strip()
    for match in _ASSIGN_RE.finditer(code):
        declarations.setdefault(match.group(1), match.group(2).strip())
    return declarations


def _strip_casts(expression: str) -> str:
    return re.sub(r"\b(?:uint256|int256|uint|int|bytes32|address)\s*\(([^()]*)\)", r"\1", expression)


def resolve_int(expression: str, declarations: Dict[str, str], depth: int = 0) -> Optional[int]:
    """Resolve a Solidity integer expression, including simple constants."""
    if depth > 8:
        return None
    resolved = _strip_casts(expression).strip()
    if not resolved:
        return None

    def replace(name_match: re.Match[str]) -> str:
        name = name_match.group(0)
        value = declarations.get(name)
        if value is None:
            return name
        nested = resolve_int(value, declarations, depth + 1)
        return str(nested) if nested is not None else name

    resolved = re.sub(r"\b[A-Za-z_]\w*\b", replace, resolved)
    resolved = resolved.replace("_", "")
    if not re.fullmatch(r"[0-9a-fA-FxX\s+\-*/()]+", resolved):
        return None
    try:
        node = ast.parse(resolved, mode="eval")
    except SyntaxError:
        return None
    allowed = (
        ast.Expression,
        ast.BinOp,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.FloorDiv,
        ast.Div,
        ast.Mod,
        ast.Constant,
        ast.UnaryOp,
        ast.USub,
        ast.UAdd,
    )
    if not all(isinstance(item, allowed) for item in ast.walk(node)):
        return None
    try:
        value = eval(compile(node, "<historical-block>", "eval"), {"__builtins__": {}}, {})
    except (ArithmeticError, TypeError, ValueError):
        return None
    if (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= 1_000_000_000
    ):
        return value
    return None


def _resolve_stringish(expression: str, declarations: Dict[str, str]) -> str:
    resolved = expression.strip()

    def replace(name_match: re.Match[str]) -> str:
        name = name_match.group(0)
        value = declarations.get(name)
        if value is None:
            return name
        if value.strip().startswith(('"', "'")):
            return value
        return name

    return re.sub(r"\b[A-Za-z_]\w*\b", replace, resolved)


def _chain_from_expression(expression: str, declarations: Dict[str, str]) -> Optional[str]:
    resolved = _resolve_stringish(expression, declarations)
    chain = normalize_chain(resolved)
    if chain:
        return chain
    return chain_from_env_text(resolved) or chain_from_env_text(expression)


def _contains_minus_one(expression: str, declarations: Dict[str, str], depth: int = 0) -> bool:
    if depth > 8:
        return False
    if re.search(r"-\s*1(?![\d_])", expression):
        return True
    for name in re.findall(r"\b[A-Za-z_]\w*\b", expression):
        value = declarations.get(name)
        if value and _contains_minus_one(value, declarations, depth + 1):
            return True
    return False


def resolve_tx_hash(expression: str, declarations: Dict[str, str], depth: int = 0) -> str:
    if depth > 8:
        return ""
    resolved = _strip_casts(expression).strip()
    match = _TX_RE.search(resolved)
    if match:
        return match.group(0)
    match = _HEX_BYTES_RE.search(resolved)
    if match:
        return "0x" + match.group(1)
    name = resolved.strip()
    value = declarations.get(name)
    if value:
        return resolve_tx_hash(value, declarations, depth + 1)
    return ""


def _tx_hash_from(
    text: str, expressions: Sequence[str] = (), declarations: Optional[Dict[str, str]] = None
) -> str:
    for match in re.finditer(
        r"(?im)^\s*//\s*(?:Attack\s+Tx|Transaction|TX|Tx)\s*:?\s*(?:https?://\S+/tx/)?"
        r"(0x[a-fA-F0-9]{64})",
        text,
    ):
        return match.group(1)
    for expression in expressions:
        found = resolve_tx_hash(expression, declarations or {})
        if found:
            return found
    match = _TX_RE.search(text)
    if match:
        return match.group(0)
    match = _HEX_BYTES_RE.search(text)
    return "0x" + match.group(1) if match else ""


def _category(text: str, path: str) -> Tuple[str, List[str]]:
    haystack = f"{path}\n{text}".lower()
    found: List[str] = []
    for category, words in _CATEGORY_KEYWORDS:
        if any(word in haystack for word in words):
            found.append(category)
    return (found[0] if found else "unknown", found)


def _web_repo_url(repo_url: str) -> str:
    return repo_url[:-4] if repo_url.endswith(".git") else repo_url


def _project_name(path: str) -> str:
    stem = Path(path).stem
    stem = re.sub(r"(?i)(?:_?exp(?:loit)?(?:_?\d+)?|_?hack(?:_?\d+)?|_?poc|_?attack)$", "", stem)
    stem = re.sub(r"[_-]+", " ", stem).strip()
    return stem or Path(path).stem


def _date_from_path(path: str) -> str:
    match = re.search(r"(?:^|/)(\d{4}-\d{2})(?:/|$)", path)
    return match.group(1) if match else ""


def _statement_label(statement: str, address: str) -> Tuple[str, str]:
    position = statement.lower().find(address.lower())
    if position < 0:
        return "", ""
    lhs = statement[:position]
    equals = lhs.find("=")
    if equals >= 0:
        lhs = lhs[:equals]
    names = re.findall(r"[A-Za-z_]\w*", lhs)
    return (names[-1] if names else "", lhs.strip())


def extract_addresses(text: str, code: str) -> Tuple[List[TargetAddress], List[TokenHint], Dict[str, Any]]:
    labels: Dict[str, str] = {}
    types: Dict[str, str] = {}
    for statement in code.split(";"):
        for match in _ADDRESS_RE.finditer(statement):
            address = match.group(0).lower()
            label, type_text = _statement_label(statement, address)
            if label and address not in labels:
                labels[address] = label
            if type_text and address not in types:
                types[address] = type_text
            labels.setdefault(address, "")

    comment_targets: List[str] = []
    for match in re.finditer(
        r"(?im)^\s*//\s*(?:Vulnerable\s+Contract|Target|Protocol|Victim)\s*:\s*"
        r"(0x[a-fA-F0-9]{40})",
        text,
    ):
        comment_targets.append(match.group(1).lower())

    candidates: List[Tuple[str, str, bool]] = []
    for address, label in labels.items():
        if address in _INFRA:
            continue
        if re.fullmatch(r"0x0{39}[1-9a-f]", address):
            continue
        if _ATTACKER_RE.search(label):
            continue
        type_text = types.get(address, "")
        tokenish = bool(_TOKEN_TYPE_RE.search(type_text) or _TOKEN_NAME_RE.search(label))
        candidates.append((address, label, tokenish))

    tokens = [
        TokenHint(address=address, label=label)
        for address, label, tokenish in candidates
        if tokenish
    ][:20]

    targets: List[TargetAddress] = []
    primary = [item for item in candidates if not item[2]]
    if primary:
        def score(item: Tuple[str, str, bool]) -> Tuple[int, int]:
            _address, label, _tokenish = item
            value = 3 if _TARGET_NAME_RE.search(label) else 0
            value += 1 if label[:1].isupper() else 0
            return (value, -labels_index(labels, _address))

        for address, label, _tokenish in sorted(primary, key=score, reverse=True)[:10]:
            targets.append(TargetAddress(address=address, label=label, role="target"))
    elif candidates:
        def fallback_score(item: Tuple[str, str, bool]) -> Tuple[int, int]:
            address, label, _tokenish = item
            value = 3 if _TARGET_NAME_RE.search(label) else 0
            return (value, -labels_index(labels, address))

        address, label, _tokenish = sorted(candidates, key=fallback_score, reverse=True)[0]
        targets.append(TargetAddress(address=address, label=label, role="target"))

    if not targets:
        for address in comment_targets:
            targets.append(TargetAddress(address=address, label="vulnerable_contract", role="target"))

    diagnostics = {
        "address_count": len(labels),
        "token_hint_count": len(tokens),
        "comment_target_count": len(comment_targets),
    }
    return targets, tokens, diagnostics


def labels_index(labels: Dict[str, str], address: str) -> int:
    for index, key in enumerate(labels):
        if key == address:
            return index
    return 10_000


def _fork_details(
    code: str, declarations: Dict[str, str], text: str
) -> Tuple[Optional[str], Optional[int], str, bool, str, List[Dict[str, Any]]]:
    calls: List[Tuple[int, str, List[str]]] = []
    for name in _FORK_NAMES:
        for position, args in _iter_calls(code, name):
            calls.append((position, name, args))
    calls.sort(key=lambda item: item[0])

    chain: Optional[str] = None
    fork_block: Optional[int] = None
    block_expression = ""
    block_inferred = False
    tx_hash = ""
    diagnostics: List[Dict[str, Any]] = []

    for _position, name, args in calls:
        if not args:
            continue
        if name == "rollFork":
            expression = args[0]
            block = resolve_int(expression, declarations)
            if block is not None:
                fork_block = block
                block_expression = expression
                block_inferred = _contains_minus_one(expression, declarations)
            else:
                tx_hash = tx_hash or _tx_hash_from("", [expression], declarations)
            diagnostics.append({"call": name, "args": args, "resolved_block": block})
            continue

        expression = args[0]
        found_chain = _chain_from_expression(expression, declarations)
        if found_chain and chain is None:
            chain = found_chain
        block: Optional[int] = None
        if len(args) > 1:
            block = resolve_int(args[1], declarations)
            if block is not None and fork_block is None:
                fork_block = block
                block_expression = args[1]
                block_inferred = _contains_minus_one(args[1], declarations)
            elif block is None:
                tx_hash = tx_hash or _tx_hash_from("", [args[1]], declarations)
        diagnostics.append(
            {"call": name, "args": args, "chain": found_chain, "resolved_block": block}
        )

    if not tx_hash:
        tx_hash = _tx_hash_from(
            text, [item[2][-1] for item in calls if len(item[2]) > 1], declarations
        )
    return chain, fork_block, block_expression, block_inferred, tx_hash, diagnostics


def parse_foundry_source(
    text: str,
    path: str,
    *,
    source: str = "defihacklabs",
    repo_url: str = "https://github.com/SunWeb3Sec/DeFiHackLabs",
) -> ParseOutcome:
    if not text.strip():
        return ParseOutcome(skipped_reason="empty_file")
    code = strip_comments(text)
    if not any(name in code for name in _FORK_NAMES):
        return ParseOutcome(skipped_reason="no_fork_call")
    declarations = _declarations(code)
    chain, fork_block, block_expression, block_inferred, tx_hash, fork_calls = _fork_details(
        code, declarations, text
    )
    if fork_block is None:
        reason = "tx_hash_only" if tx_hash else "no_block_number"
        return ParseOutcome(
            skipped_reason=reason,
            detail=f"tx_hash={tx_hash or 'none'} fork calls={fork_calls}",
        )
    if not chain:
        return ParseOutcome(
            skipped_reason="unknown_chain",
            detail=f"fork calls={fork_calls}",
        )
    targets, token_hints, target_diagnostics = extract_addresses(text, code)
    if not targets:
        return ParseOutcome(skipped_reason="no_target_address")
    category, categories = _category(text, path)
    project = _project_name(path)
    date = _date_from_path(path)
    hack_block = fork_block + 1 if block_inferred else fork_block
    diagnostics: Dict[str, Any] = {
        "fork_calls": fork_calls,
        "block_provenance": "fork_call",
        "declarations": {
            key: value for key, value in declarations.items() if key in block_expression
        },
        **target_diagnostics,
        "tx_hash": tx_hash,
    }
    record = HistoricalHack(
        source=source,
        path=path,
        project=project,
        date=date,
        chain=chain,
        fork_block=fork_block,
        hack_block=hack_block,
        block_expression=block_expression,
        block_inferred=block_inferred,
        block_provenance="fork_call",
        tx_hash=tx_hash,
        targets=targets,
        token_hints=token_hints,
        exploit_category=category,
        exploit_categories=categories,
        reference_poc_path=path,
        url=f"{_web_repo_url(repo_url).rstrip('/')}/blob/main/{path}",
        forkable=True,
        parse_diagnostics=diagnostics,
    )
    return ParseOutcome(record=record)


def parse_standalone_source(
    text: str,
    path: str,
    *,
    source: str,
    repo_url: str,
) -> ParseOutcome:
    if not text.strip():
        return ParseOutcome(skipped_reason="empty_file")
    code = strip_comments(text)
    targets, token_hints, target_diagnostics = extract_addresses(text, code)
    contract_match = re.search(r"\bcontract\s+([A-Za-z_]\w*)", code)
    if not targets and not contract_match:
        return ParseOutcome(skipped_reason="no_contract")
    if not targets and contract_match:
        targets = [TargetAddress(address="", label=contract_match.group(1), role="contract")]
    category, categories = _category(text, path)
    record = HistoricalHack(
        source=source,
        path=path,
        project=_project_name(path),
        date=_date_from_path(path),
        chain=None,
        fork_block=None,
        hack_block=None,
        block_provenance="none",
        targets=targets,
        token_hints=token_hints,
        exploit_category=category,
        exploit_categories=categories,
        reference_poc_path=path,
        url=f"{_web_repo_url(repo_url).rstrip('/')}/blob/HEAD/{path}",
        forkable=False,
        parse_diagnostics={
            "kind": "standalone",
            "contract": contract_match.group(1) if contract_match else "",
            **target_diagnostics,
        },
    )
    return ParseOutcome(record=record)


def parse_foundry_file(
    path: Path,
    *,
    root: Path,
    source: str = "defihacklabs",
    repo_url: str = "https://github.com/SunWeb3Sec/DeFiHackLabs",
) -> ParseOutcome:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return ParseOutcome(skipped_reason="read_error", detail=str(exc))
    relative = path.relative_to(root).as_posix()
    return parse_foundry_source(text, relative, source=source, repo_url=repo_url)


def parse_standalone_file(
    path: Path,
    *,
    root: Path,
    source: str,
    repo_url: str,
) -> ParseOutcome:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return ParseOutcome(skipped_reason="read_error", detail=str(exc))
    relative = path.relative_to(root).as_posix()
    return parse_standalone_source(text, relative, source=source, repo_url=repo_url)


__all__ = [
    "ParseOutcome",
    "extract_addresses",
    "parse_foundry_file",
    "parse_foundry_source",
    "parse_standalone_file",
    "parse_standalone_source",
    "resolve_int",
    "strip_comments",
]
