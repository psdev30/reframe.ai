"""Offline tests for the experimental Option C researcher + Verifier pipeline."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import option_c  # noqa: E402
from schemas import Stage1TriageOutput  # noqa: E402
from verifier import VerificationResult  # noqa: E402


def _triage(should_investigate: bool = True) -> Stage1TriageOutput:
    return Stage1TriageOutput(
        should_investigate=should_investigate,
        trigger_reason="claim_detected" if should_investigate else "silent_banter",
        trigger_time_sec=2.0,
        handle="examplevoice",
        display_name="Example Voice",
        domain="health_pharma" if should_investigate else "none",
        claim_query="Routine blood testing benefits" if should_investigate else "",
        mentioned_entities=[],
    )


class OptionCTests(unittest.TestCase):
    def test_stage1_silent_skips_everything(self) -> None:
        calls: list[str] = []
        result = option_c.run_option_c(
            _triage(should_investigate=False),
            choose_sources=lambda t: calls.append("choose") or [],
            lookup_registries=lambda t, s: calls.append("lookup") or {"sources": {}},
            run_research_fn=lambda sys_p, user_p: calls.append("research") or ({}, {}),
            verify_fn=lambda **kw: calls.append("verify") or VerificationResult(supported=True, status="approved", reason="ok"),
        )
        self.assertEqual(result["outcome"], "silent")
        self.assertFalse(result["shown"])
        self.assertEqual(calls, [])

    def test_researcher_silent_skips_verifier(self) -> None:
        verify_called = False

        def verify_fn(**kw: Any) -> VerificationResult:
            nonlocal verify_called
            verify_called = True
            return VerificationResult(supported=True, status="approved", reason="ok")

        result = option_c.run_option_c(
            _triage(True),
            choose_sources=lambda t: [],
            lookup_registries=lambda t, s: {"sources": {}, "identity_resolved": False},
            run_research_fn=lambda sys_p, user_p: ({"level": 0, "badge": None, "takeaway": "", "receipts": []}, {}),
            verify_fn=verify_fn,
        )
        self.assertEqual(result["outcome"], "silent")
        self.assertFalse(result["shown"])
        self.assertFalse(verify_called)

    def test_option_c_skips_registries_when_chooser_returns_empty(self) -> None:
        with patch("registries.run_all_registries") as run_regs:
            result = option_c.run_option_c(
                _triage(True),
                choose_sources=lambda t: [],
                run_research_fn=lambda sys_p, user_p: (
                    {
                        "level": 3,
                        "badge": "Lab co-founder",
                        "takeaway": "Example Voice co-founded TestLab.",
                        "receipts": [{"url": "https://example.org/about", "title": "About"}],
                    },
                    {"https://example.org/about": "Example Voice co-founded TestLab."},
                ),
                verify_fn=lambda **kw: VerificationResult(
                    supported=True,
                    status="approved",
                    reason="Verified on company page.",
                    verified_urls=["https://example.org/about"],
                    verify_ms=12.5,
                ),
            )
        run_regs.assert_not_called()
        self.assertEqual(result["outcome"], "shown")
        self.assertTrue(result["shown"])
        self.assertEqual(result["selected_registries"], [])

    def test_option_c_approves_verified_finding(self) -> None:
        result = option_c.run_option_c(
            _triage(True),
            choose_sources=lambda t: ["senate_lda"],
            lookup_registries=lambda t, s: {
                "sources": {
                    "senate_lda": {
                        "status": "hit",
                        "data": [
                            {
                                "client_name": "Example Org",
                                "filing_document_url": "https://lda.gov/filings/public/filing/1/print/",
                                "lobbying_spend_usd": 250000,
                                "spend_period": "Q4 2025",
                                "topics": ["Health Issues"],
                            }
                        ],
                    }
                },
                "identity_resolved": True,
            },
            run_research_fn=lambda sys_p, user_p: (
                {
                    "level": 2,
                    "badge": "Lobbies Congress",
                    "takeaway": "Example Org reported $250K in lobbying expenses for Q4 2025.",
                    "receipts": [{"url": "https://lda.gov/filings/public/filing/1/print/", "title": "Senate LDA"}],
                },
                {},
            ),
            verify_fn=lambda **kw: VerificationResult(
                supported=True,
                status="approved",
                reason="Filing confirms amount and quarter.",
                verified_urls=["https://lda.gov/filings/public/filing/1/print/"],
                verify_ms=20.0,
            ),
        )
        self.assertEqual(result["outcome"], "shown")
        self.assertTrue(result["shown"])
        self.assertEqual(result["badge"], "Lobbies Congress")
        self.assertEqual(result["takeaway"], "Example Org reported $250K in lobbying expenses for Q4 2025.")
        self.assertEqual(result["verified_urls"], ["https://lda.gov/filings/public/filing/1/print/"])
        self.assertEqual(result["selected_registries"], ["senate_lda"])
        for key in ("select_ms", "registries_ms", "research_ms", "verify_ms", "total_ms"):
            self.assertIn(key, result["timing_ms"])

    def test_option_c_fails_closed_when_verifier_rejects_and_keeps_reason(self) -> None:
        draft = {
            "level": 3,
            "badge": "TestLab CEO",
            "takeaway": "Example Voice is CEO of TestLab.",
            "receipts": [{"url": "https://example.org/about", "title": "About"}],
        }
        result = option_c.run_option_c(
            _triage(True),
            choose_sources=lambda t: [],
            lookup_registries=lambda t, s: {"sources": {}, "identity_resolved": False},
            run_research_fn=lambda sys_p, user_p: (draft, {"https://example.org/about": "Co-founder only."}),
            verify_fn=lambda **kw: VerificationResult(
                supported=False,
                status="rejected",
                reason="Source calls them co-founder, not CEO.",
                verified_urls=[],
                verify_ms=15.0,
            ),
        )
        self.assertEqual(result["outcome"], "rejected")
        self.assertFalse(result["shown"])
        self.assertIsNone(result["badge"])
        self.assertEqual(result["takeaway"], "")
        self.assertEqual(result["draft"], draft)
        self.assertEqual(result["verification_reason"], "Source calls them co-founder, not CEO.")

    def test_option_c_passes_only_exa_pages_to_verifier(self) -> None:
        captured: dict[str, Any] = {}
        bundle = {
            "sources": {
                "senate_lda": {
                    "status": "hit",
                    "data": [
                        {
                            "client_name": "Example Org",
                            "filing_document_url": "https://lda.gov/filings/public/filing/1/print/",
                            "lobbying_spend_usd": 100000,
                            "spend_period": "Q4 2025",
                            "topics": ["Health Issues"],
                        }
                    ],
                },
            },
            "identity_resolved": True,
        }
        pages = {"https://example.org/about": "Example Voice co-founded TestLab."}

        def verify_fn(**kw: Any) -> VerificationResult:
            captured.update(kw)
            return VerificationResult(supported=True, status="approved", reason="ok", verified_urls=["https://example.org/about"])

        option_c.run_option_c(
            _triage(True),
            choose_sources=lambda t: ["senate_lda"],
            lookup_registries=lambda t, s: bundle,
            run_research_fn=lambda sys_p, user_p: (
                {
                    "level": 3,
                    "badge": "Lab co-founder",
                    "takeaway": "Example Voice co-founded TestLab.",
                    "receipts": [{"url": "https://example.org/about", "title": "About"}],
                },
                pages,
            ),
            verify_fn=verify_fn,
        )
        self.assertEqual(captured["cached_pages"], pages)
        self.assertNotIn("registry_records", captured)

    def test_choose_registries_gemini_groq_and_validation(self) -> None:
        fake_gemini_resp = {
            "candidates": [{"content": {"parts": [{"text": '{"sources": ["senate_lda", "senate_lda"]}'}]}}]
        }
        with patch.object(option_c.llm, "post_json_with_retry", return_value=fake_gemini_resp):
            picked = option_c.choose_registries(_triage(True), provider="gemini")
        self.assertEqual(picked, ["senate_lda"])

        with patch.object(option_c.llm, "call_llm_json", return_value={"sources": ["openfec"]}):
            picked_groq = option_c.choose_registries(_triage(True), provider="groq")
        self.assertEqual(picked_groq, ["openfec"])

        with patch.object(option_c.llm, "call_llm_json", return_value={"sources": ["unknown_registry"]}):
            with self.assertRaises(ValueError):
                option_c.choose_registries(_triage(True), provider="groq")

    def test_lookup_registries_skips_unselected_and_empty(self) -> None:
        with patch("registries.run_all_registries") as run_regs:
            empty = option_c.lookup_registries(_triage(True), [])
        self.assertEqual(empty, {"sources": {}, "identity_resolved": False})
        run_regs.assert_not_called()

        with (
            patch("registries.fetch_wikidata", return_value={"status": "miss"}) as wd,
            patch("registries.fetch_senate_lda", return_value={"status": "miss"}) as lda,
            patch("registries.fetch_fara") as fara,
        ):
            option_c.lookup_registries(_triage(True), ["senate_lda"], use_cache=False)
        wd.assert_called_once()
        lda.assert_called_once()
        fara.assert_not_called()

    def test_research_with_backup_reuses_exa_searches(self) -> None:
        calls: list[str] = []

        def fake_chat(provider: str, model: str | None, messages: list[dict[str, Any]], tools: list[dict[str, Any]], wait_for_quota: bool = False) -> dict[str, Any]:
            calls.append(provider)
            if provider == "gemini":
                if sum(1 for c in calls if c == "gemini") == 1:
                    return {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [{"id": "s1", "type": "function", "function": {"name": "web_search", "arguments": '{"query": "example voice"}'}}],
                    }
                raise option_c.llm.QuotaError("429")
            if sum(1 for c in calls if c == "groq") == 1:
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"id": "s2", "type": "function", "function": {"name": "web_search", "arguments": '{"query": "example voice"}'}}],
                }
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "f1",
                        "type": "function",
                        "function": {
                            "name": "submit_finding",
                            "arguments": '{"level": 3, "organization": "TestLab", "badge": "TestLab co-founder", "takeaway": "Co-founded TestLab.", "tie_category": "ownership_equity", "gate2_relevant": true, "identity_resolved": true, "receipts": [{"title": "About", "url": "https://example.org/about"}]}',
                        },
                    }
                ],
            }

        with (
            patch.object(option_c.llm, "has_key", return_value=True),
            patch.object(option_c.llm, "chat_with_tools", side_effect=fake_chat),
            patch.object(option_c.web_search, "search", return_value=[{"title": "About Page", "url": "https://example.org/about", "text": "Co-founded TestLab."}]) as search_mock,
        ):
            draft, pages, titles, used = option_c._research_with_backup("gemini", None, "sys", "user", allow_backup=True)

        self.assertEqual(used, "groq")
        self.assertEqual(draft["badge"], "TestLab co-founder")
        self.assertEqual(search_mock.call_count, 1)
        self.assertEqual(titles["https://example.org/about"], "About Page")
        self.assertIn("https://example.org/about", pages)

    def test_run_stage2_verdict_shown_rejected_and_manual_tap(self) -> None:
        shown_out = {
            "outcome": "shown",
            "shown": True,
            "level": 3,
            "badge": "TestLab co-founder",
            "takeaway": "Example Voice co-founded TestLab in 2022.",
            "tie_category": "ownership_equity",
            "identity_resolved": True,
            "verified_urls": ["https://example.org/about"],
            "titles": {"https://example.org/about": "TestLab About"},
            "verification_reason": "Confirmed on official bio.",
            "timing_ms": {"total_ms": 120.0},
        }
        v_shown = option_c.run_stage2_verdict(_triage(True), run_option_c_fn=lambda *a, **kw: shown_out)
        self.assertEqual(v_shown.level, 3)
        self.assertEqual(v_shown.badge, "TestLab co-founder")
        self.assertEqual(v_shown.receipts[0].title, "TestLab About")
        self.assertEqual(v_shown.receipts[0].url, "https://example.org/about")
        self.assertEqual(v_shown.validation_errors, [])

        rejected_out = {"outcome": "rejected", "shown": False, "identity_resolved": True, "timing_ms": {"total_ms": 80.0}}
        v_rej = option_c.run_stage2_verdict(_triage(True), run_option_c_fn=lambda *a, **kw: rejected_out)
        self.assertEqual(v_rej.level, 0)
        self.assertIsNone(v_rej.badge)
        self.assertEqual(v_rej.takeaway, "")
        self.assertEqual(v_rej.receipts, [])

        manual = _triage(True).model_copy(update={"trigger_reason": "manual_tap"})
        v_manual = option_c.run_stage2_verdict(manual, run_option_c_fn=lambda *a, **kw: rejected_out)
        self.assertEqual(v_manual.level, 0)
        self.assertEqual(v_manual.takeaway, option_c.MANUAL_TAP_EMPTY_TAKEAWAY)


if __name__ == "__main__":
    unittest.main()
