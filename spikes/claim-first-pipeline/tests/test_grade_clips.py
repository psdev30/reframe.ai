import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import grade_clips
from schemas import ClaimContext, Stage2Verdict

SPEECH = "I drank celery juice every single morning and it completely cured my thyroid disease in weeks"


def row(clip_id="a", caption="My morning", answer=None):
    return {"id": clip_id, "split": "dev", "handle": "@maker", "name": "Maker", "caption": caption, "speech": SPEECH,
            "answer": answer or {"should_investigate": True, "domain": "health_pharma",
                                 "claim_query": "Celery juice treats thyroid problems", "mentioned_entities": []}}


class GradeClipsTests(unittest.TestCase):
    def test_stage_1_uses_the_apps_rules_and_never_passes_on_what_was_said(self):
        copied = {**row()["answer"], "claim_query": SPEECH}
        claim, disclosed, leaked = grade_clips.replay_stage1(
            [row(), row(caption="Morning juice #ad"), row(answer=copied)])
        self.assertEqual((claim.should_investigate, claim.handle), (True, "maker"))
        self.assertEqual((disclosed.should_investigate, disclosed.trigger_reason), (False, "in_post_disclosure"))
        self.assertNotIn("every single morning and it", leaked.model_dump_json())

    def run_grade(self, verdicts, rows, **options):
        done, asked = {}, []

        def look_up(triage):
            asked.append(triage.handle)
            return verdicts[len(asked) - 1]

        grade_clips.grade(rows, grade_clips.replay_stage1(rows), done, look_up, lambda: None, **options)
        return done, asked

    def test_saves_what_a_viewer_would_see(self):
        note = ClaimContext(badge="No proof", takeaway="No trials.", receipts=[], context_category="none")
        done, _ = self.run_grade([Stage2Verdict(level=2, claim_context=note), Stage2Verdict(level=0)],
                                 [row("a"), row("b"), row("c", answer={"should_investigate": False})])
        self.assertEqual({k: v["outcome"] for k, v in done.items()}, {"a": "both", "b": "nothing", "c": "skipped"})

    def test_a_failed_lookup_is_never_saved_as_silence_and_repeated_failures_stop(self):
        broken = Stage2Verdict(level=0, validation_errors=["tie_error:QuotaError"])
        done, asked = self.run_grade([broken] * 5, [row(str(i)) for i in range(5)])
        self.assertEqual((done, len(asked)), ({}, 3))

    def test_stops_at_the_spending_limit(self):
        done, asked = self.run_grade([], [row()], may_continue=lambda: False)
        self.assertEqual((done, asked), ({}, []))


if __name__ == "__main__":
    unittest.main()
