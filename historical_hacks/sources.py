"""Shallow/blobless Git caching for public historical exploit repositories."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Sequence

Command = Sequence[str]
Runner = Callable[..., Any]


class SourceError(RuntimeError):
    """A source repository could not be cloned or updated."""


@dataclass(frozen=True)
class SourceSpec:
    name: str
    repo_url: str
    parser: str
    subdir: str = ""
    description: str = ""


SOURCES: Dict[str, SourceSpec] = {
    "defihacklabs": SourceSpec(
        name="defihacklabs",
        repo_url="https://github.com/SunWeb3Sec/DeFiHackLabs.git",
        parser="foundry",
        subdir="src/test",
        description="SunWeb3Sec/DeFiHackLabs Foundry exploit PoCs",
    ),
    "smartbugs": SourceSpec(
        name="smartbugs",
        repo_url="https://github.com/smartbugs/smartbugs-curated.git",
        parser="standalone",
        subdir="dataset",
        description="SmartBugs-curated vulnerable Solidity contracts",
    ),
    "damn-vulnerable-defi": SourceSpec(
        name="damn-vulnerable-defi",
        repo_url="https://github.com/theredguild/damn-vulnerable-defi.git",
        parser="standalone",
        subdir="src",
        description="Damn Vulnerable DeFi standalone Solidity challenges",
    ),
}


def get_source(name: str) -> SourceSpec:
    key = name.strip().lower()
    if key not in SOURCES:
        raise SourceError(
            f"unknown source {name!r}; choose one of {', '.join(sorted(SOURCES))}"
        )
    return SOURCES[key]


def _run_checked(command: Command, *, timeout: float) -> None:
    completed = subprocess.run(
        list(command),
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise SourceError(f"command failed ({completed.returncode}): {' '.join(command)}\n{detail}")


def clone_or_update(
    repo_url: str,
    destination: Path,
    *,
    offline: bool = False,
    update: bool = True,
    timeout: float = 900.0,
    runner: Optional[Runner] = None,
) -> Path:
    """Clone a repository shallowly and bloblessly, or refresh an existing clone.

    ``runner`` is injectable for offline tests.  It must be callable like
    ``subprocess.run`` and may return any object; only a non-zero return code is
    inspected.
    """
    destination = destination.expanduser().resolve()
    has_git = (destination / ".git").is_dir()
    if offline:
        if destination.is_dir() and any(destination.iterdir()):
            return destination
        raise SourceError(
            f"offline mode requires an existing cached checkout at {destination}"
        )

    if has_git:
        if update:
            fetch = [
                "git", "-C", str(destination), "fetch",
                "--filter=blob:none", "--depth=1", "--no-tags", "origin",
            ]
            reset = ["git", "-C", str(destination), "reset", "--hard", "FETCH_HEAD"]
            if runner is None:
                _run_checked(fetch, timeout=timeout)
                _run_checked(reset, timeout=timeout)
            else:
                _invoke(runner, fetch, timeout)
                _invoke(runner, reset, timeout)
        return destination

    if destination.exists() and any(destination.iterdir()):
        raise SourceError(
            f"{destination} exists but is not a git checkout; pass --offline to reuse it"
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "git",
        "clone",
        "--filter=blob:none",
        "--depth=1",
        "--no-tags",
        repo_url,
        str(destination),
    ]
    if runner is None:
        _run_checked(command, timeout=timeout)
    else:
        _invoke(runner, command, timeout)
    if not destination.is_dir():
        raise SourceError(f"clone did not create {destination}")
    return destination


def _invoke(runner: Runner, command: Command, timeout: float) -> None:
    result = runner(list(command), check=False, capture_output=True, text=True, timeout=timeout)
    returncode = getattr(result, "returncode", 0)
    if returncode:
        stderr = getattr(result, "stderr", "") or ""
        stdout = getattr(result, "stdout", "") or ""
        raise SourceError(
            f"command failed ({returncode}): {' '.join(command)}\n{(stderr or stdout).strip()}"
        )


__all__ = ["SOURCES", "SourceError", "SourceSpec", "clone_or_update", "get_source"]
