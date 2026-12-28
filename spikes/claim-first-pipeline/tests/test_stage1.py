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
    return {"joke": "no", "claim_query": "Celery juice heals thyroid disease", "kind": "fact", "could_affect": "health",
            "domain": "health_pharma", "transcript_summary": "", "mentioned_entities": [], **changes}


class Stage1Tests(unittest.TestCase):
    def judge(self, *replies, **options):
        asked = []

        def ask(provider, model, messages):
            asked.append((provider, model, messages))
            reply = replies[len(asked) - 1]
            if isinstance(reply, Exception):
                raise reply
            return reply if isinstance(reply, str) else json.dumps(reply)

        with patch.object(llm, "has_key", return_value=True), patch.object(llm, "chat_json", ask):
            return stage1.judge(**REEL, **options), asked

    def test_the_three_questions_decide(self):
        for changes, flagged, why in (
            ({}, True, "a fact that could affect health"),
            ({"kind": "advice", "could_affect": "money"}, True, "advice that could affect money"),
            ({"kind": "stance", "could_affect": "nothing"}, True, "takes a side"),
            ({"kind": "product", "could_affect": None}, True, "recommends a product"),
            ({"joke": "yes"}, False, "a joke"),
            ({"could_affect": "nothing"}, False, "a fact that does no harm if wrong"),
            ({"kind": "taste"}, False, "personal taste"),
            ({"kind": "everyday"}, False, "everyday life"),
        ):
            result, _ = self.judge(answer(**changes))
            self.assertEqual((result["should_investigate"], result["why"]), (flagged, why), changes)

    def test_a_skipped_clip_returns_nothing_about_it(self):
        result, _ = self.judge(answer(joke="yes", claim_query="Megalodon is alive"))
        self.assertEqual(result, {"should_investigate": False, "why": "a joke"})

    def test_the_joke_question_comes_first(self):
        _, asked = self.judge(answer())
        prompt = asked[0][2][0]["content"]
        self.assertLess(prompt.index("- joke:"), prompt.index("- kind:"))
        self.assertLess(prompt.index("- kind:"), prompt.index("- could_affect:"))
        self.assertIn("Celery juice healed my thyroid", asked[0][2][1]["content"])

    def test_an_unusable_answer_or_a_used_up_allowance_tries_the_next_model(self):
        for bad in ("not json", "[]", answer(joke="maybe"), answer(kind="other"), answer(could_affect="mood"),
                    answer(claim_query=""), llm.QuotaError("full")):
            result, asked = self.judge(bad, answer())
            self.assertTrue(result["should_investigate"])
            self.assertEqual([a[:2] for a in asked], list(stage1.MODELS[:2]))

    def test_a_failure_is_raised_and_never_mistaken_for_no_claim(self):
        with self.assertRaises(llm.QuotaError):
            self.judge(*[llm.QuotaError("full")] * len(stage1.MODELS))
        with self.assertRaises(llm.QuotaError):
            self.judge(llm.QuotaError("full"), answer(), allow_backup=False)

    def test_odd_extra_fields_are_dropped_not_fatal(self):
        result, _ = self.judge(answer(domain="cooking", transcript_summary=None, mentioned_entities=["Acme", 3]))
        self.assertEqual((result["domain"], result["transcript_summary"], result["mentioned_entities"]),
                         ("general_claim", "", ["Acme"]))


if __name__ == "__main__":
    unittest.main()
