"""Importable scraper for live Immunefi bug bounty programs.

Quick start::

    from immunefi import get_all_data

    programs = get_all_data(limit=3)                       # in memory only
    programs = get_all_data(save_dir="data/immunefi")      # + parquet & Markdown docs
"""

from __future__ import annotations

from .config import EXPORT_FORMATS
from .logging_utils import setup_logging
from .scraper import ImmunefiScraper, get_all_data

__version__ = "0.1.0"

__all__ = [
    "EXPORT_FORMATS",
    "ImmunefiScraper",
    "get_all_data",
    "setup_logging",
    "__version__",
]
