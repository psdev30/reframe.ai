"""Langfuse gets each step in full, never a key or an error message, and can never break a lookup."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import monitoring  # noqa: E402
import stage1  # noqa: E402
from claim_context import DECISIONS  # noqa: E402
from option_c import VALID_REGISTRY_SOURCES  # noqa: E402


class RealPackageTests(unittest.TestCase):
    """Pretend claim checks and lookups in which the Reel's own words all start with PRIVATE."""

    @classmethod
    def setUpClass(cls) -> None:
        run = subprocess.run([sys.executable, str(Path(__file__).with_name("monitored_lookup.py"))],
                             capture_output=True, text=True, timeout=60)
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.output = run.stdout
        cls.result = json.loads(run.stdout.splitlines()[-1])
        cls.sent = cls.result["sent"]

    def named(self, name: str, run: str = "lookup") -> list[dict[str, Any]]:
        return [s for s in self.sent[run] if s["name"] == name]

    def fact(self, name: str, key: str, run: str = "lookup") -> str | None:
        found = self.named(name, run)[0]["attributes"].get(f"langfuse.observation.metadata.{key}")
        return None if found is None else json.loads(found)

    def shown(self, name: str, side: str, run: str = "lookup", number: int = 0) -> Any:
        found = self.named(name, run)[number]["attributes"].get(f"langfuse.observation.{side}")
        return None if found is None else json.loads(found)

    def test_the_pretend_runs_ended_as_expected(self) -> None:
        self.assertEqual(self.result["levels"], {"lookup": 2, "loose": 0})
        self.assertEqual(self.result["statuses"], {"yes": 200, "no": 200, "failed": 503})

    def test_the_caption_and_speech_are_recorded(self) -> None:
        heard = "PRIVATEA PRIVATEB PRIVATEC PRIVATED PRIVATEE PRIVATEF"
        for name, run, speech in (("claim check", "yes", f"{heard} PRIVATEI"), ("lookup", "lookup", heard)):
            with self.subTest(name):
                given = self.shown(name, "input", run)
                self.assertEqual((given["caption"], given["speech"]), (f"PRIVATEH {heard}", speech))
        self.assertIn(heard, self.shown("creator ties", "output")["draft"]["takeaway"])  # Not blanked out.

    def test_every_model_call_records_its_whole_prompt_and_answer(self) -> None:
        [call] = self.named("model call", "yes")
        sent = json.loads(call["attributes"]["langfuse.observation.input"])
        self.assertEqual(sent["messages"][0], {"role": "system", "content": stage1.PROMPT})
        self.assertIn("PRIVATEI", sent["messages"][1]["content"])
        answer = json.loads(call["attributes"]["langfuse.observation.output"])
        self.assertIn("SECRET claim", answer["content"])
        for call in self.named("model call"):
            failed = call["attributes"].get("langfuse.observation.level") == "ERROR"
            self.assertIn("langfuse.observation.input", call["attributes"])
            self.assertEqual("langfuse.observation.output" in call["attributes"], not failed)
        researched = [json.loads(c["attributes"]["langfuse.observation.input"]) for c in self.named("model call")]
        self.assertTrue(any(r.get("tools") for r in researched))

    def test_keys_and_error_messages_are_never_sent(self) -> None:
        self.assertNotIn("SECRET error", self.output)
        for key in ("KEYGEMINI", "KEYGROQ", "KEYOPENROUTER", "KEYEXA", "sk-lf-0"):
            self.assertNotIn(key, self.output)

    def test_each_step_shows_what_it_was_given_and_what_it_found(self) -> None:
        self.assertEqual(self.shown("lookup", "input")["claims"], ["SECRET claim"])
        self.assertEqual(self.shown("lookup", "input")["handle"], "SECRET_handle")
        self.assertEqual(self.shown("lookup", "output")["badge"], "SECRET badge")
        self.assertEqual(self.shown("creator ties", "output")["draft"]["badge"], "SECRET badge")
        self.assertEqual(self.shown("claim context", "output")["draft"]["main_point"], "SECRET point")
        self.assertEqual(self.named("web search")[0]["attributes"]["langfuse.observation.input"], "SECRET query")
        self.assertIn("example.org", self.shown("web search", "output")[0]["url"])
        self.assertEqual(self.shown("read page", "output")["text"], "SECRET page text")
        self.assertEqual(self.shown("verify", "input")["badge"], "SECRET badge")
        self.assertEqual(self.shown("verify", "output")["reason"], "SECRET reason")
        self.assertEqual(self.shown("tie rating", "input")["claims"], {"1": "SECRET claim"})
        self.assertEqual(self.shown("tie rating", "output")["gain"], "a clinic")
        self.assertEqual(self.shown("claim check", "output", "yes")["claims"], ["SECRET claim"])

    def test_each_model_call_says_which_wording_of_the_prompt_it_used(self) -> None:
        wordings = {s["attributes"]["langfuse.observation.metadata.prompt"] for s in self.named("model call")}
        self.assertGreater(len(wordings), 2)
        self.assertTrue(all(re.fullmatch("p[0-9a-f]{8}", json.loads(w)) for w in wordings))
        self.assertTrue(self.named("lookup")[0]["attributes"].get("langfuse.release"))

    def test_every_step_is_recorded_under_one_lookup(self) -> None:
        steps = self.sent["lookup"]
        self.assertEqual({s["name"] for s in steps}, {"lookup", "creator ties", "tie rating", "claim context",
                                                      "model call", "web search", "read page", "verify"})
        self.assertEqual(len({s["context"]["trace_id"] for s in steps}), 1)
        [lookup] = self.named("lookup")
        for track in ("creator ties", "tie rating", "claim context"):  # These run in their own threads.
            self.assertEqual(self.named(track)[0]["parent_id"], lookup["context"]["span_id"])

    def test_outcomes_tokens_and_providers(self) -> None:
        fact = self.fact
        self.assertEqual(fact("lookup", "outcome"), "shown")
        self.assertEqual(fact("creator ties", "outcome"), "found")
        self.assertEqual(fact("claim context", "outcome"), "no_note_needed")
        self.assertEqual(fact("verify", "outcome"), "approved")
        self.assertEqual(fact("read page", "page_from"), "live_fetch")
        calls = [s["attributes"] for s in self.named("model call")]
        self.assertEqual({c["langfuse.observation.metadata.provider"] for c in calls}, {'"gemini"', '"groq"'})
        [refused] = [c for c in calls if c.get("langfuse.observation.level") == "ERROR"]
        self.assertEqual(refused["langfuse.observation.status_message"], "RateLimitError")
        for call in calls:
            if call is not refused:
                self.assertEqual(json.loads(call["langfuse.observation.usage_details"]),
                                 {"input": 7, "input_cached_tokens": 4, "output": 5, "output_reasoning_tokens": 2, "total": 18})

    def test_every_model_call_and_search_says_what_it_cost(self) -> None:
        def costs(name: str, run: str = "lookup") -> list[Any]:
            return [json.loads(s["attributes"].get("langfuse.observation.cost_details", "null")) for s in self.named(name, run)]

        self.assertEqual(costs("model call", "yes"), [{"total": 0.0002}])
        self.assertEqual(costs("model call").count(None), 1)  # The refused one cost nothing.
        self.assertEqual(set(map(str, costs("web search"))), {"{'total': 0.004}"})
        for search in self.named("web search"):  # Langfuse keeps costs only on this kind of step.
            self.assertEqual(search["attributes"]["langfuse.observation.type"], "generation")
            self.assertEqual(search["attributes"]["langfuse.observation.model.name"], "exa-search-lite")

    def test_a_tie_that_was_held_back_says_so(self) -> None:
        for run, rating, tie, outcome in (("lookup", "direct", "badge", "shown"),
                                          ("loose", "background", "held_back", "nothing")):
            with self.subTest(run):
                self.assertEqual(self.fact("tie rating", "outcome", run), rating)
                self.assertEqual(self.fact("lookup", "tie", run), tie)
                self.assertEqual(self.fact("lookup", "outcome", run), outcome)

    def test_the_claim_check_is_named_and_says_how_it_ended(self) -> None:
        for run, outcome, calls in (("yes", "yes", 1), ("no", "no", 1), ("failed", None, 3)):
            with self.subTest(run):
                [check] = self.named("claim check", run)
                self.assertEqual(self.fact("claim check", "outcome", run), outcome)
                self.assertEqual([s["parent_id"] for s in self.named("model call", run)],
                                 [check["context"]["span_id"]] * calls)
                self.assertEqual(len(self.sent[run]), calls + 1)
        self.assertEqual(self.named("claim check", "failed")[0]["attributes"]["langfuse.observation.level"], "ERROR")


    def test_the_claim_check_records_its_reason_and_the_answers_behind_it(self) -> None:
        for run, reason, pushing in (("yes", "makes a claim", "claim"), ("no", "no claim", "neither")):
            with self.subTest(run):
                facts = {key: self.fact("claim check", key, run)
                         for key in ("reason", "unserious", "only_an_ad", "pushing", "matters")}
                self.assertEqual(facts, {"reason": reason, "unserious": "no", "only_an_ad": "no", "pushing": pushing,
                                         "matters": "other"})  # Not one of the words we gave, so never repeated.
        self.assertIsNone(self.fact("claim check", "reason", "failed"))

    def test_one_viewing_of_a_reel_is_one_session(self) -> None:
        def sessions(run: str) -> set[str | None]:
            return {s["attributes"].get("session.id") for s in self.sent[run]}

        visit = "5f0c8a52-3f0e-4c0b-9b8e-0d5a4c1f7e21"
        for run in ("yes", "no", "lookup"):  # Every step, so Langfuse can add up the tokens of a viewing.
            self.assertEqual(sessions(run), {visit}, run)
        for run in ("failed", "loose"):  # An app that sends no ID still gets its answer.
            self.assertEqual(sessions(run), {None}, run)

    def test_says_how_far_into_the_reel_each_check_and_lookup_was(self) -> None:
        for run, name, seconds in (("no", "claim check", "4"), ("yes", "claim check", "15"), ("lookup", "lookup", "16"),
                                   ("failed", "claim check", None), ("loose", "lookup", None)):
            with self.subTest(run):
                self.assertEqual(self.named(name, run)[0]["attributes"].get("langfuse.trace.metadata.seconds_in"), seconds)


