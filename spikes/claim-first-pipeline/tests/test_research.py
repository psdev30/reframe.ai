"""Offline unit tests for the researcher tool-calling loop in research.py."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import research  # noqa: E402

PAGE_URL = "https://en.wikipedia.org/wiki/Jo_Doe"


def _call(name: str, arguments: str, call_id: str = "c1") -> dict[str, Any]:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


def _says(content: str, *calls: dict[str, Any]) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = list(calls)
    return msg


def _finding(**overrides: Any) -> str:
    base: dict[str, Any] = {
        "level": 3,
        "organization": "Acme Labs",
        "badge": "Acme Labs co-founder",
        "takeaway": "Jo Doe co-founded Acme Labs in 2021.",
        "tie_category": "ownership_equity",
        "gate2_relevant": True,
        "identity_resolved": True,
        "receipts": [{"title": "Wikipedia", "url": PAGE_URL}],
    }
    base.update(overrides)
    return json.dumps(base)


class TestResearchLoop(unittest.TestCase):
    def _run(self, replies: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, str], list[str], list[list[dict[str, Any]]]]:
        queue = list(replies)
        searched: list[str] = []
        seen_msgs: list[list[dict[str, Any]]] = []

        def ask(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen_msgs.append(json.loads(json.dumps(messages)))
            return queue.pop(0)

        def search(query: str) -> list[dict[str, str]]:
            searched.append(query)
            return [{"title": "Jo Doe", "url": PAGE_URL, "text": "Jo Doe co-founded Acme Labs in 2021."}]

        finding, pages = research.run_research(ask, search, "sys", "user")
        return finding, pages, searched, seen_msgs

    def test_model_chooses_search_and_reads_results(self) -> None:
        search_msg = _says("", _call("web_search", '{"query": "Jo Doe founder"}'))
        finding, pages, searched, seen = self._run([search_msg, _says("", _call("submit_finding", _finding(), "c2"))])
        self.assertEqual(searched, ["Jo Doe founder"])
        self.assertEqual(finding["badge"], "Acme Labs co-founder")
        self.assertIn(PAGE_URL, pages)
        self.assertEqual(seen[1][-1]["role"], "tool")
        self.assertIn("Acme Labs", seen[1][-1]["content"])

    def test_answer_before_searching_is_sent_back(self) -> None:
        early = _says("", _call("submit_finding", _finding(level=0, badge=None, receipts=[])))
        search_msg = _says("", _call("web_search", '{"query": "Jo Doe"}', "c2"))
        submit = _says("", _call("submit_finding", _finding(), "c3"))
        finding, _, _, seen = self._run([early, search_msg, submit])
        self.assertIn("Search first", seen[1][-1]["content"])
        self.assertEqual(finding["level"], 3)

    def test_wrong_tool_name_is_corrected(self) -> None:
        bad = _says("", _call("open", '{"id": 0}'))
        search_msg = _says("", _call("web_search", '{"query": "Jo Doe"}', "c2"))
        submit = _says("", _call("submit_finding", _finding(), "c3"))
        finding, _, _, seen = self._run([bad, search_msg, submit])
        self.assertIn("no tool called open", seen[1][-1]["content"])
        self.assertEqual(finding["level"], 3)

    def test_answer_sent_to_made_up_tool_or_text_still_counts(self) -> None:
        search_msg = _says("", _call("web_search", '{"query": "Jo Doe"}'))
        for last in (
            _says("", _call("json", _finding(), "c2")),
            _says("```json\n" + _finding() + "\n```"),
        ):
            finding, _, _, _ = self._run([search_msg, last])
            self.assertEqual(finding["level"], 3)

    def test_searching_stops_at_max_searches(self) -> None:
        searches = [_says("", _call("web_search", json.dumps({"query": f"q{i}"}), f"s{i}")) for i in range(4)]
        submit = _says("", _call("submit_finding", _finding(), "done"))
        _, _, searched, seen = self._run(searches + [submit])
        self.assertEqual(len(searched), research.MAX_SEARCHES)
        self.assertIn("No searches left", seen[-1][-1]["content"])

    def test_model_that_never_submits_raises(self) -> None:
        search_msg = _says("", _call("web_search", '{"query": "Jo Doe"}'))
        with self.assertRaises(ValueError):
            self._run([search_msg] * 10)

    def test_clean_badge_and_same_page_key(self) -> None:
        for empty in (None, "", "null", "N/A", "unknown", "No badge", "\u200b"):
            self.assertIsNone(research.clean_badge(empty))
        self.assertEqual(research.clean_badge("  Acme   Labs  founder "), "Acme Labs founder")
        self.assertEqual(
            research._same_page_key("https://www.Example.org/Path/"),
            research._same_page_key("https://example.org/Path"),
        )

    def test_with_badge_asks_once_for_missing_or_long_badge(self) -> None:
        search_msg = _says("", _call("web_search", '{"query": "Jo Doe"}'))
        bad = _says("", _call("submit_finding", _finding(badge="A co-founder of Acme Labs"), "c2"))
        fixed = _says("", _call("submit_finding", _finding(badge="Acme Labs co-founder"), "c3"))
        finding, _, _, seen = self._run([search_msg, bad, fixed])
        self.assertEqual(finding["badge"], "Acme Labs co-founder")
        self.assertIn("2 to 4 words", seen[-1][-1]["content"])

    def test_with_badge_ignores_different_org_on_retry(self) -> None:
        search_msg = _says("", _call("web_search", '{"query": "Jo Doe"}'))
        bad = _says("", _call("submit_finding", _finding(badge=None, organization="Acme Labs"), "c2"))
        wrong_org = _says("", _call("submit_finding", _finding(badge="Other Co CEO", organization="Other Co"), "c3"))
        finding, _, _, _ = self._run([search_msg, bad, wrong_org])
        self.assertIsNone(finding["badge"])

    def test_lookup_registry_tool_and_cap(self) -> None:
        reg_calls: list[dict[str, Any]] = []

        def fake_reg(args: dict[str, Any]) -> dict[str, Any]:
            reg_calls.append(args)
            if args.get("source") == "bad":
                raise ValueError("Invalid registry source: bad")
            return {"source": args.get("source"), "status": "hit", "data": {"ok": True}}

        queue = [
            _says("", _call("lookup_registry", '{"source": "wikidata"}', "r1")),
            _says("", _call("lookup_registry", '{"source": "senate_lda", "name": "Acme"}', "r2")),
            _says("", _call("lookup_registry", '{"source": "bad"}', "r3")),
            _says("", _call("lookup_registry", '{"source": "fara", "name": "Acme"}', "r4")),
            _says("", _call("submit_finding", _finding(), "done")),
        ]
        seen: list[list[dict[str, Any]]] = []

        def ask(msgs: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            seen.append(json.loads(json.dumps(msgs)))
            self.assertEqual([t["function"]["name"] for t in tools], ["web_search", "lookup_registry", "submit_finding"])
            return queue.pop(0)

        finding, _ = research.run_research(
            ask,
            lambda q: [],
            "sys",
            "user",
            lookup_registry=fake_reg,
        )
        self.assertEqual(finding["level"], 3)
        self.assertEqual(len(reg_calls), research.MAX_REGISTRY_CALLS)
        self.assertIn("Invalid registry source", seen[3][-1]["content"])
        self.assertIn("No registry lookups left", seen[4][-1]["content"])


if __name__ == "__main__":
    unittest.main()
