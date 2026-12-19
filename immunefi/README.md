# Immunefi Scraper

A reusable Python package that pulls **live bug bounty programs from [immunefi.com](https://immunefi.com/bug-bounty/)** and returns them as plain Python dictionaries — ready for pandas, notebooks, or a data pipeline.

- **Fast by default.** immunefi.com is a Next.js App Router site, so there is no `_next/data/<buildId>` JSON endpoint. The full program objects are embedded in the HTML as React Server Components flight payloads; this package parses them with `httpx` alone (two HTTP requests per program, no browser).
- **Playwright only as a fallback.** If a page ever stops shipping its payload, or a linked docs site renders purely client-side, headless Chromium is used automatically — and only when Playwright is installed.
- **Everything is captured.** Project, max bounty, launch date, rewards per severity, assets in scope, impacts, KYC, overview, rules, out-of-scope notes, known issues, audits, codebases, docs, and every linked repo/README.
- **Docs saved as Markdown.** Linked documentation, whitepapers, audit PDFs, and GitHub READMEs are converted to clean Markdown, one folder per project.
- **Safe to re-run.** Per-host rate limiting, retries with exponential backoff, progress logs that work in notebooks, and a JSONL checkpoint so an interrupted scrape resumes where it stopped.

---

## Install

```bash
pip install -r immunefi/requirements.txt

# Optional JavaScript fallback (Chromium is a separate download):
pip install playwright && playwright install chromium
```

`pandas` and `pyarrow` are only needed for `parquet`/`csv` exports and `pypdf` only for audit PDFs. Google Colab and Kaggle images already ship pandas, pyarrow, and beautifulsoup4.

## Quick start (any Python session)

```python
from immunefi import get_all_data

# In memory only — returns a list of dicts
programs = get_all_data(limit=3)
print(programs[0]["project"], programs[0]["max_bounty"], len(programs[0]["assets"]))

# In memory + parquet + Markdown docs on disk
programs = get_all_data(limit=10, save_dir="data/immunefi", export_format="parquet")
```

Every active program (currently ~140) without a limit:

```python
programs = get_all_data(save_dir="data/immunefi", export_format="json")
```

## Google Colab

```python
# 1. Get the code into the runtime (either clone the repo or upload the immunefi/ folder)
!git clone https://github.com/<your-org>/<your-repo>.git
%cd <your-repo>

# 2. Install dependencies (takes a few seconds)
!pip install -q -r immunefi/requirements.txt

# 3. Scrape
import sys
sys.path.insert(0, ".")

from immunefi import get_all_data

programs = get_all_data(limit=3, save_dir="data/immunefi")
programs[0]["project"], programs[0]["max_bounty"]
```

To read the exported table back:

```python
import pandas as pd
df = pd.read_parquet("data/immunefi/programs.parquet")
df[["project", "max_bounty", "assets_count", "kyc_required"]].head()
```

Colab downloads: `from google.colab import files; files.download("data/immunefi/programs.parquet")`, or mount Drive and point `save_dir` at `/content/drive/MyDrive/immunefi`.

## Kaggle notebooks

```python
# If you uploaded this repository as a Kaggle Dataset (e.g. "immunefi-scraper"):
import sys
sys.path.insert(0, "/kaggle/input/immunefi-scraper")

!pip install -q -r /kaggle/input/immunefi-scraper/immunefi/requirements.txt

from immunefi import get_all_data

# /kaggle/working is the only writable directory
programs = get_all_data(limit=5, save_dir="/kaggle/working/immunefi")
```

If you instead paste the package next to the notebook, `sys.path.insert(0, ".")` is enough.

## CLI

```bash
# First 5 programs, parquet + Markdown docs in data/immunefi
python -m immunefi --limit 5 --save-dir data/immunefi --format parquet

# Everything, as JSON, with 20 documents per program
python -m immunefi --save-dir data/immunefi --format json --max-docs 20

# Metadata only: no documentation downloads, quieter logs
python -m immunefi --limit 20 --no-docs --quiet

# Include paused programs and ignore an existing checkpoint
python -m immunefi --include-paused --no-resume --save-dir data/immunefi
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--limit N` | all | Scrape only the first N programs |
| `--save-dir DIR` | none | Enable disk exports, docs, and checkpointing |
| `--format {parquet,csv,json}` | `parquet` | Export format |
| `--max-docs N` | `12` | Documents downloaded per program |
| `--no-docs` | off | Skip documentation downloads |
| `--include-paused` | off | Include paused programs |
| `--no-resume` | off | Delete the checkpoint and start over |
| `--resume-max-age-hours H` | `24` | Ignore checkpoint rows older than H hours |
| `--min-interval S` | `0.7` | Minimum seconds between requests to one host |
| `--timeout S`, `--retries N` | `30`, `4` | HTTP behaviour |
| `--include-raw` | off | Keep the raw Immunefi payload in each record |
| `--quiet`, `--verbose`, `--log-file PATH` | — | Logging |

## Python API

```python
from immunefi import ImmunefiScraper

with ImmunefiScraper(min_interval=0.7, max_retries=4) as scraper:
    summaries = scraper.list_bounties(limit=10)      # lightweight index rows
    raw = scraper.get_program("sky")                  # raw merged payload
    records = scraper.scrape(limit=10, save_dir="data/immunefi", fetch_docs=False)
```

`get_all_data(limit=None, save_dir=None, export_format="parquet", **options)` is the convenience wrapper. Options: `include_paused`, `fetch_docs` (defaults to `True` when `save_dir` is set), `max_docs_per_program`, `resume`, `resume_max_age_hours`, `min_interval`, `timeout`, `max_retries`, `progress`, `include_raw`.

### What each record contains

| Key | Description |
| --- | --- |
| `schema_version` | Output schema version; checkpoint rows from older schemas are ignored |
| `project`, `slug`, `url`, `status`, `paused` | Identity; `status` is `active` or `paused` |
| `max_bounty`, `max_bounty_usd` | Headline maximum payout in USD |
| `launch_date`, `updated_date`, `end_date`, `paused_at`, `paused_message` | ISO dates and pause reason |
| `kyc_required`, `kyc_level`, `invite_only` | Access requirements |
| `free_submission`, `pay_to_submit`, `pay_to_submit_fee_usdc` | Submission cost |
| `proof_of_concept_type`, `primacy`, `network_type` | Program terms |
| `rewards` | Per severity/asset type: `model`, `min_reward`, `max_reward`, `fixed_reward` |
| `rewards_by_severity` | Highest reward and asset types per severity |
| `impacts` | Accepted impacts with `severity`, `asset_type`, `description` |
| `assets`, `assets_count`, `assets_by_type` | Full scope table. Each asset has `url`, `urls`, `address`, `chain`, `type`, `description`, `added_at` |
| `chains`, `chain` | Chain labels from tags, or derived from explorer URLs when tags are empty |
| `overview`, `description`, `out_of_scope`, `prohibited_activities`, `feasibility_limitations` | Prose rules and scope text |
| `known_issues`, `eligibility_criteria` | Extra constraints |
| `audits` | `auditor`, `date`, `url`, `urls` for every audit report |
| `codebases`, `documentation` | Title/URL/description entries, with every URL in `urls` |
| `links` | Website, GitHub, findings, plus flat lists of docs/codebases/audits and `github_urls`/`github_repos` |
| `github_urls`, `github_repos` | Every GitHub URL in the payload and its repository roots |
| `performance_metrics`, `tags`, `languages`, `ecosystems`, `product_types` | Classification and stats |
| `docs` | Manifest of downloaded Markdown (`url`, `title`, `kind`, `status`, `file`, `bytes`) |
| `scraped_at`, `source_url` | Provenance |

### Disk layout

```
data/immunefi/
├── programs.parquet        # or programs.csv / programs.json
├── manifest.json           # run metadata: counts, format, duration
├── checkpoint.jsonl        # one JSON record per finished program (resume support)
└── docs/
    └── sky/
        ├── index.json      # every link, its status and saved filename
        ├── 01-audit-by-trail-of-bits.md
        └── 02-documentation.md
```

Nested fields (lists, dicts) are stored as JSON strings in `parquet`/`csv` so the schema stays stable across programs; `json` exports keep the native structures. In pandas:

```python
import json
df = pd.read_parquet("data/immunefi/programs.parquet")
df["assets"] = df["assets"].map(json.loads)
```

## How it works

1. `GET https://immunefi.com/bug-bounty/` → the flight payload contains the summary of every program (slug, project, max bounty, KYC flag, tags…).
2. For each slug, `GET /bug-bounty/<slug>/scope/` and `/bug-bounty/<slug>/information/` are parsed and merged. The scope page carries the full asset table; the information page carries long prose blocks such as feasibility limitations. `$<id>` references inside the payload are resolved, so rules text comes through intact.
3. If a page has no usable payload, the HTML is re-rendered with Playwright (when installed) and parsed again.
4. Links are ranked (documentation → codebases → website → every GitHub repo → audits → asset repos), fetched politely, and converted: GitHub repos become READMEs via `raw.githubusercontent.com/HEAD`, blobs become raw files, PDFs are text-extracted, everything else is HTML→Markdown.
5. Records are appended to the checkpoint as soon as a program finishes, then exported once at the end. Error, incomplete, stale, and old-schema rows are never treated as completed, so an interrupted run retries them.

### Etiquette

The scraper is deliberately polite: one request every 0.7 s per host by default, jittered exponential backoff on 429/5xx, adaptive per-host slowdown on 429/503, `Retry-After` support (seconds or HTTP date), and no concurrency. Keep `min_interval` at or above the default, and check Immunefi's terms before scraping at scale or republishing data.

## Tests

```bash
python -m unittest discover -s immunefi/tests -t .
```

The suite is fully offline: real flight-payload fixtures for rows that previously swallowed following rows, URL/address/chain parsing, record normalisation, exports, checkpoint validation, HTTP retry/`Retry-After` behaviour, and end-to-end resume against a local HTTP server.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `ModuleNotFoundError: immunefi` | Run from the repository root, or `sys.path.insert(0, "/path/to/repo")` |
| `Parquet export needs pandas and pyarrow` | `pip install pandas pyarrow`, or use `export_format="json"` |
| `PlaywrightUnavailable` in a doc record | Expected when Playwright is not installed; the record keeps `status="error"` and the rest of the scrape continues |
| Some `docs` entries have `status="empty"` | The linked site blocked the request or needs JavaScript; retry later or read the URL directly |
| A program record has `status="error"` | That single program failed; the error message is in `record["error"]`, other programs are unaffected |
