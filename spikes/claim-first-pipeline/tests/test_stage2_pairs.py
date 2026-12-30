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

    def test_a_file_holds_one_pair(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in (row("a", "x"), row("b", "x", model="C"))))
            with self.assertRaisesRegex(ValueError, "one pair"):
                pairs.load([path])


if __name__ == "__main__":
    unittest.main()
