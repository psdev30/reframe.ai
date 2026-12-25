import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paired_eval as pe
from real_clips_dataset import load_split


def tool(name, **args):
    return {"tool_calls": [{"id": "1", "function": {"name": name, "arguments": json.dumps(args)}}]}


class PairedTests(unittest.TestCase):
    def setUp(self):
        self.record = next(r for r in load_split("dev") if r.stage1_input.should_investigate)
        self.url = "https://example.org/about"
        self.pages = {self.url: "Example was founded by Nia."}
        self.finding = dict(level=3, badge="Example founder", takeaway="Nia started Example.",
                            receipts=[{"url": self.url}])

    def run_pair(self, finding, verdict):
        ask = Mock(side_effect=[tool("web_search", query="owner"), tool("submit_finding", **finding)])
        judge = Mock(side_effect=[tool("fetch_url", url=self.url), {"content":json.dumps({"supported":verdict})}])
        with patch("llm.urllib.request.urlopen", side_effect=AssertionError):
            row = pe.pair(self.record.stage1_input, self.pages, ask, judge)
        self.assertEqual(ask.call_count, 2)
        self.assertNotIn(self.record.clip.transcript, str(ask.call_args))
        self.assertNotIn("ground_truth", str(ask.call_args))
        if judge.called:
            question = json.loads(judge.call_args.args[0][1]["content"])
            self.assertEqual(question["badge"], finding["badge"])
            self.assertNotIn("claim_query", question)
        return row, judge.call_count

    def test_shared_draft(self):
        approved, calls = self.run_pair(self.finding, True)
        self.assertEqual(calls, 2)
        self.assertEqual((approved["alone"], approved["verified"]), ("show","show"))
        rejected, _ = self.run_pair(self.finding, False)
        self.assertEqual((rejected["alone"], rejected["verified"]), ("show","silent"))

    def test_silent_or_incomplete_skips_verifier(self):
        for draft, expected in [({"level":0},"silent"), ({"level":2,"badge":"Example founder"},"invalid")]:
            row, calls = self.run_pair(draft, True)
            self.assertEqual(calls, 0)
            self.assertEqual(row["alone"], expected)
            self.assertEqual(row["verified"], expected)

    def test_errors_are_separate(self):
        row = pe.pair(self.record.stage1_input, self.pages, Mock(side_effect=TimeoutError), Mock())
        self.assertEqual(row["alone"], "error")
        self.assertEqual(row["verified"], "error")
        row, _ = self.run_pair(self.finding, "yes")
        self.assertEqual(row["verified"], "invalid")

    def test_unknown_source_fails_closed(self):
        row, _ = self.run_pair(dict(self.finding, receipts=[dict(url="https://unknown.example")]),True)
        self.assertNotEqual(row["verified"],"show")

    def test_scoring_requires_independent_draft_judgment(self):
        row, _ = self.run_pair(self.finding, False)
        with self.assertRaises(ValueError):
            pe.score([row], ["show"], [None], "alone")
        self.assertEqual(pe.score([row], ["show"], [False], "alone")["unsupported"], 1)
        self.assertEqual(pe.score([row], ["show"], [True], "verified")["recall"], 0)

    def test_frozen_batch(self):
        import tempfile
        triage = self.record.stage1_input
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            ask = Mock(side_effect=[tool("web_search", query="owner"), tool("submit_finding", **self.finding)])
            judge = Mock(side_effect=[{"content": '{"supported":false}'}])
            first = pe.cached_pair(path,triage,self.pages,"r","v",ask,judge)
            again = pe.cached_pair(path,triage,self.pages,"r","v",ask,judge)
            self.assertEqual(first,again)
            other = pe.cached_pair(path,triage,self.pages,"r","v2",ask,Mock(return_value={"content":'{"supported":false}'}))
            self.assertEqual(first["draft"],other["draft"])
            self.assertEqual(first["research_ms"],other["research_ms"])
            self.assertEqual(ask.call_count,2)
            self.assertEqual(judge.call_count,1)
            pe.cached_pair(path,triage,{self.url:"Updated evidence"},"r","v",Mock(side_effect=TimeoutError),judge)
            self.assertEqual(len(list(path.glob("pair-*.json"))),3)

    def test_snapshot_coverage(self):
        manifest = pe.manifest()
        self.assertEqual(set(manifest), {r.stage1_input.handle for r in load_split("dev")
                                         if r.stage1_input.should_investigate})
        with self.assertRaises(ValueError):
            pe.freeze({"example":["https://example.org"]}, lambda url: {"ok":False})
