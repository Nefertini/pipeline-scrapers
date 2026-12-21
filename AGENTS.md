# Repository notes

## Layout

- `immunefi/` — importable scraper package for immunefi.com (CLI: `python -m immunefi`).

## Commands

```bash
pip install -r immunefi/requirements.txt
python -m unittest discover -s immunefi/tests -t .   # offline test suite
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
