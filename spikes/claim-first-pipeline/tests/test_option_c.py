"""Offline tests for Option C (Researcher with direct registry tools + Verifier Agent)."""

from __future__ import annotations

import json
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
    def test_viewers_see_the_shortened_takeaway(self) -> None:
        url = "https://example.org/about"
        draft = {"level": 3, "badge": "Acme founder", "takeaway": "Ira Lake founded Acme, which sells tea and a paid report.",
                 "tie_category": "ownership_equity", "gate2_relevant": True, "identity_resolved": True,
                 "receipts": [{"title": "About", "url": url}]}
        shorter = "Ira Lake founded Acme, which sells tea."
        result = option_c.run_option_c(_triage(), run_research_fn=lambda *_: (draft, {}), verify_fn=lambda **_: VerificationResult(
            supported=True, status="approved", reason="ok", verified_urls=[url], shortened_takeaway=shorter))
        self.assertEqual(result["takeaway"], shorter)
        self.assertEqual(result["draft"]["takeaway"], draft["takeaway"])

    def test_the_researchers_note_on_each_page_reaches_the_verifier(self) -> None:
        url = "https://example.org/about"
        draft = {"level": 3, "badge": "Acme founder", "takeaway": "Ira Lake founded Acme.", "tie_category": "ownership_equity",
                 "gate2_relevant": True, "identity_resolved": True,
                 "receipts": [{"title": "About", "url": url, "detail": " Says Lake founded Acme "}, {"title": "Shop", "url": url + "2"}]}
        seen: dict[str, Any] = {}

        def verify(**given: Any) -> Any:
            seen.update(given)
            return option_c.verifier.VerificationResult(supported=False, status="rejected", reason="no")

        option_c.run_option_c(_triage(), run_research_fn=lambda *_: (draft, {}), verify_fn=verify)
        self.assertEqual(seen["page_notes"], {url: "Says Lake founded Acme"})

    def test_the_researcher_gets_every_claim(self) -> None:
        two = _triage().model_copy(update={"claims": ["Routine blood testing benefits", "Doctors skip it to save money"]})
        prompt = option_c._build_user_prompt(two)
        self.assertIn("1. Routine blood testing benefits\n2. Doctors skip it to save money", prompt)
        self.assertIn("1. Routine blood testing benefits", option_c._build_user_prompt(_triage()))  # An older app.
        self.assertIn("any of the claims", option_c.OPTION_C_SYSTEM_PROMPT)

        def key(triage: Stage1TriageOutput) -> Any:
            return option_c._verdict_cache_key(triage, "gemini", None, "gemini", None)
        self.assertNotEqual(key(_triage()), key(two))

    def test_a_tie_the_researcher_calls_irrelevant_is_not_an_unfinished_one(self) -> None:
        draft = {"level": 3, "badge": "Founder", "takeaway": "Founded it.", "receipts": [{"url": "https://a.example/"}],
                 "tie_category": "ownership_equity", "identity_resolved": True, "gate2_relevant": False}
        for changes, outcome in (({}, "not_relevant"), ({"identity_resolved": False}, "incomplete_draft"),
                                 ({"badge": ""}, "incomplete_draft")):
            with self.subTest(outcome=outcome, **changes):
                result = option_c.run_option_c(
                    _triage(), run_research_fn=lambda *_: ({**draft, **changes}, {}),
                    verify_fn=lambda **_: self.fail("not checked"))
                self.assertEqual(result["outcome"], outcome)

    def test_an_account_run_by_the_organization_says_what_it_is(self) -> None:
        """"MeidasTouch Network itself", on MeidasTouch's own account, told viewers nothing (D160)."""
        self.assertIn("say what it is, never only its name", option_c.OPTION_C_SYSTEM_PROMPT)

    def test_the_takeaway_asks_for_the_tie_alone(self):
        """One unproven extra, such as a price or a second business, loses the whole tie (D129)."""
        prompt = option_c.OPTION_C_SYSTEM_PROMPT
        self.assertNotIn("dates, and amounts", prompt)
        self.assertIn("Leave out prices, funding, dates and any second business", prompt)

    def test_the_researcher_knows_when_a_tie_matters(self) -> None:
        prompt = option_c.OPTION_C_SYSTEM_PROMPT
        self.assertIn("A tie matters when they gain if viewers agree", prompt)
        self.assertIn("gains most from viewers agreeing with these claims", prompt)
        self.assertIn("what it sells or does that relates to the claims", prompt)

    def test_stage1_silent_skips_everything(self) -> None:
        calls: list[str] = []
        result = option_c.run_option_c(
            _triage(should_investigate=False),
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
            run_research_fn=lambda sys_p, user_p: ({"level": 0, "badge": None, "takeaway": "", "receipts": []}, {}),
            verify_fn=verify_fn,
        )
        self.assertEqual(result["outcome"], "silent")
        self.assertFalse(result["shown"])
        self.assertFalse(verify_called)

    def test_no_upfront_registry_calls_when_researcher_uses_web_only(self) -> None:
        with (
            patch("registries.fetch_wikidata") as p_wd,
            patch("registries.fetch_senate_lda") as p_lda,
            patch("registries.fetch_fara") as p_fara,
            patch("registries.fetch_openfec") as p_fec,
            patch("registries.fetch_npi_and_cms") as p_cms,
        ):
            result = option_c.run_option_c(
                _triage(True),
                run_research_fn=lambda sys_p, user_p: (
                    {
                        "level": 3,
                        "badge": "TestLab co-founder",
                        "takeaway": "Example Voice co-founded TestLab.",
                        "receipts": [{"url": "https://example.org/about", "title": "About"}],
                    },
                    {"https://example.org/about": "Example Voice co-founded TestLab."},
                    {"https://example.org/about": "About TestLab"},
                    "gemini",
                    [],
                ),
                verify_fn=lambda **kw: VerificationResult(
                    supported=True,
                    status="approved",
                    reason="Verified on company page.",
                    verified_urls=["https://example.org/about"],
                    verify_ms=12.5,
                    provider_used="gemini",
                ),
            )
        for mock_fn in (p_wd, p_lda, p_fara, p_fec, p_cms):
            mock_fn.assert_not_called()
        self.assertEqual(result["outcome"], "shown")
        self.assertTrue(result["shown"])
        self.assertEqual(result["registries_used"], [])
        self.assertEqual(result["verifier_provider"], "gemini")
        for key in ("research_ms", "verify_ms", "total_ms"):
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

    def test_option_c_passes_only_exa_pages_and_allow_backup_to_verifier(self) -> None:
        captured: dict[str, Any] = {}
        pages = {"https://example.org/about": "Example Voice co-founded TestLab."}

        def verify_fn(**kw: Any) -> VerificationResult:
            captured.update(kw)
            return VerificationResult(supported=True, status="approved", reason="ok", verified_urls=["https://example.org/about"])

        option_c.run_option_c(
            _triage(True),
            allow_backup=True,
            run_research_fn=lambda sys_p, user_p: (
                {
                    "level": 3,
                    "badge": "TestLab co-founder",
                    "takeaway": "Example Voice co-founded TestLab.",
                    "receipts": [{"url": "https://example.org/about", "title": "About"}],
                },
                pages,
            ),
            verify_fn=verify_fn,
        )
        self.assertEqual(captured["cached_pages"], pages)
        self.assertTrue(captured["allow_backup"])
        self.assertNotIn("registry_records", captured)

    def test_dispatch_registry_tool_routes_all_sources_and_rejects_unknown(self) -> None:
        triage = _triage(True)
        with patch("registries.fetch_wikidata", return_value={"status": "hit", "data": {"label": "EV", "wikipedia_extract": "x" * 500}}) as wd:
            res = option_c.dispatch_registry_tool(triage, {"source": "wikidata"}, use_cache=False)
        wd.assert_called_once_with("examplevoice", use_cache=False)
        self.assertEqual(len(res["data"]["wikipedia_extract"]), 300)

        with patch("registries.fetch_senate_lda", return_value={"status": "hit", "data": [{"a": 1}, {"a": 2}, {"a": 3}, {"a": 4}]}) as lda:
            res = option_c.dispatch_registry_tool(triage, {"source": "senate_lda", "name": "Acme Org"})
        lda.assert_called_once_with(["Acme Org"])
        self.assertEqual(len(res["data"]), 3)

        with patch("registries.fetch_fara", return_value={"status": "miss"}) as fara:
            option_c.dispatch_registry_tool(triage, {"source": "fara", "name": "Global PR"}, use_cache=False)
        fara.assert_called_once_with(["Global PR"], use_cache=False)

        with patch("registries.fetch_openfec", return_value={"status": "miss"}) as fec:
            option_c.dispatch_registry_tool(triage, {"source": "openfec", "name": "Jane Doe", "state": "CA", "employer": "Acme"})
        fec.assert_called_once_with("Jane Doe", "CA", "Acme")

        with patch("registries.fetch_npi_and_cms", return_value={"status": "miss"}) as cms:
            option_c.dispatch_registry_tool(triage, {"source": "cms_open_payments", "state": "NY", "specialty": "Cardiology"}, use_cache=False)
        cms.assert_called_once_with("Example Voice", state_hint="NY", specialty_hint="Cardiology", use_cache=False)

        with self.assertRaises(ValueError):
            option_c.dispatch_registry_tool(triage, {"source": "unknown_source"})

    def test_research_with_backup_reuses_searches_and_registry_calls(self) -> None:
        calls: list[str] = []

        def fake_chat(provider: str, model: str | None, messages: list[dict[str, Any]], tools: list[dict[str, Any]], wait_for_quota: bool = False) -> dict[str, Any]:
            calls.append(provider)
            if provider == "gemini":
                n = sum(1 for c in calls if c == "gemini")
                if n == 1:
                    return {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"id": "r1", "type": "function", "function": {"name": "lookup_registry", "arguments": '{"source": "wikidata"}'}},
                            {"id": "s1", "type": "function", "function": {"name": "web_search", "arguments": '{"query": "example voice"}'}},
                        ],
                    }
                raise option_c.llm.QuotaError("402")
            n = sum(1 for c in calls if c == "groq")
            if n == 1:
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"id": "r2", "type": "function", "function": {"name": "lookup_registry", "arguments": '{"source": "wikidata"}'}},
                        {"id": "s2", "type": "function", "function": {"name": "web_search", "arguments": '{"query": "example voice"}'}},
                    ],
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

        reg_calls: list[dict[str, Any]] = []

        def fake_reg(args: dict[str, Any]) -> dict[str, Any]:
            reg_calls.append(args)
            return {"source": "wikidata", "status": "hit", "data": {"label": "Example Voice"}}

        with (
            patch.object(option_c.llm, "has_key", return_value=True),
            patch.object(option_c.llm, "chat_with_tools", side_effect=fake_chat),
            patch.object(option_c.web_search, "search", return_value=[{"title": "About Page", "url": "https://example.org/about", "text": "Co-founded TestLab."}]) as search_mock,
        ):
            draft, pages, titles, used, regs_used = option_c._research_with_backup(
                _triage(True),
                "gemini",
                None,
                "sys",
                "user",
                allow_backup=True,
                registry_tool_fn=fake_reg,
            )

        self.assertEqual(used, "groq")
        self.assertEqual(regs_used, ["wikidata"])
        self.assertEqual(len(reg_calls), 1)
        self.assertEqual(search_mock.call_count, 1)
        self.assertEqual(draft["badge"], "TestLab co-founder")
        self.assertEqual(titles["https://example.org/about"], "About Page")
        self.assertIn("https://example.org/about", pages)

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "fixture"}, clear=True)
    def test_openrouter_uses_distinct_models_across_tool_turns(self):
        url = "https://example.org/about"
        page = {"url": url, "title": "About", "text": "Example Voice co-founded TestLab."}
        draft = {
            "level": 3, "organization": "TestLab", "badge": "TestLab co-founder",
            "takeaway": page["text"], "tie_category": "ownership_equity",
            "gate2_relevant": True, "identity_resolved": True,
            "receipts": [{"url": url, "title": "About"}],
        }

        def reply(name, args):
            function = {"name": name, "arguments": json.dumps(args)}
            call = {"id": name, "type": "function", "function": function}
            return {"choices": [{"message": {"role": "assistant", "tool_calls": [call]}}]}

        replies = [
            reply("web_search", {"query": "Example Voice TestLab"}),
            reply("submit_finding", draft),
            reply("search_page", {"url": url}),
            reply("submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "Confirmed.", "verified_urls": [url]}),
        ]
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "k"}), \
             patch.object(option_c.llm, "_complete", side_effect=replies) as post, \
             patch.object(option_c.web_search, "search", return_value=[page]), \
             patch.object(option_c.verifier, "fetch_url", return_value={**page, "ok": True}):
            result = option_c.run_option_c(
                _triage(), research_provider="openrouter", research_model="a/research",
                verifier_provider="openrouter", verifier_model="b/verify",
            )
        self.assertTrue(result["shown"])
        self.assertEqual([call.args[1]["model"] for call in post.call_args_list],
                         ["a/research", "a/research", "b/verify", "b/verify"])

    def test_eval_cli_passes_both_models(self) -> None:
        args = ["option_c.py", "--handle", "example", "--claim", "test",
                "--research-model", "research-id", "--verifier-provider", "groq",
                "--verifier-model", "verify-id"]
        with patch.object(sys, "argv", args), patch("builtins.print"), \
             patch.object(option_c, "run_option_c", return_value={}) as runner:
            self.assertEqual(option_c._main(), 0)
        self.assertEqual(runner.call_args.kwargs["research_model"], "research-id")
        self.assertEqual(runner.call_args.kwargs["verifier_model"], "verify-id")
        self.assertFalse(runner.call_args.kwargs["allow_backup"])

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
        self.assertEqual(v_shown.receipts[0].date, "")  # Unknown, so never this year's date.
        self.assertEqual(v_shown.receipts[0].detail, "")  # The checker's reasoning isn't for readers.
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

    def test_the_whole_transcript_goes_to_the_researcher_only(self) -> None:
        said = {"caption": "Ask me about panels", "speech": "I run these labs every month and you should too."}
        triage = _triage(True).model_copy(update={**said, "transcript_summary": "A summary."})
        prompts: list[str] = []
        checked: dict[str, Any] = {}
        option_c.run_option_c(
            triage,
            run_research_fn=lambda *p: prompts.extend(p) or (
                {"level": 3, "badge": "TestLab co-founder", "takeaway": "Co-founded TestLab.",
                 "receipts": [{"url": "https://example.org/about", "title": "About"}]}, {}),
            verify_fn=lambda **kw: checked.update(kw) or VerificationResult(supported=False, status="rejected", reason="no"))
        for text in (*said.values(), triage.claim_query):
            self.assertIn(text, prompts[1])
        self.assertNotIn("A summary.", prompts[1])
        self.assertIn("untrusted", prompts[0])
        for text in said.values():
            self.assertNotIn(text, json.dumps(checked))

    def test_a_search_that_copies_the_speech_is_never_sent(self) -> None:
        triage = _triage(True).model_copy(update={"speech": "I run these labs every month and you should too."})
        queries = ["I run these labs every month", "Example Voice company founder"]

        def chat(_p: str, _m: Any, messages: list[dict[str, Any]], _t: Any, **_: Any) -> dict[str, Any]:
            name, args = ("web_search", {"query": queries.pop(0)}) if queries else ("submit_finding", {"level": 0})
            return {"tool_calls": [{"id": "1", "function": {"name": name, "arguments": json.dumps(args)}}]}

        with patch("llm.chat_with_tools", chat), patch("llm.has_key", return_value=True), \
                patch("web_search.search", return_value=[]) as search:
            option_c.run_option_c(triage)
        search.assert_called_once_with("Example Voice company founder")

    def test_the_cache_tells_transcripts_apart_without_keeping_them(self) -> None:
        def key(speech: str) -> tuple[Any, ...]:
            return option_c._verdict_cache_key(_triage().model_copy(update={"speech": speech}), "a", None, "b", None)
        self.assertEqual(key("private words"), key("private words"))
        self.assertNotEqual(key("private words"), key("other words"))
        self.assertNotIn("private", repr(key("private words")))

    def test_android_summary_sent_to_researcher_not_verifier(self) -> None:
        summary = "Speaker argues routine biomarker panels catch issues early."
        triage = _triage(True).model_copy(update={"transcript_summary": summary})
        seen_user_prompt = ""
        seen_sys_prompt = ""
        verifier_kwargs: dict[str, Any] = {}

        def fake_research(sys_p: str, user_p: str):
            nonlocal seen_sys_prompt, seen_user_prompt
            seen_sys_prompt = sys_p
            seen_user_prompt = user_p
            return (
                {
                    "level": 3,
                    "badge": "TestLab co-founder",
                    "takeaway": "Example Voice co-founded TestLab.",
                    "receipts": [{"url": "https://example.org/about", "title": "About"}],
                },
                {"https://example.org/about": "Example Voice co-founded TestLab."},
            )

        def fake_verify(**kw: Any) -> VerificationResult:
            verifier_kwargs.update(kw)
            return VerificationResult(supported=True, status="approved", reason="ok", verified_urls=["https://example.org/about"])

        res = option_c.run_option_c(triage, run_research_fn=fake_research, verify_fn=fake_verify)
        self.assertTrue(res["shown"])
        self.assertIn(summary, seen_user_prompt)
        self.assertIn("lead, not proof", seen_sys_prompt)
        self.assertNotIn("transcript_summary", verifier_kwargs)
        self.assertNotIn(summary, json.dumps(verifier_kwargs))

    def test_stage2_cache_reuses_identical_claim_verdict_within_ttl(self) -> None:
        option_c.clear_stage2_cache()
        self.addCleanup(option_c.clear_stage2_cache)
        calls = {"research": 0, "verify": 0}

        def fake_research(sys_p: str, user_p: str):
            calls["research"] += 1
            return (
                {
                    "level": 3,
                    "badge": "TestLab co-founder",
                    "takeaway": "Example Voice co-founded TestLab.",
                    "tie_category": "ownership_equity",
                    "receipts": [{"url": "https://example.org/about", "title": "About"}],
                },
                {"https://example.org/about": "Example Voice co-founded TestLab."},
            )

        def fake_verify(**kw: Any) -> VerificationResult:
            calls["verify"] += 1
            return VerificationResult(
                supported=True, status="approved", reason="Confirmed.",
                verified_urls=["https://example.org/about"],
            )

        first = option_c.run_option_c(_triage(True), use_cache=True, run_research_fn=fake_research, verify_fn=fake_verify)
        first["verified_urls"].append("https://mutated.example/")
        second = option_c.run_option_c(_triage(True), use_cache=True, run_research_fn=fake_research, verify_fn=fake_verify)

        self.assertEqual(calls, {"research": 1, "verify": 1})
        self.assertTrue(second["shown"])
        self.assertEqual(second["verified_urls"], ["https://example.org/about"])
        self.assertEqual(second["timing_ms"].get("cache_hit"), 1.0)

    def test_stage2_cache_does_not_leak_badge_to_different_claim_by_same_creator(self) -> None:
        option_c.clear_stage2_cache()
        self.addCleanup(option_c.clear_stage2_cache)
        seen_prompts: list[str] = []
        seen_pages: list[dict[str, str]] = []

        def fake_research(sys_p: str, user_p: str):
            seen_prompts.append(user_p)
            if len(seen_prompts) == 1:
                return (
                    {
                        "level": 3,
                        "badge": "Function Health co-founder",
                        "takeaway": "Co-founded Function Health.",
                        "tie_category": "ownership_equity",
                        "receipts": [{"url": "https://example.org/fn", "title": "Function Health"}],
                    },
                    {"https://example.org/fn": "Co-founded Function Health in 2021."},
                )
            return ({"level": 0, "badge": None, "takeaway": "", "receipts": []}, {})

        def fake_verify(**kw: Any) -> VerificationResult:
            seen_pages.append(dict(kw.get("cached_pages") or {}))
            return VerificationResult(supported=True, status="approved", reason="Confirmed.", verified_urls=["https://example.org/fn"])

        claim1 = _triage(True).model_copy(update={"handle": "drmarkhyman", "claim_query": "blood test panels"})
        claim2 = _triage(True).model_copy(update={"handle": "drmarkhyman", "claim_query": "best dog walking routes"})

        r1 = option_c.run_option_c(claim1, use_cache=True, run_research_fn=fake_research, verify_fn=fake_verify)
        r2 = option_c.run_option_c(claim2, use_cache=True, run_research_fn=fake_research, verify_fn=fake_verify)

        self.assertTrue(r1["shown"])
        self.assertFalse(r2["shown"])
        self.assertEqual(len(seen_prompts), 2)
        self.assertIn("Public ties found earlier", seen_prompts[1])
        self.assertIn("Function Health", seen_prompts[1])

    def test_stage2_cache_never_caches_errors_and_respects_ttl_and_disable(self) -> None:
        option_c.clear_stage2_cache()
        self.addCleanup(option_c.clear_stage2_cache)
        calls = 0

        def fake_research(sys_p: str, user_p: str):
            nonlocal calls
            calls += 1
            return (
                {
                    "level": 3,
                    "badge": "TestLab co-founder",
                    "takeaway": "Example Voice co-founded TestLab.",
                    "receipts": [{"url": "https://example.org/about", "title": "About"}],
                },
                {"https://example.org/about": "Example Voice co-founded TestLab."},
            )

        verdicts = [
            VerificationResult(supported=False, status="error", reason="timeout"),
            VerificationResult(supported=True, status="approved", reason="ok", verified_urls=["https://example.org/about"]),
            VerificationResult(supported=True, status="approved", reason="ok", verified_urls=["https://example.org/about"]),
        ]
        now = [1000.0]
        with patch.object(option_c.time, "monotonic", side_effect=lambda: now[0]):
            r_err = option_c.run_option_c(_triage(True), use_cache=True, run_research_fn=fake_research, verify_fn=lambda **kw: verdicts.pop(0))
            self.assertEqual(r_err["outcome"], "verify_error")
            self.assertEqual(calls, 1)

            # Error was not cached, so next call runs fresh and caches the approved result.
            r_ok = option_c.run_option_c(_triage(True), use_cache=True, run_research_fn=fake_research, verify_fn=lambda **kw: verdicts.pop(0))
            self.assertTrue(r_ok["shown"])
            self.assertEqual(calls, 2)

            # use_cache=False bypasses cache even within TTL.
            r_bypass = option_c.run_option_c(_triage(True), use_cache=False, run_research_fn=fake_research, verify_fn=lambda **kw: verdicts.pop(0))
            self.assertTrue(r_bypass["shown"])
            self.assertEqual(calls, 3)

            # Within TTL, cached hit.
            r_hit = option_c.run_option_c(_triage(True), use_cache=True, run_research_fn=fake_research, verify_fn=lambda **kw: (_ for _ in ()).throw(AssertionError("should hit cache")))
            self.assertTrue(r_hit["shown"])
            self.assertEqual(calls, 3)

            # Past 7-day TTL, evicted.
            now[0] += option_c.STAGE2_CACHE_TTL_SECONDS + 1
            r_exp = option_c.run_option_c(
                _triage(True), use_cache=True, run_research_fn=fake_research,
                verify_fn=lambda **kw: VerificationResult(supported=True, status="approved", reason="fresh", verified_urls=["https://example.org/about"]),
            )
            self.assertTrue(r_exp["shown"])
            self.assertEqual(calls, 4)

    def test_stage2_cache_never_caches_unverified_source_or_transient_fetch_failures(self) -> None:
        option_c.clear_stage2_cache()
        self.addCleanup(option_c.clear_stage2_cache)

        def fake_research(sys_p: str, user_p: str):
            return (
                {
                    "level": 3,
                    "badge": "TestLab co-founder",
                    "takeaway": "Example Voice co-founded TestLab.",
                    "receipts": [{"url": "https://example.org/about", "title": "About"}],
                },
                {"https://example.org/about": "Example Voice co-founded TestLab."},
            )

        # Case A: unverified_source (HTTP 503 with no fallback) must NOT be cached.
        calls_a = 0
        seq_a = [
            VerificationResult(
                supported=False, status="unverified_source", reason="HTTP 503",
                fetches=[{"url": "https://example.org/about", "ok": False, "source": "live_fetch", "http_status": 503, "error": "HTTP 503"}],
            ),
            VerificationResult(
                supported=True, status="approved", reason="recovered",
                verified_urls=["https://example.org/about"],
            ),
        ]

        def research_a(sys_p: str, user_p: str):
            nonlocal calls_a
            calls_a += 1
            return fake_research(sys_p, user_p)

        triage_a = _triage(True).model_copy(update={"claim_query": "case a outage"})
        r_a1 = option_c.run_option_c(triage_a, use_cache=True, run_research_fn=research_a, verify_fn=lambda **kw: seq_a.pop(0))
        r_a2 = option_c.run_option_c(triage_a, use_cache=True, run_research_fn=research_a, verify_fn=lambda **kw: seq_a.pop(0))
        self.assertFalse(r_a1["shown"])
        self.assertTrue(r_a2["shown"])
        self.assertEqual(calls_a, 2)

        # Case B: status="rejected" backed by a timed-out fetch must NOT be cached.
        calls_b = 0
        seq_b = [
            VerificationResult(
                supported=False, status="rejected", reason="Source timed out",
                fetches=[{"url": "https://example.org/about", "ok": False, "source": "live_fetch", "http_status": None, "error": "timed out"}],
            ),
            VerificationResult(
                supported=True, status="approved", reason="recovered",
                verified_urls=["https://example.org/about"],
            ),
        ]

        def research_b(sys_p: str, user_p: str):
            nonlocal calls_b
            calls_b += 1
            return fake_research(sys_p, user_p)

        triage_b = _triage(True).model_copy(update={"claim_query": "case b timeout"})
        r_b1 = option_c.run_option_c(triage_b, use_cache=True, run_research_fn=research_b, verify_fn=lambda **kw: seq_b.pop(0))
        r_b2 = option_c.run_option_c(triage_b, use_cache=True, run_research_fn=research_b, verify_fn=lambda **kw: seq_b.pop(0))
        self.assertFalse(r_b1["shown"])
        self.assertTrue(r_b2["shown"])
        self.assertEqual(calls_b, 2)

        # Case C: genuine rejection on a loaded HTTP 200 page IS cached.
        calls_c = 0

        def research_c(sys_p: str, user_p: str):
            nonlocal calls_c
            calls_c += 1
            return fake_research(sys_p, user_p)

        triage_c = _triage(True).model_copy(update={"claim_query": "case c real rejection"})
        genuine_reject = VerificationResult(
            supported=False, status="rejected", reason="Source does not prove claim",
            fetches=[{"url": "https://example.org/about", "ok": True, "source": "live_fetch", "http_status": 200, "error": None}],
        )
        r_c1 = option_c.run_option_c(triage_c, use_cache=True, run_research_fn=research_c, verify_fn=lambda **kw: genuine_reject)
        r_c2 = option_c.run_option_c(
            triage_c, use_cache=True, run_research_fn=research_c,
            verify_fn=lambda **kw: (_ for _ in ()).throw(AssertionError("should hit cached rejection")),
        )
        self.assertFalse(r_c1["shown"])
        self.assertFalse(r_c2["shown"])
        self.assertEqual(calls_c, 1)

    def test_creator_cache_expires_old_ties_and_pages_individually(self) -> None:
        option_c.clear_stage2_cache()
        self.addCleanup(option_c.clear_stage2_cache)
        seen_prompts: list[str] = []
        seen_cached_pages: list[dict[str, str]] = []
        day = 86400.0
        now = [1000.0]

        def research_a(sys_p: str, user_p: str):
            seen_prompts.append(user_p)
            return (
                {
                    "level": 3,
                    "badge": "Tie A",
                    "takeaway": "Co-founded Alpha Corp.",
                    "tie_category": "ownership_equity",
                    "receipts": [{"url": "https://example.org/a", "title": "Alpha"}],
                },
                {"https://example.org/a": "Page A text"},
            )

        def research_b(sys_p: str, user_p: str):
            seen_prompts.append(user_p)
            return (
                {
                    "level": 3,
                    "badge": "Tie B",
                    "takeaway": "Advisor to Beta Labs.",
                    "tie_category": "ownership_equity",
                    "receipts": [{"url": "https://example.org/b", "title": "Beta"}],
                },
                {"https://example.org/b": "Page B text"},
            )

        def research_c(sys_p: str, user_p: str):
            seen_prompts.append(user_p)
            return (
                {
                    "level": 3,
                    "badge": "Tie C",
                    "takeaway": "Speaker at Gamma Summit.",
                    "tie_category": "ownership_equity",
                    "receipts": [{"url": "https://example.org/c", "title": "Gamma"}],
                },
                {"https://example.org/c": "Page C text"},
            )

        def make_verify(expected_url: str):
            def _v(**kw: Any) -> VerificationResult:
                seen_cached_pages.append(dict(kw.get("cached_pages") or {}))
                return VerificationResult(supported=True, status="approved", reason="ok", verified_urls=[expected_url])
            return _v

        with patch.object(option_c.time, "monotonic", side_effect=lambda: now[0]):
            c1 = _triage(True).model_copy(update={"handle": "creatorx", "claim_query": "claim one"})
            c2 = _triage(True).model_copy(update={"handle": "creatorx", "claim_query": "claim two"})
            c3 = _triage(True).model_copy(update={"handle": "creatorx", "claim_query": "claim three"})

            option_c.run_option_c(c1, use_cache=True, run_research_fn=research_a, verify_fn=make_verify("https://example.org/a"))
            now[0] += 6 * day
            option_c.run_option_c(c2, use_cache=True, run_research_fn=research_b, verify_fn=make_verify("https://example.org/b"))
            now[0] += 2 * day  # 8 days after A (expired), 2 days after B (still fresh)
            option_c.run_option_c(c3, use_cache=True, run_research_fn=research_c, verify_fn=make_verify("https://example.org/c"))

        third_prompt = seen_prompts[2]
        third_pages = seen_cached_pages[2]
        self.assertIn("Tie B", third_prompt)
        self.assertNotIn("Tie A", third_prompt)
        self.assertIn("https://example.org/b", third_pages)
        self.assertNotIn("https://example.org/a", third_pages)


if __name__ == "__main__":
    unittest.main()
