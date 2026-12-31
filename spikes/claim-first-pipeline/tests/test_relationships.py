import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import option_c
import research
import verifier
from schemas import Stage1TriageOutput


class Relationships(unittest.TestCase):
    def setUp(self):
        self.triage = Stage1TriageOutput(handle="example", display_name="Chris",
            should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=0,
            domain="general_claim", claim_query="Recommends Example soap")
        self.urls = ["https://example.org/person", "https://example.org/company"]
        self.draft = dict(level=2, badge="Example founder’s spouse", organization="Example",
            takeaway="Chris is married to the founder of Example.",
            identity_resolved=True, gate2_relevant=True, tie_category="personal_relationship",
            receipts=[{"url":u,"title":"Public profile"} for u in self.urls])

    def run_draft(self, urls, **edits):
        judge = Mock(return_value=verifier.VerificationResult(
            supported=True, status="approved", reason="ok", verified_urls=urls))
        result = option_c.run_option_c(self.triage, verify_fn=judge,
            run_research_fn=lambda *_: (dict(self.draft, **edits), {}))
        return result, judge

    def test_relationship_contract(self):
        props = research.FINDING_TOOL["function"]["parameters"]["properties"]
        for category in ("personal_relationship","professional_network","institutional_affiliation"):
            self.assertIn(category, props["tie_category"]["enum"])
            result, _ = self.run_draft(self.urls, tie_category=category)
            verdict = option_c.run_stage2_verdict(self.triage, run_option_c_fn=lambda *a,**k: result)
            self.assertEqual(verdict.tie_category, category)
            self.assertEqual([r.url for r in verdict.receipts], self.urls)

    def test_unresolved_or_unrelated_never_shown(self):
        for field in ("gate2_relevant","identity_resolved"):
            for value in (False, None, "true"):
                result, judge = self.run_draft(self.urls, **{field:value})
                self.assertFalse(result["shown"])
                judge.assert_not_called()

    def test_public_evidence_chain(self):
        for verified in ([], self.urls[:1], [self.urls[0],"https://example.org/unrelated"]):
            self.assertFalse(self.run_draft(verified)[0]["shown"])
        self.assertTrue(self.run_draft(self.urls[:1], receipts=self.draft["receipts"][:1])[0]["shown"])

    def test_no_uncited_page_can_supply_the_missing_link(self):
        url = "https://example.org/other"
        ask = Mock(side_effect=[{"tool_calls":[{"id":"1","function":{"name":"search_page",
            "arguments":json.dumps({"url":url})}}]}, {"content":'{"details": [{"words": "x", "page_says": "x"}], "supported":true}'}])
        fetch = Mock(return_value={"ok":True,"url":url,"text":"irrelevant"})
        result = verifier.verify_finding(creator_name="Chris",handle="example",
            badge=self.draft["badge"],takeaway=self.draft["takeaway"],
            cited_urls=self.urls,ask=ask,fetcher=fetch)
        self.assertNotIn(url, [call.args[0] for call in fetch.call_args_list])
        self.assertNotIn(url, result.verified_urls)

    def test_two_distinct_records_on_one_site(self):
        urls = ["https://example.org/bio?id=11", "https://example.org/bio?id=12"]
        ask = Mock(side_effect=[{"tool_calls":[dict(id=str(i),function=dict(name="search_page",
            arguments=json.dumps(dict(url=url)))) for i,url in enumerate(urls)]},
            {"content":json.dumps(dict(details=[dict(words="x",page_says="x")],supported=True,verified_urls=urls))}])
        fetch = Mock(side_effect=lambda u:dict(ok=True,url=u,text="Source " + u))
        result = verifier.verify_finding(creator_name="Chris",handle="example",
            badge=self.draft["badge"],takeaway=self.draft["takeaway"],
            cited_urls=urls,ask=ask,fetcher=fetch)
        self.assertEqual(fetch.call_count,2)
        self.assertEqual(result.verified_urls,urls)

    def test_verifier_challenges(self):
        from compare_verifiers import CASES
        relationships = [c for c in CASES if c.get("group") == "relationships"]
        self.assertGreaterEqual(len(relationships),8)
        self.assertEqual({True,False},{c["expected"] for c in relationships})

    def test_review_pool_covers_new_relationships(self):
        pool = Path(__file__).resolve().parents[1] / "datasets"
        items = json.loads((pool/"public_proposals.json").read_text())
        categories = {x.get("category") for x in items}
        self.assertTrue({"personal_relationship","professional_network",
                         "institutional_affiliation"} <= categories)
        people = {x["video_id"]:x["creator"] for x in json.loads((pool/"public_candidates.json").read_text())}
        for person in ("leilahormozi","rachelcruze"):
            labels = {bool(x.get("tie")) for x in items if people[x["video_id"]] == person}
            self.assertEqual(labels,{True,False})

    def test_paired_relationship_challenge(self):
        import paired_eval
        cases, pages = paired_eval.relationship_cases()
        self.assertEqual(len(cases), 10)
        for _,triage,expected in cases:
            self.assertIn(triage.handle,pages)
            self.assertNotIn("expected",triage.model_dump())
            self.assertIn(expected, ("show","silent"))
        self.assertEqual(cases[0][1].handle, cases[1][1].handle)
        self.assertNotEqual(cases[0][2], cases[1][2])
