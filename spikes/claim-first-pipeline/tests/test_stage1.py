import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import llm
import stage1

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
            self.assertEqual([a[:2] for a in asked], list(stage1.MODELS[:2]))

    def test_the_main_model_runs_as_benchmarked_and_the_free_backups_as_before(self):
        _, asked = self.judge(llm.QuotaError("out of credit"), answer())
        self.assertEqual(asked[0][:2], ("openrouter", "deepseek/deepseek-v4.1-flash-1214"))
        self.assertEqual(asked[0][3], {"extra_body": {"reasoning": {"enabled": False}, "provider": {"only": ["together"]}}})
        self.assertEqual((asked[1][0], asked[1][3]), ("groq", {}))

    def test_without_an_openrouter_key_the_free_models_still_work(self):
        with patch.object(llm, "has_key", side_effect=lambda provider: provider == "groq"), \
                patch.object(llm, "chat_json", return_value=json.dumps(answer())) as ask:
            self.assertTrue(stage1.judge(**REEL)["should_investigate"])
        self.assertEqual(ask.call_args.args[0], "groq")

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


if __name__ == "__main__":
    unittest.main()
