import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stage2_pairs as pairs  # noqa: E402

LABELS = {c: {"look_up": "yes", "badge": b} for c, b in (("a", "yes"), ("b", "yes"), ("c", "no"), ("d", "unsure"))}


def row(clip, badge, model="A", verifier="none", **more):
    claim = badge and {"badge": badge, "takeaway": "t", "finding": "corrected", "receipts": [{"url": "https://a.gov"}]}
    return {"clip": clip, "n": ord(clip), "model": model, "verifier": verifier, "errors": [], "lead": "claim" if badge else "none",
            "verdict": {"claim_context": claim or None, "level": 0}, "cost": 0.01, "seconds": 5.0, "waited": 1.0, **more}


ALONE = {c: row(c, b) for c, b in (("a", "right"), ("b", "wrong"), ("c", "extra"), ("d", "x"))}


def checked(a, b, c):
    return {k: row(k, v, verifier="B") for k, v in (("a", a), ("b", b), ("c", c), ("d", None))}


class PairTests(unittest.TestCase):
    def setUp(self):
        self.runs = {("A", "none"): ALONE, ("A", "B"): checked(None, None, None)}
        self.grades = {pairs.key(pairs.note(ALONE["a"])): "good", pairs.key(pairs.note(ALONE["b"])): "off"}

    def line(self, verifier):
        report = pairs.compare(self.runs, LABELS, self.grades)
        return report, next(p for p in report["pairs"] if p["verifier"] == verifier)

    def test_counts_what_the_verifier_stopped_and_lost(self):
        report, alone = self.line("none")
        self.assertEqual((report["clips"], report["badge_wanted"]), (3, 2))  # "Not sure" is not scored.
        self.assertEqual([alone[k] for k in ("good", "off", "unwanted", "missed")], [1, 1, 1, 0])
        _, silent = self.line("B")
        self.assertEqual([silent[k] for k in ("good", "missed", "bad_stopped", "good_lost")], [0, 2, 2, 1])
        self.assertEqual((silent["dollars_per_clip"], silent["typical_seconds"]), (0.02, 8.0))  # Research included.
        self.runs[("A", "B")] = checked("right", None, None)
        _, careful = self.line("B")
        self.assertEqual([careful[k] for k in ("good", "bad_stopped", "good_lost")], [1, 2, 0])

    def test_gives_the_typical_time_of_each_step(self):
        for number, clip in enumerate("abc"):
            self.runs[("A", "none")] = {**self.runs[("A", "none")], clip: {**ALONE[clip], "step_sec": {"tie research": number + 1.0}}}
        self.assertEqual(self.line("none")[1]["step_seconds"], {"tie research": 2.0})
        self.assertEqual(self.line("B")[1]["step_seconds"], {"tie research": 2.0})  # Its drafts came from that run.

    def test_only_clips_that_every_pair_finished_count(self):
        del self.runs[("A", "B")]["a"]
        report, _ = self.line("B")
        self.assertEqual((report["clips"], report["not_finished_by_every_pair"]), (2, 1))

    def test_a_note_without_a_grade_stops_the_comparison(self):
        self.grades.popitem()
        with self.assertRaisesRegex(ValueError, "no grade"):
            self.line("B")

    def test_the_sheet_is_blind_and_lists_each_note_once(self):
        self.runs[("A", "B")] = checked("right", None, None)
        listed = pairs.sheet(self.runs)
        self.assertEqual(len(listed), 4)
        self.assertEqual({k for n in listed for k in n}, {"key", "clip", "leads", "claim"})

    def test_names_the_step_that_lost_or_let_through_each_badge(self):
        def half(outcome, strength=None, **more):
            return {"lead": "none", "halves": {"tie": {"outcome": outcome, "draft": {"badge": "Owns it"}, "verification_reason": "r"}},
                    "tie_strength": strength, "trace": "t1", **more}
        cases = (("silent", None, "yes", "search or research"), ("not_relevant", None, "yes", "research"),
                 ("incomplete_draft", None, "yes", "writing"), ("rejected", None, "yes", "verifier"),
                 ("verify_error", None, "yes", "service"), ("shown", "background", "yes", "tie decision"),
                 ("shown", "direct", "yes", None), ("shown", "direct", "no", "tie decision"),
                 ("shown", "background", "no", None), ("rejected", None, "no", None))
        for outcome, strength, wanted, step in cases:
            with self.subTest(outcome, strength=strength, wanted=wanted):
                found = pairs.failures(row("a", None, **half(outcome, strength)), {"look_up": "yes", "badge": wanted, "tie": wanted, "claim": "no"})
                self.assertEqual([f["step"] for f in found], [step] if step else [])
        [lost] = pairs.failures(row("a", None, **half("rejected")), {"look_up": "yes", "badge": "yes", "tie": "yes", "claim": "no"})
        self.assertEqual({k: lost[k] for k in ("about", "why", "reason", "trace")},
                         {"about": "tie", "why": "rejected", "reason": "r", "trace": "t1"})

    def test_steps_with_only_a_badge_label(self):
        def about(label, **more):
            return [(f["about"], f["step"]) for f in pairs.failures(row("a", None, **more), {"look_up": "yes", "badge": label})]
        halves = {"tie": {"outcome": "silent"}, "claim": {"outcome": "rejected"}}
        self.assertEqual(about("yes", halves=halves), [("tie", "search or research"), ("claim", "verifier")])
        self.assertEqual(about("yes", halves=halves, lead="claim"), [])
        self.assertEqual(about("no", halves={"claim": {"outcome": "shown"}}, lead="claim"), [("claim", "research")])
        self.assertEqual(about("yes", stage1=False, halves={}), [("both", "stage 1")])
        self.assertEqual(about("yes", halves={"claim": {"outcome": "silent"}}), [("tie", "service"), ("claim", "search or research")])

    def test_counts_failures_by_step_for_each_setup(self):
        self.runs = {("A", "none"): {"a": row("a", None, halves={"tie": {"outcome": "silent"}, "claim": {"outcome": "no_note_needed"}})}}
        report = pairs.steps(self.runs, LABELS)
        self.assertEqual(report["setups"], [{"researcher": "A", "verifier": "none", "tie: search or research": 1,
                                             "claim: search or research": 1}])
        self.assertEqual({(f["clip"], f["researcher"]) for f in report["failures"]}, {("a", "A")})

    def test_setups_with_different_models_for_a_step_stay_apart(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for n, more in enumerate(({}, {"claims_model": "C"}, {"rater": "R"})):
                paths.append(Path(folder) / f"{n}.jsonl")
                paths[-1].write_text(json.dumps(row("a", "x", **more)))
            self.assertEqual(set(pairs.load(paths)), {("A", "none"), ("A, claims: C", "none"), ("A, tie decision: R", "none")})

    def test_a_file_holds_one_pair(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in (row("a", "x"), row("b", "x", model="C"))))
            with self.assertRaisesRegex(ValueError, "one pair"):
                pairs.load([path])


if __name__ == "__main__":
    unittest.main()
