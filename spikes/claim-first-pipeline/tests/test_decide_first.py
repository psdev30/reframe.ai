"""The decide-first trial, offline: made-up model replies, no network."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import claim_context
import decide_first
import verifier
from schemas import Stage1TriageOutput

URL = "https://example.gov/a"
TRIAGE = Stage1TriageOutput(
    should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=0.0, handle="maker", display_name="",
    domain="health_pharma", claim_query="Celery cures it", caption="c", speech="s")


def _call(name: str, **arguments: Any) -> dict[str, Any]:
    return {"tool_calls": [{"id": "1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}]}


class DecideFirstTests(unittest.TestCase):
    def run_it(self, **decision: Any) -> dict[str, Any]:
        def ask(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            name = tools[0]["function"]["name"]
            if name == "list_claims":
                return _call(name, claims=[{"claim": "Celery cures it", "query": "q1"}, {"claim": "Stop your pills", "query": "q2"}])
            if name == "submit_note":
                given = json.loads(messages[1]["content"])
                self.assertEqual(given["results"][0]["text"], {"Celery cures it": "q1", "Stop your pills": "q2"}[given["claim"]])
                return _call(name, badge="No trials", takeaway=given["claim"], receipts=[{"url": URL}])
            return _call(name, **{"claims": [{"number": n, "found": "f", "result": "misleading"} for n in (1, 2)], "lead_claim": 2,
                                  "still_stands": "no", "decision": "write_note", "also_note": [1, 2, 9], **decision})

        def verify(_: Any, *, takeaway: str, **__: Any) -> verifier.VerificationResult:
            good = takeaway == "Celery cures it"
            return verifier.VerificationResult(supported=good, status="approved" if good else "rejected", reason="r", verified_urls=[URL])

        return decide_first.check(
            TRIAGE, ask, lambda query: [{"title": "t", "url": URL, "text": query}], verify, lambda *_: False)

    def test_each_chosen_claim_gets_its_own_checked_note(self) -> None:
        result = self.run_it()
        self.assertEqual([(n["claim"], n["status"]) for n in result["notes"]],
                         [("Stop your pills", "rejected"), ("Celery cures it", "approved")])
        self.assertEqual(result["first_sec"], result["notes"][1]["sec"])
        self.assertIn("write_note", claim_context.NOTES)  # Put back after the trial.

    def test_no_note_is_written_if_none_is_needed(self) -> None:
        result = self.run_it(still_stands="yes", decision="no_note_needed")
        self.assertEqual((result["draft"]["decision"], result["notes"], result["first_sec"]), ("no_note_needed", [], None))


if __name__ == "__main__":
    unittest.main()
