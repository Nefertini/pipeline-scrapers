"""Offline tests for exports and checkpointing."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from immunefi import config, exporters

NOW = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

RECORDS = [
    {
        "schema_version": config.SCHEMA_VERSION,
        "project": "Demo",
        "slug": "demo",
        "status": "active",
        "scraped_at": NOW,
        "max_bounty": 1000,
        "assets": [{"url": "https://github.com/demo/repo"}],
        "tags": {"language": ["Solidity"]},
        "docs": [],
    },
    {
        "schema_version": config.SCHEMA_VERSION,
        "project": "Second",
        "slug": "second",
        "status": "active",
        "scraped_at": NOW,
        "max_bounty": 2000,
        "extra_field": "only here",
    },
]


class TableTests(unittest.TestCase):
    def test_nested_values_become_json_strings(self):
        rows = exporters.to_table(RECORDS)
        self.assertEqual(rows[0]["assets"], '[{"url": "https://github.com/demo/repo"}]')
        self.assertIsInstance(rows[0]["tags"], str)
        self.assertEqual(rows[0]["max_bounty"], 1000)

    def test_columns_cover_union_of_keys(self):
        rows = exporters.to_table(RECORDS)
        columns = exporters._columns(rows)
        self.assertEqual(columns[:3], ["project", "slug", "status"])
        self.assertIn("extra_field", columns)


class ExportTests(unittest.TestCase):
    def test_json_export_keeps_nested_structures(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = exporters.export_records(RECORDS, Path(tmp), "json")
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data[0]["assets"][0]["url"], "https://github.com/demo/repo")

    def test_csv_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = exporters.export_records(RECORDS, Path(tmp), "csv")
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertIn("project", lines[0])
            self.assertIn("Demo", lines[1])

    def test_parquet_export(self):
        try:
            import pandas as pd
            import pyarrow  # noqa: F401
        except ImportError:
            self.skipTest("pandas/pyarrow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            path = exporters.export_records(RECORDS, Path(tmp), "parquet")
            import pandas as pd

            frame = pd.read_parquet(path)
            self.assertEqual(len(frame), 2)
            self.assertIn("assets", frame.columns)

    def test_unknown_format_raises(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            exporters.export_records(RECORDS, Path(tmp), "xml")

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = exporters.write_manifest(Path(tmp), {"programs": 2})
            self.assertEqual(json.loads(path.read_text())["programs"], 2)


class CheckpointTests(unittest.TestCase):
    def test_append_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.jsonl"
            checkpoint = exporters.Checkpoint(path)
            self.assertEqual(checkpoint.completed, set())
            checkpoint.add(RECORDS[0])
            self.assertEqual(checkpoint.completed, {"demo"})

            reloaded = exporters.Checkpoint(path)
            self.assertEqual(reloaded.completed, {"demo"})
            self.assertEqual((reloaded.get("demo") or {})["project"], "Demo")

    def test_ignores_corrupt_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.jsonl"
            path.write_text(
                json.dumps(RECORDS[0]) + "\nnot json\n",
                encoding="utf-8",
            )
            checkpoint = exporters.Checkpoint(path)
            self.assertEqual(checkpoint.completed, {"demo"})

    def test_ignores_error_incomplete_and_stale_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.jsonl"
            rows = [
                RECORDS[0],
                {
                    "schema_version": config.SCHEMA_VERSION,
                    "project": "Error",
                    "slug": "error",
                    "status": "error",
                    "error": "boom",
                },
                {"schema_version": config.SCHEMA_VERSION, "slug": "no-project", "status": "active"},
                {"schema_version": config.SCHEMA_VERSION, "project": "No Status", "slug": "no-status"},
                {
                    "schema_version": config.SCHEMA_VERSION,
                    "project": "Stale",
                    "slug": "stale",
                    "status": "active",
                    "scraped_at": "2020-01-01T00:00:00+00:00",
                },
            ]
            path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
            checkpoint = exporters.Checkpoint(path, max_age_seconds=3600)
            self.assertEqual(checkpoint.completed, {"demo"})

    def test_ignores_old_schema_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.jsonl"
            old = dict(RECORDS[0])
            old.pop("schema_version")
            path.write_text(json.dumps(old) + "\n", encoding="utf-8")
            checkpoint = exporters.Checkpoint(path)
            self.assertEqual(checkpoint.completed, set())

    def test_add_does_not_checkpoint_error_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.jsonl"
            checkpoint = exporters.Checkpoint(path)
            checkpoint.add(
                {
                    "schema_version": config.SCHEMA_VERSION,
                    "project": "Broken",
                    "slug": "broken",
                    "status": "error",
                    "error": "boom",
                }
            )
            self.assertEqual(checkpoint.completed, set())
            self.assertFalse(path.exists())

    def test_ignores_valid_json_non_object_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.jsonl"
            path.write_text(
                json.dumps(RECORDS[0]) + "\n[1, 2, 3]\n\"scalar\"\n",
                encoding="utf-8",
            )
            checkpoint = exporters.Checkpoint(path)
            self.assertEqual(checkpoint.completed, {"demo"})


if __name__ == "__main__":
    unittest.main()
