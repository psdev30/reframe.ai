import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import feed_eval as f


class ReviewTests(unittest.TestCase):
    def test_capture_even_when_blocked(self):
        saved = {}
        with patch.object(
            f.stage2,
            "_research_with_backup",
            return_value=(
                {"level": 1, "receipts": []},
                {"https://example.org": "text"},
                {},
                "gemini",
            ),
        ):
            row = f.compare(f.fixture(f.CASES[0]), "web", saved)
        self.assertEqual(row["outcome"], "blocked")
        self.assertEqual(saved["pages"]["https://example.org"], "text")
        self.assertEqual(saved["draft"]["level"], 1)

    def test_review_requires_actual_passage(self):
        import review_eval as r

        for bad in ([], [-1], [1], [True], ["0"]):
            self.assertEqual(
                r.select({"supported": True, "ids": bad}, [{"text": "a"}]), []
            )
        self.assertEqual(r.select({"supported": "false", "ids": [0]}, [{}]), [])
        self.assertEqual(
            r.select({"supported": True, "ids": [0]}, [{"text": "a"}]), [{"text": "a"}]
        )

    def test_ignores_draft_evidence(self):
        import review_eval as r

        saved = dict(
            pages={
                "https://example.org": "This is a real passage from the actual web search."
            },
            titles={},
            bundle={},
            draft={"receipts": [{"url": "https://fake", "quote": "untrusted"}]},
        )
        self.assertNotIn("untrusted", str(r.passages(saved)))
        self.assertEqual(r.passages(saved)[0]["url"], "https://example.org")

    def test_matched_arms_only(self):
        import review_eval as r

        rows = [dict(case="a", arm=a) for a in f.ARMS] + [dict(case="b", arm="web")]
        self.assertEqual(len(r.paired(rows)), 3)
        with self.assertRaises(ValueError):
            r.paired(rows + [rows[0]])

    def test_control_and_positive_per_unseen_creator(self):
        import json

        import review_eval as r

        prior = {
            c["handle"]
            for name in ("dataset.json", "dataset_unseen.json")
            for c in json.loads(
                (Path(__file__).resolve().parents[1] / name).read_text()
            )
        }
        pairs = {}
        for case in r.cases():
            self.assertNotIn(case["handle"], prior)
            pairs.setdefault(case["handle"], []).append(case["expected"])
        self.assertTrue(all(v == [True, False] for v in pairs.values()))

    def test_gemma_inputs_match_but_never_enter_stage_two(self):
        import review_eval as r

        samples = r.triage_inputs()
        self.assertEqual(len(samples), 36)
        for c in samples:
            self.assertNotIn(c["text"], f.fixture(c).model_dump_json())

    def test_separate_relevance_and_proof(self):
        import review_eval as r

        checks = dict(claim=True, relevant=True, proof=True, badge=True)
        self.assertTrue(r.pass_review(checks))
        for key in checks:
            for v in (False, None, "true", 1):
                self.assertFalse(r.pass_review({**checks, key: v}))

    def test_real_cover_ids_are_unique(self):
        import cover_eval

        urls = [c["url"] for c in cover_eval.cases()]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertTrue(all("instagram.com/" in u for u in urls))

    def test_cover_output_has_no_uncited_pages_or_unpublished_draft(self):
        import cover_eval

        row = {
            "case": "natgeo-1",
            "arm": "web",
            "result": {"outcome": "silent"},
            "saved": {"pages": {"url": "private"}, "draft": {"takeaway": "discarded"}},
        }
        out = cover_eval.public_row(row)
        self.assertNotIn("saved", out)
        self.assertEqual(out["result"]["outcome"], "silent")
        self.assertEqual(out["model"], f.MODEL)

    def test_audit_independent_and_blind(self):
        import json
        import tempfile

        import review_eval as r

        case = next(r.cases())
        row = dict(
            case=case["id"],
            arm="optional",
            result=dict(
                outcome="shown",
                badge="Org founder",
                finding="An asserted role",
                evidence=[],
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "input"
            p.write_text(json.dumps(row))
            with patch.object(r.f.llm, "call_llm_json", return_value={}) as client:
                r.audit(p, Path(directory) / "out", model="openai/gpt-oss-20b")
                self.assertEqual(client.call_count, 1)
                self.assertEqual(client.call_args.args[1], "openai/gpt-oss-20b")
                self.assertEqual(
                    set(json.loads(client.call_args.args[3])),
                    {"creator", "topic", "badge", "finding", "evidence"},
                )

    def test_limits_cannot_count_as_rejections(self):
        import review_eval as r

        rows = [
            dict(
                case=c,
                arm=a,
                result={"outcome": "shown" if a == "optional" else "silent"},
            )
            for c in ("x", "y")
            for a in f.ARMS
        ]
        judgments = [dict(case="x", arm="optional", variant="original", passed=True)]
        stats = r.audited_counts(rows, judgments, "original")
        self.assertEqual(stats["optional"], dict(n=1, shown=1, passed=1))
        self.assertEqual(stats["web"], dict(n=1, shown=0, passed=0))

    def test_frozen_receipt_challenge_balanced_and_blind(self):
        import evidence_eval as e

        pairs = list(e.challenges())
        self.assertEqual(len(pairs), 12)
        for pos, neg in zip(pairs[::2], pairs[1::2]):
            self.assertEqual(pos["task"]["evidence"], neg["task"]["evidence"])
            self.assertTrue(pos["expected"])
            self.assertFalse(neg["expected"])
            self.assertNotIn("expected", pos["task"])

    def test_evidence_only_removes_topic_and_routing(self):
        import evidence_eval as e

        row = dict(
            case="daveramsey-6",
            arm="web",
            result=dict(outcome="shown", badge="CEO", finding="A role", evidence=[]),
        )
        task = e.receipt_task(row, "Dave Ramsey")
        self.assertEqual(set(task), {"creator", "badge", "finding", "evidence"})
        self.assertEqual(task["finding"], "A role")
