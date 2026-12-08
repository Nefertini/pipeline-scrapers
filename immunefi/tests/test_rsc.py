"""Offline tests for the React Server Components flight parser."""

from __future__ import annotations

import json
import unittest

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


if __name__ == "__main__":
    unittest.main()
