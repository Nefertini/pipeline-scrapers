"""Offline tests for exports and checkpointing."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from immunefi import exporters

RECORDS = [
    {
        "project": "Demo",
        "slug": "demo",
        "max_bounty": 1000,
        "assets": [{"url": "https://github.com/demo/repo"}],
        "tags": {"language": ["Solidity"]},
        "docs": [],
    },
    {
        "project": "Second",
        "slug": "second",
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
        self.assertEqual(columns[:3], ["project", "slug", "max_bounty"])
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
            import pandas as pd  # noqa: F401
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
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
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
            self.assertEqual(reloaded.get("demo")["project"], "Demo")

    def test_ignores_corrupt_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checkpoint.jsonl"
            path.write_text('{"slug": "demo"}\nnot json\n', encoding="utf-8")
            checkpoint = exporters.Checkpoint(path)
            self.assertEqual(checkpoint.completed, {"demo"})


if __name__ == "__main__":
    unittest.main()
