"""Command line interface for the historical-hack scraper."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from .collect import collect_source
from .export import sample_records, write_exports
from .sources import SOURCES, SourceError, clone_or_update, get_source

DEFAULT_CACHE = Path.home() / ".cache" / "historical_hacks"
DEFAULT_OUT = Path("data") / "historical"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m historical_hacks",
        description="Export cached historical DeFi exploit PoCs for neural-evm-hunter.",
    )
    parser.add_argument(
        "--source",
        default="defihacklabs",
        choices=sorted(SOURCES),
        help="public exploit repository to clone/update (default: defihacklabs)",
    )
    parser.add_argument("--repo-url", default=None, help="override the source git URL")
    parser.add_argument(
        "--repo-dir",
        default=None,
        help="parse an existing checkout instead of cloning/updating",
    )
    parser.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--sample", type=int, default=None, help="random sample size")
    parser.add_argument("--seed", type=int, default=0, help="sampling seed")
    parser.add_argument("--all", action="store_true", help="export every parsed record")
    parser.add_argument("--limit", type=int, default=None, help="parse at most N files")
    parser.add_argument("--offline", action="store_true", help="use the cached checkout only")
    parser.add_argument("--no-update", action="store_true", help="do not fetch an existing clone")
    parser.add_argument(
        "--include-standalone",
        action="store_true",
        help="include non-forkable standalone contracts in bounties too",
    )
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--list-sources", action="store_true")
    return parser


def run(
    args: argparse.Namespace, *, runner: Optional[Callable[..., Any]] = None
) -> int:
    if args.list_sources:
        for name in sorted(SOURCES):
            print(f"{name}: {SOURCES[name].description} ({SOURCES[name].repo_url})")
        return 0
    if args.all and args.sample is not None:
        print("--all and --sample are mutually exclusive", file=sys.stderr)
        return 2
    if args.sample is not None and args.sample < 0:
        print("--sample must be >= 0", file=sys.stderr)
        return 2

    try:
        spec = get_source(args.source)
    except SourceError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.repo_dir:
        root = Path(args.repo_dir).expanduser().resolve()
        if not root.is_dir():
            print(f"--repo-dir does not exist: {root}", file=sys.stderr)
            return 2
    else:
        repo_url = args.repo_url or spec.repo_url
        destination = Path(args.cache_dir).expanduser() / spec.name
        try:
            root = clone_or_update(
                repo_url,
                destination,
                offline=bool(args.offline),
                update=not bool(args.no_update),
                runner=runner,
            )
        except (SourceError, OSError) as exc:
            print(f"source error: {exc}", file=sys.stderr)
            return 2

    collection = collect_source(spec, root, source_name=spec.name, limit=args.limit)
    sample = None if args.all else args.sample
    selected = sample_records(collection.records, sample=sample, seed=args.seed)
    diagnostics = collection.manifest_diagnostics(source=spec.name, root=root)
    paths = write_exports(
        selected,
        diagnostics,
        Path(args.out_dir),
        sample=sample,
        seed=args.seed,
        include_standalone=bool(args.include_standalone),
    )
    if not args.quiet:
        print(
            f"source={spec.name} parsed={len(collection.records)} "
            f"skipped={len(collection.skipped)} selected={len(selected)}"
        )
        for key, path in paths.items():
            print(f"{key}: {path}")
    if not selected:
        print("no historical records parsed", file=sys.stderr)
        return 1
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run(args)


__all__ = ["build_parser", "main", "run"]
