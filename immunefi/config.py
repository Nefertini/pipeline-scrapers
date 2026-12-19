"""Static configuration for the Immunefi scraper."""

from __future__ import annotations

BASE_URL = "https://immunefi.com"
BOUNTY_INDEX_URL = f"{BASE_URL}/bug-bounty/"
PROGRAM_URL = BASE_URL + "/bug-bounty/{slug}/scope/"
PROGRAM_INFORMATION_URL = BASE_URL + "/bug-bounty/{slug}/information/"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 4
DEFAULT_BACKOFF_BASE = 1.0
DEFAULT_BACKOFF_MAX = 30.0
DEFAULT_RETRY_AFTER_MAX = 300.0
DEFAULT_MIN_INTERVAL = 0.7
DEFAULT_MAX_INTERVAL = 10.0
DEFAULT_CHECKPOINT_MAX_AGE_HOURS = 24.0
DEFAULT_MAX_DOCS_PER_PROGRAM = 12
DEFAULT_MAX_DOC_BYTES = 5 * 1024 * 1024

RETRY_STATUS_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})

SCHEMA_VERSION = 2

EXPORT_FORMATS = ("parquet", "csv", "json")
