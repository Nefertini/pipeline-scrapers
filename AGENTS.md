# Repository notes

## Layout

- `immunefi/` — importable scraper package for immunefi.com (CLI: `python -m immunefi`).
- `historical_hacks/` — shallow/blobless cached corpus exporter for historical
  DeFi exploit PoCs (CLI: `python3 -m historical_hacks`). Parses Foundry fork
  calls and standalone Solidity packs into `historical_bounties.json` +
  `historical_manifest.json` for `neural-evm-hunter`.

## Commands

```bash
pip install -r immunefi/requirements.txt
python -m unittest                                   # all offline tests
python -m unittest discover -s historical_hacks/tests -t .  # corpus parser only
python -m immunefi --limit 3 --save-dir data/immunefi  # live scrape
python3 -m ruff check .                              # bug-catching rules in ruff.toml
python3 -m pyright                                   # standard mode, 0 errors
```

Scraped output goes to `data/` (gitignored).

## Key implementation facts

- immunefi.com is a Next.js App Router site: `/public-api/*` and `/_next/data/*` return 404.
  Program data lives in the RSC flight payload embedded in the HTML
  (`self.__next_f.push([1, "<row>"])` chunks), parsed by `immunefi/rsc.py`.
- Program detail pages are `/bug-bounty/{slug}/scope/` and `/bug-bounty/{slug}/information/`
  (trailing slash required; the scope page has assets, the information page has prose).
- Flight rows are `<hex id>:<value>`, text rows are `T<hex length>,<text>`; the declared
  length is a hint and can overshoot, so `_text_row_end` validates candidate boundaries.
- Playwright is an optional fallback only; never make it required for a normal scrape.
- Historical PoCs are parsed as text, never executed. Fork block expressions
  resolve constants and reject values above 1e9 so a 32-byte transaction hash is
  reported as `tx_hash_only` instead of becoming a fake block number.
- `--sample N --seed S` sorts the corpus by `(chain, fork block, slug, address)`
  before `random.Random(S).sample`, so repeated runs select the same records.
