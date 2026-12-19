"""Command line interface: ``python -m immunefi --limit 5 --save-dir data/immunefi``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config
from .logging_utils import setup_logging
from .scraper import ImmunefiScraper


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="immunefi",
        description="Scrape live bug bounty programs from immunefi.com.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Only scrape the first N programs.")
    parser.add_argument(
        "--save-dir",
        type=Path,
        default=None,
        help="Directory for the export, Markdown docs and checkpoint file.",
    )
    parser.add_argument(
        "--format",
        dest="export_format",
        choices=config.EXPORT_FORMATS,
        default="parquet",
        help="Export format when --save-dir is used (default: parquet).",
    )
    parser.add_argument(
        "--no-docs",
        action="store_true",
        help="Skip downloading linked documentation and READMEs.",
    )
    parser.add_argument(
        "--max-docs",
        type=int,
        default=config.DEFAULT_MAX_DOCS_PER_PROGRAM,
        help="Maximum documents to download per program (default: %(default)s).",
    )
    parser.add_argument(
        "--include-paused", action="store_true", help="Include paused programs."
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Ignore and overwrite an existing checkpoint in --save-dir.",
    )
    parser.add_argument(
        "--resume-max-age-hours",
        type=float,
        default=config.DEFAULT_CHECKPOINT_MAX_AGE_HOURS,
        help="Ignore checkpoint rows older than this many hours (default: %(default)s).",
    )
    parser.add_argument(
        "--min-interval",
        type=float,
        default=config.DEFAULT_MIN_INTERVAL,
        help="Minimum seconds between requests to the same host (default: %(default)s).",
    )
    parser.add_argument(
        "--timeout", type=float, default=config.DEFAULT_TIMEOUT, help="HTTP timeout in seconds."
    )
    parser.add_argument(
        "--retries", type=int, default=config.DEFAULT_MAX_RETRIES, help="Retries per request."
    )
    parser.add_argument("--include-raw", action="store_true", help="Keep the raw payload per record.")
    parser.add_argument("--quiet", action="store_true", help="Only print warnings and errors.")
    parser.add_argument("--verbose", action="store_true", help="Debug logging.")
    parser.add_argument("--log-file", type=Path, default=None, help="Also write logs to this file.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logger = setup_logging(
        level="DEBUG" if args.verbose else "INFO",
        quiet=args.quiet,
    )
    if args.log_file:
        import logging

        handler = logging.FileHandler(args.log_file, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)

    with ImmunefiScraper(
        min_interval=args.min_interval,
        max_retries=args.retries,
        timeout=args.timeout,
        include_raw=args.include_raw,
    ) as scraper:
        records = scraper.scrape(
            limit=args.limit,
            save_dir=args.save_dir,
            export_format=args.export_format,
            include_paused=args.include_paused,
            resume=not args.no_resume,
            resume_max_age_hours=args.resume_max_age_hours,
            fetch_docs=False if args.no_docs else None,
            max_docs_per_program=args.max_docs,
            progress=not args.quiet,
        )

    summary = {
        "programs": len(records),
        "save_dir": str(args.save_dir) if args.save_dir else None,
        "export_format": args.export_format if args.save_dir else None,
        "top_programs": [
            {"project": record.get("project"), "max_bounty": record.get("max_bounty")}
            for record in records[:5]
        ],
    }
    if not args.quiet:
        json.dump(summary, sys.stdout, indent=2)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
