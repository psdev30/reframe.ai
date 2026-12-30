"""Langfuse gets timings and outcomes, never what was looked up, and can never break a lookup."""

from __future__ import annotations

import json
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
    """Pretend claim checks and lookups in which everything private contains the word SECRET."""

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

    def test_nothing_looked_up_is_sent(self) -> None:
        self.assertEqual(self.result["levels"], {"lookup": 2, "loose": 0})  # They really used the private values.
        self.assertEqual(self.result["statuses"], {"yes": 200, "no": 200, "failed": 503})
        self.assertNotIn("secret", self.output.lower())
        self.assertNotIn("example.org", self.output)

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
        self.assertEqual({c["langfuse.observation.metadata.provider"] for c in calls}, {'"gemini"', '"groq"', '"openrouter"'})
        [refused] = [c for c in calls if c.get("langfuse.observation.level") == "ERROR"]
        self.assertEqual(refused["langfuse.observation.status_message"], "RateLimitError")
        for call in calls:
            if call is not refused:
                self.assertEqual(json.loads(call["langfuse.observation.usage_details"]),
                                 {"input": 11, "output": 7, "total": 18})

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
             "note": langfuse.update_current_span}[call].side_effect = RuntimeError
            return langfuse

        @monitoring.traced("tool", "x", outcome=lambda result: result["missing"], page_read=lambda result: "yes")
        def work() -> dict[str, str]:
            monitoring.note(tie="badge")
            return {"answer": "kept"}

        with patch("langfuse.propagate_attributes", side_effect=RuntimeError), \
                patch.object(monitoring, "_langfuse", MagicMock()), monitoring.visit("an-id", 4):
            self.assertEqual(work(), {"answer": "kept"})
        for call in ("start", "enter", "update", "note", "exit"):
            with self.subTest(call), patch.object(monitoring, "_langfuse", broken(call)):
                self.assertEqual(work(), {"answer": "kept"})

    def test_the_lookups_own_errors_still_come_out(self) -> None:
        with patch.object(monitoring, "_langfuse", MagicMock()), self.assertRaises(ValueError):
            with monitoring.step("tool", "x"):
                raise ValueError("SECRET")


if __name__ == "__main__":
    unittest.main()
