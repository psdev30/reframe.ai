import json
import re
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import claim_context
import llm
import research  # noqa: E402
import stage1
from schemas import Stage1TriageOutput

REEL = {"handle": "maker", "name": "Maker", "caption": "My morning", "speech": "Celery juice healed my thyroid"}


def answer(**changes):
    return {"unserious": "no", "only_an_ad": "no", "claims": ["Celery juice heals thyroid disease", "It works in a week"], "pushing": "claim",
            "domain": "health_pharma", "mentioned_entities": [], **changes}


class Stage1Tests(unittest.TestCase):
    def judge(self, *replies, **options):
        asked = []

        def ask(provider, model, messages, **settings):
            asked.append((provider, model, messages, settings))
            reply = replies[len(asked) - 1]
            if isinstance(reply, Exception):
                raise reply
            return reply if isinstance(reply, str) else json.dumps(reply)

        with patch.object(llm, "has_key", return_value=True), patch.object(llm, "chat_json", ask):
            return stage1.judge(**REEL, **options), asked

    def test_reads_all_of_a_long_reel(self):
        speech = "We talk about our day. " * 150 + "Celery juice healed my thyroid"  # About four minutes.
        caption = "Our little garden. " * 110 + "Link in bio"  # Close to Instagram's own limit of 2,200 characters.
        with patch.dict(REEL, caption=caption, speech=speech):
            _, asked = self.judge(answer())
        self.assertTrue(asked[0][2][1]["content"].endswith(f"\nCaption: {caption}\nSpeech: {speech}"))

    def test_a_plug_is_only_open_if_they_say_it_is_theirs(self):
        """The owner's rule (D150): "if they don't say that it's theirs, then we should mention it"."""
        self.assertIn("plainly say", stage1.PROMPT)
        self.assertIn("free quiz", stage1.PROMPT)  # A link at the end does not turn the whole Reel into an ad.
        self.assertIn("plainly say", str(research.FINDING_TOOL))

    def test_the_questions_decide(self):
        for changes, flagged, why in (
            ({}, True, "makes a claim"),
            ({"pushing": "convince"}, True, "trying to convince you"),
            ({"unserious": "yes"}, False, "not serious"),
            ({"only_an_ad": "yes"}, False, "openly an ad"),
            ({"only_an_ad": "yes", "pushing": "convince"}, False, "openly an ad"),
            ({"pushing": "common_sense"}, False, "common-sense advice"),
            ({"pushing": "report"}, False, "just reporting news"),
            ({"pushing": "neither"}, False, "no claim"),
            ({"matters": "yes"}, True, "makes a claim"),
            ({"matters": "no"}, False, "claim doesn't matter"),
            ({"matters": "no", "pushing": "convince"}, False, "claim doesn't matter"),
        ):
            result, _ = self.judge(answer(**changes))
            self.assertEqual((result["should_investigate"], result["why"]), (flagged, why), changes)

    def test_it_returns_every_claim_with_the_strongest_first(self):
        result, _ = self.judge(answer())
        self.assertEqual(result["claims"], ["Celery juice heals thyroid disease", "It works in a week"])
        self.assertEqual(result["claim_query"], "Celery juice heals thyroid disease")
        old = {k: v for k, v in answer(claim_query="Celery heals").items() if k != "claims"}  # A saved answer.
        self.assertEqual(self.judge(old)[0]["claims"], ["Celery heals"])

    def test_the_rule_separates_opinions_from_convincing(self):
        self.assertIn("Expressing an opinion is not the same as trying to convince", stage1.PROMPT)
        self.assertIn('even if it starts with "I think"', stage1.PROMPT)  # Not a free pass for facts.

    def test_a_skipped_clip_returns_nothing_about_it(self):
        result, _ = self.judge(answer(unserious="yes", claims=["Megalodon is alive"]))
        self.assertEqual(result, {"should_investigate": False, "why": "not serious"})

    def test_the_unserious_question_comes_first(self):
        _, asked = self.judge(answer())
        prompt = asked[0][2][0]["content"]
        self.assertLess(prompt.index("- unserious:"), prompt.index("- pushing:"))
        self.assertIn("Celery juice healed my thyroid", asked[0][2][1]["content"])

    def test_an_unusable_answer_or_a_used_up_allowance_tries_the_next_model(self):
        for bad in ("not json", "[]", answer(unserious="maybe"), answer(only_an_ad=None), answer(pushing="other"), answer(pushing=None),
                    answer(claims=[]), answer(claims="x"), answer(claims=[3, " "]), llm.QuotaError("full")):
            result, asked = self.judge(bad, answer())
            self.assertTrue(result["should_investigate"])
            self.assertEqual([a[:2] for a in asked], [m[:2] for m in stage1.MODELS[:2]])

    def test_the_backups_are_the_same_model_elsewhere_then_the_runner_up_and_never_a_free_model(self):
        _, asked = self.judge(RuntimeError("down"), RuntimeError("down"), answer())
        deepseek, off = "deepseek/deepseek-v4.1-flash-1214", {"enabled": False}
        self.assertEqual([(a[0], a[1], a[3]["extra_body"]) for a in asked], [
            ("openrouter", deepseek, {"reasoning": off, "provider": {"only": ["together"]}}),
            ("openrouter", deepseek, {"reasoning": off, "provider": {"only": ["deepinfra"]}}),
            ("openrouter", "qwen/qwen4-35b-a3b", {"reasoning": off, "provider": {"only": ["primeintellect/fp8"]}})])
        self.assertEqual(len(stage1.MODELS), 3)

    def test_without_an_openrouter_key_the_check_fails_instead_of_using_a_weaker_model(self):
        with patch.object(llm, "has_key", side_effect=lambda provider: provider != "openrouter"), \
                patch.object(llm, "chat_json") as ask, self.assertRaises(llm.KeyRefusedError):
            stage1.judge(**REEL)
        ask.assert_not_called()

    def _hang(self, hanging, **options):
        """The first `hanging` calls never answer in time. Returns the result, how many were asked and the seconds."""
        asked, release = [], threading.Event()

        def ask(*_, **__):
            asked.append(1)
            if len(asked) <= hanging:
                release.wait(5)
            return json.dumps(answer())

        started = time.monotonic()
        try:
            with patch.object(llm, "has_key", return_value=True), patch.object(llm, "chat_json", ask), \
                    patch.object(stage1, "TRY_SEC", 0.1), patch.object(stage1, "TOTAL_SEC", 0.4):
                return stage1.judge(**REEL, **options), len(asked), time.monotonic() - started
        finally:
            release.set()

    def test_a_host_that_hangs_leaves_time_for_the_backups(self):
        result, asked, seconds = self._hang(2)
        self.assertTrue(result["should_investigate"])
        self.assertEqual(asked, 3)
        self.assertLess(seconds, 0.4)

    def test_when_every_host_hangs_it_fails_in_time(self):
        for options in ({}, {"allow_backup": False}):
            started = time.monotonic()
            with self.assertRaises(TimeoutError):
                self._hang(3, **options)
            self.assertLess(time.monotonic() - started, 1.0)

    def test_it_gives_up_before_the_apps_do(self):
        java = Path(__file__).resolve().parents[3] / "mvp/android/src/com/reframe/app/PipelineClient.java"
        limit = int(re.search(r"CLAIM_TIMEOUT_MS = (\d+)", java.read_text())[1]) / 1000
        self.assertLess(stage1.TOTAL_SEC, limit)
        self.assertLess(stage1.TRY_SEC * (len(stage1.MODELS) - 1), stage1.TOTAL_SEC)

    def test_a_failure_is_raised_and_never_mistaken_for_no_claim(self):
        with self.assertRaises(llm.QuotaError):
            self.judge(*[llm.QuotaError("full")] * len(stage1.MODELS))
        with self.assertRaises(llm.QuotaError):
            self.judge(llm.QuotaError("full"), answer(), allow_backup=False)

    def test_odd_extra_fields_are_dropped_not_fatal(self):
        result, _ = self.judge(answer(domain="cooking", mentioned_entities=["Acme", 3]))
        self.assertEqual((result["domain"], result["mentioned_entities"]), ("general_claim", ["Acme"]))

    def test_no_summary_is_asked_for_or_passed_on(self):
        self.assertNotIn("summar", stage1.PROMPT)
        result, _ = self.judge(answer(transcript_summary="Says celery juice healed a thyroid."))
        self.assertNotIn("transcript_summary", result)

    def test_claims_are_capped_at_four_everywhere(self):
        six = [f"Claim {i}" for i in range(1, 7)]
        result, _ = self.judge(answer(claims=six))
        self.assertEqual(result["claims"], six[:4])
        self.assertIn("up to 4 (", stage1.PROMPT)
        triage = Stage1TriageOutput(
            should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=0.0, handle="maker",
            display_name="Maker", domain="health_pharma", claim_query="Claim 1", claims=six)
        self.assertEqual(triage.claims, six[:4])
        listed = claim_context._listed_claims({"claims": [{"claim": c, "query": c} for c in six]})
        self.assertEqual([c["claim"] for c in listed], six[:4])
        self.assertEqual(claim_context.MAX_SEARCHES, 6)


if __name__ == "__main__":
    unittest.main()
