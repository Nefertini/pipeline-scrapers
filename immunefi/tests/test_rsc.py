"""Offline tests for the React Server Components flight parser."""

from __future__ import annotations

import json
import tracemalloc
import unittest
from pathlib import Path

from immunefi import rsc


def make_html(payload: str, chunks: int = 1) -> str:
    """Wrap a flight payload the way Next.js embeds it in HTML."""
    size = max(1, -(-len(payload) // chunks))
    parts = [payload[i : i + size] for i in range(0, len(payload), size)] or [""]
    scripts = "".join(
        f"<script>self.__next_f.push([1,{json.dumps(part)}])</script>" for part in parts
    )
    return f"<html><body>{scripts}</body></html>"


class CollectPayloadTests(unittest.TestCase):
    def test_concatenates_chunks(self):
        html = make_html('1:["a"]\n2:["b"]', chunks=2)
        self.assertEqual(rsc.collect_flight_payload(html), '1:["a"]\n2:["b"]')

    def test_ignores_non_string_chunks(self):
        html = '<script>self.__next_f.push([0])</script><script>self.__next_f.push([1,"1:null"])</script>'
        self.assertEqual(rsc.collect_flight_payload(html), "1:null")

    def test_missing_payload_returns_empty_string(self):
        self.assertEqual(rsc.collect_flight_payload("<html></html>"), "")


class ParseFlightTests(unittest.TestCase):
    def test_json_rows_and_text_references(self):
        overview = "A long overview\nwith a second line."
        payload = "\n".join(
            [
                '1:{"slug":"demo","programOverview":"$2"}',
                f"2:T{len(overview):x},{overview}",
                '3:["$","div",null,{"value":1}]',
            ]
        )
        rows = rsc.parse_flight(payload)
        self.assertEqual(rows["2"], overview)
        self.assertEqual(rsc.resolve(rows["1"], rows)["programOverview"], overview)
        self.assertEqual(rows["3"][3], {"value": 1})

    def test_text_length_overshoot_is_repaired(self):
        text = "Body text that ends here."
        payload = "\n".join(
            [
                f"2:T{len(text) + 6:x},{text}",
                '3:["tail"]',
            ]
        )
        rows = rsc.parse_flight(payload)
        self.assertEqual(rows["2"], text)
        self.assertEqual(rows["3"], ["tail"])

    def test_false_row_headers_inside_text_are_ignored(self):
        text = "Swap at a 1:1 ratio with the USD."
        payload = "\n".join([f"2:T{len(text):x},{text}", '3:["tail"]'])
        rows = rsc.parse_flight(payload)
        self.assertEqual(rows["2"], text)
        self.assertEqual(rows["3"], ["tail"])

    def test_text_length_overshoot_before_module_row_is_repaired(self):
        # A text row's declared length can overshoot into the next row.  That
        # row may be an uppercase-tag module reference (``3:I[...]``), which the
        # boundary scan must still recognise.
        text = "Body text that ends here."
        payload = "\n".join(
            [
                f"2:T{len(text) + 4:x},{text}",
                '3:I[1234,["chunk"],"abc"]',
                '4:["tail"]',
            ]
        )
        rows = rsc.parse_flight(payload)
        self.assertEqual(rows["2"], text)
        self.assertEqual(rows["3"], [1234, ["chunk"], "abc"])
        self.assertEqual(rows["4"], ["tail"])

    def test_undefined_reference_becomes_none(self):
        rows = rsc.parse_flight('1:{"value":"$undefined"}')
        self.assertIsNone(rsc.resolve(rows["1"], rows)["value"])


class ExtractTests(unittest.TestCase):
    def setUp(self):
        bounty = {
            "contentfulId": "abc",
            "slug": "demo",
            "project": "Demo",
            "maxBounty": 1234,
            "assets": [{"id": "a1", "url": "https://github.com/demo/repo", "type": "smart_contract"}],
            "rewards": [{"severity": "critical", "maxReward": 1234}],
        }
        index = {"bounties": [{"slug": "demo", "project": "Demo", "pausedAt": None}]}
        self.html = make_html(
            "\n".join(
                [
                    f'1:["$","main",null,{{"bounties":{json.dumps(index["bounties"])}}}]',
                    f'2:["$","main",null,{{"bounty":{json.dumps(bounty)}}}]',
                ]
            )
        )

    def test_extract_bounty_index(self):
        bounties = rsc.extract_bounty_index(self.html)
        self.assertEqual([item["slug"] for item in bounties], ["demo"])

    def test_extract_program(self):
        program = rsc.extract_program(self.html)
        self.assertIsNotNone(program)
        assert program is not None
        self.assertEqual(program["slug"], "demo")
        self.assertEqual(len(program["assets"]), 1)

    def test_extract_program_missing(self):
        self.assertIsNone(rsc.extract_program(make_html('1:["nope"]')))

    def test_shared_reference_is_resolved_once(self):
        """A page may point many entries at one row; that must not cost N copies."""
        row = {f"k{index}": index for index in range(2000)}
        payload = "\n".join(
            [
                f"1:{json.dumps(row)}",
                f'2:{json.dumps({"bounties": ["$1"] * 500})}',
            ]
        )
        html = make_html(payload)
        size = len(html.encode("utf-8"))

        tracemalloc.start()
        try:
            bounties = rsc.extract_bounty_index(html)
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

        self.assertEqual(len(bounties), 500)
        self.assertEqual(bounties[0]["k1999"], 1999)
        self.assertLess(peak, 20 * size, f"{size} byte page expanded to {peak} bytes")

    def test_self_referential_row_terminates(self):
        rows = {"1": {"self": "$1"}}
        # One level of expansion, then the in-progress row resolves to None.
        self.assertEqual(rsc.resolve(rows["1"], rows)["self"], {"self": None})

    def test_extract_program_prefers_richest_candidate(self):
        empty = {"contentfulId": "empty", "slug": "demo", "project": "Demo", "assets": []}
        rich = {
            "contentfulId": "rich",
            "slug": "demo",
            "project": "Demo",
            "assets": [{"id": "a1"}, {"id": "a2"}],
            "rewards": [{"severity": "critical", "maxReward": 10}],
        }
        html = make_html(
            "\n".join(
                [
                    f'1:["$","main",null,{{"bounty":{json.dumps(empty)}}}]',
                    f'2:["$","main",null,{{"bounty":{json.dumps(rich)}}}]',
                ]
            )
        )
        program = rsc.extract_program(html)
        self.assertIsNotNone(program)
        assert program is not None
        self.assertEqual(program["contentfulId"], "rich")

    def test_extract_program_prefers_candidate_with_more_prose_on_tie(self):
        empty = {"contentfulId": "empty", "slug": "demo", "project": "Demo", "assets": []}
        prose = {
            "contentfulId": "prose",
            "slug": "demo",
            "project": "Demo",
            "assets": [],
            "programOverview": "A full overview",
        }
        html = make_html(
            "\n".join(
                [
                    f'1:["$","main",null,{{"bounty":{json.dumps(empty)}}}]',
                    f'2:["$","main",null,{{"bounty":{json.dumps(prose)}}}]',
                ]
            )
        )
        program = rsc.extract_program(html)
        self.assertIsNotNone(program)
        assert program is not None
        self.assertEqual(program["contentfulId"], "prose")

    def test_extract_bounty_index_prefers_largest_list(self):
        html = make_html(
            "\n".join(
                [
                    '1:["$","main",null,{"bounties":[{"slug":"one"}]}]',
                    '2:["$","main",null,{"bounties":[{"slug":"one"},{"slug":"two"}]}]',
                ]
            )
        )
        self.assertEqual([item["slug"] for item in rsc.extract_bounty_index(html)], ["one", "two"])


class RealPayloadRegressionTests(unittest.TestCase):
    """Saved snippets from live pages that used to lose rows or whole programs."""

    FIXTURES = Path(__file__).parent / "fixtures"

    def _html(self, name: str) -> str:
        return make_html((self.FIXTURES / f"{name}_scope_flight_snippet.txt").read_text())

    def test_sei_rows_are_not_swallowed(self):
        payload = (self.FIXTURES / "sei_scope_flight_snippet.txt").read_text()
        rows = rsc.parse_flight(payload)
        self.assertEqual(len(rows["63"]), 3234)
        self.assertTrue(rows["64"].startswith("Rewards are distributed"))
        program = rsc.extract_program(self._html("sei"))
        self.assertIsNotNone(program)
        assert program is not None
        self.assertEqual(program["slug"], "sei")
        self.assertEqual(len(program["assets"]), 4)

    def test_ssvnetwork_rows_are_not_swallowed(self):
        payload = (self.FIXTURES / "ssvnetwork_scope_flight_snippet.txt").read_text()
        rows = rsc.parse_flight(payload)
        self.assertEqual(len(rows["6a"]), 2166)
        program = rsc.extract_program(self._html("ssvnetwork"))
        self.assertIsNotNone(program)
        assert program is not None
        self.assertEqual(program["slug"], "ssvnetwork")
        self.assertEqual(len(program["assets"]), 3)


if __name__ == "__main__":
    unittest.main()
