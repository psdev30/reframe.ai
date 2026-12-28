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
from claim_context import DECISIONS  # noqa: E402
from option_c import VALID_REGISTRY_SOURCES  # noqa: E402


class RealPackageTests(unittest.TestCase):
    """One pretend lookup in which everything private contains the word SECRET."""

    @classmethod
    def setUpClass(cls) -> None:
        run = subprocess.run([sys.executable, str(Path(__file__).with_name("monitored_lookup.py"))],
                             capture_output=True, text=True, timeout=60)
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.output = run.stdout
        cls.result = json.loads(run.stdout.splitlines()[-1])
        cls.steps = cls.result["sent"]

    def named(self, name: str) -> list[dict[str, Any]]:
        return [s for s in self.steps if s["name"] == name]

    def test_nothing_looked_up_is_sent(self) -> None:
        self.assertEqual(self.result["level"], 2)  # The lookup really used the private values.
        self.assertNotIn("secret", self.output.lower())
        self.assertNotIn("example.org", self.output)

    def test_every_step_is_recorded_under_one_lookup(self) -> None:
        self.assertEqual({s["name"] for s in self.steps},
                         {"lookup", "creator ties", "claim context", "model call", "web search", "read page", "verify"})
        self.assertEqual(len({s["context"]["trace_id"] for s in self.steps}), 1)
        [lookup] = self.named("lookup")
        for track in ("creator ties", "claim context"):  # These run in their own threads.
            self.assertEqual(self.named(track)[0]["parent_id"], lookup["context"]["span_id"])

    def test_outcomes_tokens_and_providers(self) -> None:
        def fact(name: str, key: str) -> str:
            return json.loads(self.named(name)[0]["attributes"][f"langfuse.observation.metadata.{key}"])

        self.assertEqual(fact("lookup", "outcome"), "shown")
        self.assertEqual(fact("creator ties", "outcome"), "shown")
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
                                 {"input": 11, "output": 7, "total": 18})


KEYS = {"LANGFUSE_PUBLIC_KEY": "p", "LANGFUSE_SECRET_KEY": "s"}


class SafetyTests(unittest.TestCase):
    def test_off_without_both_keys(self) -> None:
        for missing in KEYS:
            with self.subTest(missing), patch.dict("os.environ", {**KEYS, missing: " "}):
                self.assertFalse(monitoring.start())
        with monitoring.step("tool", "x") as step:
            step.note(outcome="shown")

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

    def test_langfuse_failing_never_breaks_a_step(self) -> None:
        def broken(call: str) -> MagicMock:
            langfuse = MagicMock()
            recording = langfuse.start_as_current_observation
            {"start": recording, "enter": recording.return_value.__enter__, "exit": recording.return_value.__exit__,
             "update": recording.return_value.__enter__.return_value.update}[call].side_effect = RuntimeError
            return langfuse

        @monitoring.traced("tool", "x", outcome=lambda result: result["missing"], page_read=lambda result: "yes")
        def work() -> dict[str, str]:
            return {"answer": "kept"}

        for call in ("start", "enter", "update", "exit"):
            with self.subTest(call), patch.object(monitoring, "_langfuse", broken(call)):
                self.assertEqual(work(), {"answer": "kept"})

    def test_the_lookups_own_errors_still_come_out(self) -> None:
        with patch.object(monitoring, "_langfuse", MagicMock()), self.assertRaises(ValueError):
            with monitoring.step("tool", "x"):
                raise ValueError("SECRET")


if __name__ == "__main__":
    unittest.main()
