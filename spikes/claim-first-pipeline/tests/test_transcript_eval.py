"""The transcript test must be fair, stay on dev clips and keep the transcript away from the verifier and searches."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import llm
import transcript_eval as te
from real_clips_dataset import load_split

PAGE = {"title": "Study", "url": "https://example.org/a", "text": "The study found no effect."}


def call(name, **arguments):
    return {"tool_calls": [{"id": "1", "function": {"name": name, "arguments": json.dumps(arguments)}}]}


class TranscriptEvalTest(unittest.TestCase):
    def setUp(self):
        self.record = te.pick_clips(load_split("dev"))[0]
        self.seen = []

    def look_up(self, answer, query="independent evidence"):
        def chat(provider, model, messages, tools, **_):
            self.seen.append((model, json.dumps(messages), {t["function"]["name"] for t in tools}))
            names = self.seen[-1][2]
            if "submit_verification" in names and len(messages) == 2:
                return call("search_page", url=PAGE["url"])
            if "submit_verification" in names:
                return call("submit_verification", supported=True, reason="ok", verified_urls=[PAGE["url"]])
            if len(messages) == 2:
                return call("web_search", query=query)
            if "submit_finding" in names:
                return call("submit_finding", claim="stated claim", level=0, badge=None)
            return call("submit_claim_context", claim="stated claim", decision="write_note", wrong_impression="x",
                        badge="No proof yet", takeaway="A study found no effect.", receipts=[{"url": PAGE["url"]}])

        self.searched = []
        with patch.object(te.claim_context, "badge_repeats_claim", return_value=False), \
                patch.object(llm, "chat_with_tools", chat), patch.object(llm, "has_key", lambda _: True), patch.object(
                te.verifier, "fetch_url", lambda *a, **k: {"ok": True, "url": PAGE["url"], "text": PAGE["text"], "source": "live_fetch"}):
            return te.look_up(self.record, answer, search=lambda q: self.searched.append(q) or [PAGE])

    def test_transcript_goes_to_researchers_but_never_the_verifier(self):
        spoken = " ".join(self.record.clip.transcript.split()[:4])
        row = self.look_up(None)
        for _, messages, tools in self.seen:
            self.assertEqual(spoken in messages, "submit_verification" not in tools)
        checks = [m for _, m, tools in self.seen if "submit_verification" in tools]
        self.assertTrue(checks and all("stated claim" in m for m in checks))
        self.assertEqual((row["tie"]["claim"], row["claim"]["claim"]), ("stated claim", "stated claim"))

    def test_summary_side_gets_only_what_the_app_sends(self):
        self.look_up({"domain": "general_claim", "claim_query": "short claim", "transcript_summary": "Short summary.",
                      "mentioned_entities": []})
        self.assertFalse([m for _, m, _ in self.seen if self.record.clip.transcript[:60] in m])
        self.assertEqual({model for model, _, _ in self.seen}, {te.MODEL})

    def test_copied_queries_are_not_searched(self):
        row = self.look_up(None, query=" ".join(self.record.clip.transcript.split()[:8]))
        self.assertEqual(self.searched, [])
        self.assertIn({"copied": True}, row["claim"]["searches"])

    def test_picks_dev_clips_in_a_fixed_order_with_few_per_creator(self):
        chosen = te.pick_clips(load_split("dev") + load_split("heldout"))
        self.assertEqual({r.split for r in chosen}, {"dev"})
        handles = [r.stage1_input.handle.lower() for r in chosen]
        self.assertLessEqual(max(map(handles.count, handles)), te.MAX_PER_CREATOR)
        self.assertEqual([r.id for r in chosen], [r.id for r in te.pick_clips(load_split("dev")[::-1])])

    def test_only_the_transcript_side_must_state_its_claim(self):
        tools = [te.research.FINDING_TOOL]
        self.assertEqual(te.with_claim(tools)[0]["function"]["parameters"]["required"][0], "claim")
        self.assertNotIn("claim", tools[0]["function"]["parameters"]["properties"])


if __name__ == "__main__":
    unittest.main()