KEYS = {"LANGFUSE_PUBLIC_KEY": "p", "LANGFUSE_SECRET_KEY": "s"}


class SafetyTests(unittest.TestCase):
    def test_off_without_both_keys(self) -> None:
        for missing in KEYS:
            with self.subTest(missing), patch.dict("os.environ", {**KEYS, missing: " "}):
                self.assertFalse(monitoring.start())
        with monitoring.step("tool", "x") as step:
            step.note(outcome="shown")
            monitoring.note(tie="badge")

    def test_a_missing_package_only_turns_monitoring_off(self) -> None:
        with patch.dict("os.environ", KEYS), patch.dict(sys.modules, {"langfuse": None}), patch("builtins.print"):
            self.assertFalse(monitoring.start())

    def test_only_listed_facts_and_words_are_recorded(self) -> None:
        langfuse = MagicMock()
        with patch.object(monitoring, "_langfuse", langfuse), monitoring.step("tool", "x") as step:
            step.note(outcome="@someone took money", handle="@someone")
        observation = langfuse.start_as_current_observation.return_value.__enter__.return_value
        observation.update.assert_called_once_with(metadata={"outcome": "other"})

    def test_long_text_is_not_cut(self) -> None:
        langfuse = MagicMock()
        with patch.object(monitoring, "_langfuse", langfuse), monitoring.step("tool", "x") as step:
            step.show(input="word " * 5000)
        update = langfuse.start_as_current_observation.return_value.__enter__.return_value.update
        update.assert_called_once_with(input="word " * 5000)

    def recorded(self, usage: Any, **options: Any) -> dict[str, Any]:
        observation = MagicMock()
        monitoring.Step(observation).usage(usage, **options)
        return {name: value for call in observation.update.call_args_list for name, value in call.kwargs.items()}

    def test_free_calls_cost_nothing_rather_than_a_guess(self) -> None:
        sent = self.recorded({"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6}, free=True)
        self.assertEqual(sent["cost_details"], {"total": 0.0})

    def test_a_missing_or_odd_cost_is_left_out(self) -> None:
        for cost in (None, "0.1", True, -1, float("nan")):
            with self.subTest(cost):
                sent = self.recorded({"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6, "cost": cost})
                self.assertEqual(sent, {"usage_details": {"input": 5, "output": 1, "total": 6}})
        for usage in (None, {}, "odd", {"prompt_tokens_details": "odd", "completion_tokens_details": None}):
            with self.subTest(usage):
                self.assertEqual(self.recorded(usage), {})

    def test_cached_and_thinking_tokens_are_never_counted_twice(self) -> None:
        sent = self.recorded({"prompt_tokens": 5, "completion_tokens": 3, "completion_tokens_details": {"reasoning_tokens": 9}})
        self.assertEqual(sent["usage_details"], {"input": 5, "output": 3})  # More thinking than output makes no sense.

    def test_every_word_the_pipeline_uses_is_listed(self) -> None:
        self.assertLessEqual(set(DECISIONS) - {"write_note"}, monitoring._FACTS["outcome"])
        self.assertEqual(VALID_REGISTRY_SOURCES, monitoring._FACTS["registry"])
        reasons = {stage1._decide({"unserious": unserious, "only_an_ad": ad, "pushing": pushing, "matters": matters})[1]
                   for unserious in ("yes", "no") for ad in ("yes", "no") for matters in ("yes", "no")
                   for pushing in monitoring._FACTS["pushing"]}
        self.assertEqual(reasons, monitoring._FACTS["reason"])

    def test_langfuse_failing_never_breaks_a_step(self) -> None:
        def broken(call: str) -> MagicMock:
            langfuse = MagicMock()
            recording = langfuse.start_as_current_observation
            {"start": recording, "enter": recording.return_value.__enter__, "exit": recording.return_value.__exit__,
             "update": recording.return_value.__enter__.return_value.update,
             "note": langfuse.update_current_span, "cost": langfuse.update_current_generation}[call].side_effect = RuntimeError
            return langfuse

        @monitoring.traced("tool", "x", outcome=lambda result: result["missing"], page_read=lambda result: "yes")
        def work() -> dict[str, str]:
            monitoring.note(tie="badge")
            monitoring.cost(0.004)
            return {"answer": "kept"}

        with patch("langfuse.propagate_attributes", side_effect=RuntimeError), \
                patch.object(monitoring, "_langfuse", MagicMock()), monitoring.visit("an-id", 4):
            self.assertEqual(work(), {"answer": "kept"})
        for call in ("start", "enter", "update", "note", "cost", "exit"):
            with self.subTest(call), patch.object(monitoring, "_langfuse", broken(call)):
                self.assertEqual(work(), {"answer": "kept"})

    def test_the_lookups_own_errors_still_come_out(self) -> None:
        with patch.object(monitoring, "_langfuse", MagicMock()), self.assertRaises(ValueError):
            with monitoring.step("tool", "x"):
                raise ValueError("SECRET")


if __name__ == "__main__":
    unittest.main()
