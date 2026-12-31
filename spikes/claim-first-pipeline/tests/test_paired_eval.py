import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paired_eval as pe
from fake_http import no_network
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
        judge = Mock(side_effect=[tool("search_page", url=self.url), {"content":json.dumps({"details":[{"words":"x","page_says":"x"}],"supported":verdict})}])
        with no_network():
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
            pe.score([row], ["show"], [None], "alone", relevant=[True])
        self.assertEqual(pe.score([row], ["show"], [False], "alone", relevant=[True])["unsupported"], 1)
        self.assertEqual(pe.score([row], ["show"], [True], "verified", relevant=[True])["recall"], 0)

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

    def test_supported_but_irrelevant_claim_does_not_count(self):
        row, _ = self.run_pair(self.finding, True)
        row.update(research_cost=.007, verifier_cost=.002)
        report = pe.score([row], ["show"], [True], "verified", relevant=[False])
        self.assertEqual(report["correct"],0)
        self.assertEqual(report["irrelevant"],1)
        self.assertAlmostEqual(report["cost_usd"],.009)
        self.assertEqual(pe.score([row], ["show"], [True], "alone", relevant=[False])["cost_usd"],.007)
        row["verifier_cost"] = None
        self.assertIsNone(pe.score([row], ["show"], [True], "verified", relevant=[True])["cost_usd"])

    def test_blind_grading_binds_to_draft_input_and_evidence(self):
        row, _ = self.run_pair(self.finding, False)
        row["input_id"] = pe.fingerprint(self.record.stage1_input.model_dump())
        row["evidence_id"] = pe.fingerprint(self.pages)
        grades = pe.grade_sheet({self.record.id:row}, [self.record],
                                {self.record.stage1_input.handle:self.pages})
        self.assertNotIn("verified", grades[self.record.id])
        self.assertNotIn("expected_action",str(grades))
        self.assertNotIn("transcript",str(grades))
        self.assertIsNone(grades[self.record.id]["supported"])
        grades[self.record.id].update(supported=True, relevant=True)
        with self.assertRaises(ValueError):
            pe.report({self.record.id:row}, [self.record], grades, {self.record.stage1_input.handle:self.pages})
        self.record.ground_truth.human_reviewed = True
        report = pe.report({self.record.id:row}, [self.record], grades, {self.record.stage1_input.handle:self.pages})
        self.assertEqual(report["verified"]["shown"],0)
        row["draft"]["badge"]="Changed draft"
        with self.assertRaises(ValueError):
            pe.report({self.record.id:row}, [self.record], grades, {self.record.stage1_input.handle:self.pages})

    def test_paired_changes_separate_rejections_from_failed_verification(self):
        rows = {str(i):dict(alone='show',verified=status) for i,status in
                enumerate(['silent','show','error','silent','silent','invalid','unverified_source'])}
        grades = {k:dict(supported=k not in ('0','1','2'), relevant=k!='3') for k in rows}
        delta = pe.verifier_effect(rows, grades)
        self.assertEqual(delta['unsupported']['rejected'], 1)
        self.assertEqual(delta['unsupported']['approved'], 1)
        self.assertEqual(delta['unsupported']['error'], 1)
        self.assertEqual(delta['irrelevant']['rejected'], 1)
        self.assertEqual(delta['useful']['rejected'], 1)
        self.assertEqual(delta['useful']['invalid'], 1)
        self.assertEqual(delta['useful']['unverified_source'], 1)

    def test_flag_label_conflict_before_scoring(self):
        with self.assertRaisesRegex(ValueError, "conflict"):
            pe.score([dict(alone="show", verified="silent", research_ms=1, verify_ms=1)],
                     ["silent"], [True], "alone", relevant=[True])

    def test_research_failure_reused_across_verifiers(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            ask = Mock(side_effect=TimeoutError)
            for verifier in ['one','two']:
                row = pe.cached_pair(Path(tmp),self.record.stage1_input,self.pages,'researcher',
                                     verifier,ask,Mock(),[{}],[])
                self.assertEqual(row['alone'],'error')
                self.assertIsNone(row['research_cost'])
            self.assertEqual(ask.call_count, 1)

    def test_impossible_pair_and_negative_cost_rejected(self):
        for alone, verified in [('silent','show'), ('unknown','silent'),('show','unknown')]:
            with self.assertRaises(ValueError):
                pe.score([dict(alone=alone,verified=verified,research_ms=1,verify_ms=1)],
                         ['show'],[True],'verified',relevant=[True])
        self.assertIsNone(pe.cost([{'cost':-1}]))
        self.assertIsNone(pe.cost([{'cost':float('nan')}]))

    def test_blind_page_escapes_source_and_omits_result(self):
        draft = dict(self.finding, takeaway='Example </script><script>alert(1)</script>')
        page = pe.render_grades({'example':dict(handle='demo', claim='Example', draft=draft,
                   evidence=self.pages, supported=None, relevant=None)})
        self.assertNotIn(draft['takeaway'],page)
        self.assertNotIn('expected_action', page)
        self.assertIn('Example founder',page)
        self.assertIn('Export grades',page)
