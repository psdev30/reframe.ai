"""Datadog gets timings and outcomes, never what was looked up, and can never break a lookup."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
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
        self.assertEqual(len({s["data"]["trace_id"] for s in self.steps}), 1)
        [lookup] = self.named("lookup")
        for track in ("creator ties", "claim context"):  # These run in their own threads.
            self.assertEqual(self.named(track)[0]["parent"], lookup["id"])

    def test_outcomes_tokens_and_providers(self) -> None:
        def tag(name: str, fact: str) -> str:
            return self.named(name)[0]["data"]["tags"][fact]

        self.assertEqual(tag("lookup", "outcome"), "shown")
        self.assertEqual(tag("creator ties", "outcome"), "shown")
        self.assertEqual(tag("claim context", "outcome"), "no_note_needed")
        self.assertEqual(tag("verify", "outcome"), "approved")
        self.assertEqual(tag("read page", "page_from"), "live_fetch")
        calls = self.named("model call")
        self.assertEqual({c["data"]["meta"]["model_provider"] for c in calls}, {"gemini", "groq"})
        [refused] = [c for c in calls if c["error"]]
        self.assertEqual(refused["data"]["tags"]["error_type"], "RateLimitError")
        self.assertEqual([c["data"]["metrics"]["total_tokens"] for c in calls if not c["error"]], [18] * (len(calls) - 1))


class SafetyTests(unittest.TestCase):
    def test_off_without_a_key(self) -> None:
        with patch.dict("os.environ", {"DD_API_KEY": " "}):
            self.assertFalse(monitoring.start())
        with monitoring.step("tool", "x") as step:
            step.note(outcome="shown")

    def test_a_missing_package_only_turns_monitoring_off(self) -> None:
        with patch.dict("os.environ", {"DD_API_KEY": "k"}), patch.dict(sys.modules, {"ddtrace": None}), patch("builtins.print"):
            self.assertFalse(monitoring.start())

    def test_only_listed_facts_and_words_are_recorded(self) -> None:
        datadog = MagicMock()
        with patch.object(monitoring, "_llmobs", datadog), monitoring.step("tool", "x") as step:
            step.note(outcome="@someone took money", handle="@someone")
        self.assertEqual(datadog.annotate.call_args.kwargs, {"tags": {"outcome": "other"}})

    def test_every_word_the_pipeline_uses_is_listed(self) -> None:
        self.assertLessEqual(set(DECISIONS) - {"write_note"}, monitoring._FACTS["outcome"])
        self.assertEqual(VALID_REGISTRY_SOURCES, monitoring._FACTS["registry"])

    def test_datadog_failing_never_breaks_a_step(self) -> None:
        span = MagicMock()
        span.finish.side_effect = RuntimeError
        for datadog in (SimpleNamespace(), SimpleNamespace(tool=lambda **_: span)):
            @monitoring.traced("tool", "x", outcome=lambda result: result["missing"])
            def work() -> dict[str, str]:
                return {"answer": "kept"}

            with self.subTest(datadog), patch.object(monitoring, "_llmobs", datadog):
                self.assertEqual(work(), {"answer": "kept"})

    def test_the_lookups_own_errors_still_come_out(self) -> None:
        with patch.object(monitoring, "_llmobs", MagicMock()), self.assertRaises(ValueError):
            with monitoring.step("tool", "x"):
                raise ValueError("SECRET")


if __name__ == "__main__":
    unittest.main()
