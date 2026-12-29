import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stage1_compare as compare  # noqa: E402


def call(clip, said, *, model="m", seconds=1.0, cost=0.001):
    return {"model": model, "prompt": "new", "clip": clip, "run": 0, "said": said, "seconds": seconds, "cost": cost}


class Stage1CompareTests(unittest.TestCase):
    def test_scores_misses_false_alarms_and_failures_separately(self):
        labels = {"1": True, "2": True, "3": False, "4": False}
        calls = [call("1", True), call("2", False), call("3", True), call("4", None)]
        row = compare.score(calls, labels)[0]
        self.assertEqual((row["right"], row["missed"], row["false_alarms"], row["no_answer"]), (0.25, 0.5, 0.5, 1))
        self.assertAlmostEqual(row["cost_per_1000"], 1.0)

    def test_counts_clips_whose_answer_changed_between_runs(self):
        row = compare.score([call("1", True), call("1", False), call("2", True), call("2", True)], {"1": True, "2": True})[0]
        self.assertEqual(row["changed"], 1)

    def test_stops_before_the_budget_is_spent_and_resumes_where_it_stopped(self):
        clips = [{"id": str(n), "handle": "a", "caption": "c", "speech": "s"} for n in range(5)]
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "calls.jsonl"
            reply = {"said": True, "seconds": 1.0, "cost": 1.0}
            with mock.patch.object(compare, "ask", return_value=reply) as ask:
                compare.run(clips, {"new": "p"}, ["m"], 1, out, budget=2.0, workers=1)
                self.assertEqual(ask.call_count, 2)
                compare.run(clips, {"new": "p"}, ["m"], 1, out, budget=99.0, workers=1)
                self.assertEqual(ask.call_count, 5)
            self.assertEqual(len({json.loads(line)["clip"] for line in out.read_text().splitlines()}), 5)


    def test_asks_again_when_the_service_was_busy_and_never_scores_it(self):
        clips = [{"id": "1", "handle": "a", "caption": "c", "speech": "s"}]
        busy = {"said": None, "why": "HTTP 429", "seconds": 1.0, "cost": 0.0}
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "calls.jsonl"
            for reply in (busy, {**busy, "said": True, "why": "makes a claim"}):
                with mock.patch.object(compare, "ask", return_value=reply) as ask:
                    compare.run(clips, {"new": "p"}, ["m"], 1, out, budget=9.0, workers=1)
                    self.assertEqual(ask.call_count, 1)
            row = compare.score([json.loads(line) for line in out.read_text().splitlines()], {"1": True})[0]
        self.assertEqual((row["calls"], row["right"], row["no_answer"]), (1, 1.0, 0))


if __name__ == "__main__":
    unittest.main()
