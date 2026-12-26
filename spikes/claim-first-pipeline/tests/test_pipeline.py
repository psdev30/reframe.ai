"""Offline unit tests for schemas, web search filters, registries, and LLM client."""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import llm  # noqa: E402
from registries import (  # noqa: E402
    can_query_openfec,
    fetch_senate_lda,
    is_matching_lda_client,
    pick_lda_spend_report,
    resolve_lda_full_name,
    select_unique_npi,
)
from schemas import normalize_handle  # noqa: E402
from web_search import is_banned_domain  # noqa: E402


class TestSharedHelpers(unittest.TestCase):
    def test_normalize_handle_collab(self) -> None:
        self.assertEqual(normalize_handle("@drdrewpinsky and 1 others"), "drdrewpinsky")
        self.assertEqual(normalize_handle("  @phrma\u00a0and\u00a0other "), "phrma")
        self.assertEqual(normalize_handle("officialbenshapiro"), "officialbenshapiro")

    def test_facebook_threads_and_gossip_domains_are_banned(self) -> None:
        for url in (
            "https://www.facebook.com/reel/123",
            "https://fb.com/watch/?v=123",
            "https://www.threads.net/@user/post/abc",
            "https://www.reddit.com/r/news/1",
            "https://tmz.com/article",
        ):
            self.assertTrue(is_banned_domain(url), f"Expected banned: {url}")
        self.assertFalse(is_banned_domain("https://www.reuters.com/world/"))

    def test_exa_search_uses_bearer_auth_and_filters_banned_domains(self) -> None:
        import web_search

        fake_raw = {
            "results": [
                {"title": "Reddit Post", "url": "https://www.reddit.com/r/news/1", "highlights": ["gossip"]},
                {"title": "Reuters", "url": "https://www.reuters.com/article", "highlights": ["Fact one.", "Fact two."]},
            ]
        }
        with (
            patch.dict(os.environ, {"EXA_API_KEY": "exa-test-key"}, clear=True),
            patch.object(llm, "post_json_with_retry", return_value=fake_raw) as post,
        ):
            results = web_search.search("example query")
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer exa-test-key"})
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["url"], "https://www.reuters.com/article")
        self.assertIn("Fact one.", results[0]["text"])
        self.assertIn("Fact two.", results[0]["text"])


class TestRegistryDisambiguation(unittest.TestCase):
    def test_multi_npi_ambiguous_skipped_without_hint(self) -> None:
        candidates = [
            {"number": "1111111111", "addresses": [{"state": "CA"}], "taxonomies": [{"desc": "Internal Medicine"}]},
            {"number": "2222222222", "addresses": [{"state": "NY"}], "taxonomies": [{"desc": "Dermatology"}]},
        ]
        npi, status = select_unique_npi(candidates)
        self.assertIsNone(npi)
        self.assertEqual(status, "ambiguous_skipped")

    def test_multi_npi_narrowed_by_state_and_specialty(self) -> None:
        candidates = [
            {"number": "1111111111", "addresses": [{"state": "CA"}], "taxonomies": [{"desc": "Internal Medicine"}]},
            {"number": "2222222222", "addresses": [{"state": "CA"}], "taxonomies": [{"desc": "Dermatology"}]},
        ]
        npi, status = select_unique_npi(candidates, state_hint="CA", specialty_hint="Internal")
        self.assertEqual(npi, "1111111111")
        self.assertEqual(status, "hit")

    def test_openfec_gate_blocks_name_only(self) -> None:
        self.assertFalse(can_query_openfec("John Smith", None, None))
        self.assertFalse(can_query_openfec("Madonna", "CA", "Maverick"))
        self.assertTrue(can_query_openfec("Aaron Parnas", "FL", None))
        self.assertTrue(can_query_openfec("Ben Shapiro", None, "The Daily Wire"))

    def test_senate_lda_exact_client_matching(self) -> None:
        self.assertFalse(is_matching_lda_client("Heritage Foundation", "HISPANIC HERITAGE FOUNDATION"))
        self.assertTrue(is_matching_lda_client("Heritage Foundation", "The Heritage Foundation"))
        self.assertTrue(is_matching_lda_client("Heritage Foundation", "HERITAGE FOUNDATION INC"))
        self.assertTrue(is_matching_lda_client("PhRMA", "PHRMA"))
        self.assertFalse(is_matching_lda_client("PhRMA", "PHRMA COALITION OF TEXAS"))


def _lda_row(registrant: str, period: str = "first_quarter", **fields: object) -> dict:
    return {
        "registrant": {"name": registrant},
        "client": {"name": "ACME TRADE GROUP"},
        "filing_period": period,
        "income": None,
        "expenses": None,
        "dt_posted": "2025-04-20",
        "filing_document_url": "https://lda.gov/filings/default/",
        **fields,
    }


class TestSenateLdaRegistries(unittest.TestCase):
    ORG = "Acme Trade Group"

    def test_uses_latest_self_filed_report_and_never_sums(self) -> None:
        rows = [
            _lda_row("OUTSIDE FIRM LLC", "fourth_quarter", income="50000.00"),
            _lda_row(self.ORG, "second_quarter", expenses="900000.00"),
            _lda_row(self.ORG, "third_quarter", expenses="100000.00", dt_posted="2025-10-20"),
            _lda_row(self.ORG, "third_quarter", expenses="120000.00", dt_posted="2025-11-02"),
        ]
        self.assertEqual(pick_lda_spend_report(self.ORG, rows)["expenses"], "120000.00")
        self.assertIsNone(pick_lda_spend_report(self.ORG, rows[:1]))

    def _fetch(self, own: list[dict], every: list[dict]) -> dict:
        def fake_get(url: str, timeout: float) -> dict:
            return {"results": own if "registrant_name=" in url else every}

        with patch("registries._http_get_json", side_effect=fake_get):
            return fetch_senate_lda([self.ORG])["data"][0]

    def test_amount_and_receipt_come_from_the_same_filing(self) -> None:
        own = _lda_row(self.ORG, "fourth_quarter", expenses="8410000.00", filing_document_url="https://lda.gov/own/")
        match = self._fetch([own], [_lda_row("OUTSIDE FIRM LLC", income="50000.00")])
        self.assertEqual(match["lobbying_spend_usd"], 8410000.0)
        self.assertEqual(match["spend_period"], "Q4 2025")
        self.assertEqual(match["filing_document_url"], "https://lda.gov/own/")

    def test_topics_come_from_the_cited_filing(self) -> None:
        def areas(*names: str) -> list[dict]:
            return [{"general_issue_code_display": name, "description": "S. 1: Some Act of 2019"} for name in names]

        own = _lda_row(
            self.ORG,
            "fourth_quarter",
            expenses="8410000.00",
            lobbying_activities=[
                None,
                *areas("Health Issues", "Trade (domestic/foreign)", "Health Issues", "Sales (retail) Tax"),
            ],
        )
        match = self._fetch([own], [_lda_row("OUTSIDE FIRM LLC", income="1.00", lobbying_activities=areas("Tobacco"))])
        self.assertEqual(match["topics"], ["Health Issues", "Trade", "Sales (retail) Tax"])
        no_topics = _lda_row(self.ORG, expenses="1.00")
        self.assertEqual(self._fetch([no_topics], [no_topics])["topics"], [])

    def test_no_amount_without_self_filed_report(self) -> None:
        registration = _lda_row("OUTSIDE FIRM LLC")
        report = _lda_row("OUTSIDE FIRM LLC", income="50000.00", filing_document_url="https://lda.gov/report/")
        match = self._fetch([], [registration, report])
        self.assertIsNone(match["lobbying_spend_usd"])
        self.assertEqual(match["filing_document_url"], "https://lda.gov/report/")

    def test_full_name_needs_acronym_and_two_agreeing_registrants(self) -> None:
        phrma = "PHARMACEUTICAL RESEARCH AND MANUFACTURERS OF AMERICA"

        def rows(*pairs: tuple[str, str]) -> list[dict]:
            return [_lda_row(firm, client={"name": client}) for firm, client in pairs]

        two = rows(("FIRM A", f"{phrma} (PHRMA)"), ("FIRM B", f"{phrma} (PHRMA)"))
        self.assertEqual(resolve_lda_full_name("PhRMA", two), phrma)
        self.assertIsNone(resolve_lda_full_name("PhRMA", two[:1]))
        self.assertIsNone(resolve_lda_full_name("PhRMA", [two[0], two[0]]))
        self.assertIsNone(
            resolve_lda_full_name("Meta", rows(("FIRM A", "MERCURY STRATEGIES (META)"), ("FIRM B", "MERCURY STRATEGIES (META)")))
        )
        ambiguous = rows(
            ("FIRM A", "AMERICAN MEDICAL ASSOCIATION (AMA)"),
            ("FIRM B", "AMERICAN MEDICAL ASSOCIATION (AMA)"),
            ("FIRM C", "AMERICAN MARKETING ASSOCIATION (AMA)"),
        )
        self.assertIsNone(resolve_lda_full_name("AMA", ambiguous))


class TestGeminiPayloads(unittest.TestCase):
    def test_stage1_payload_omits_temperature_and_sets_minimal_thinking(self) -> None:
        payload = llm.build_gemini_stage1_payload("classify this")
        cfg = payload["generationConfig"]
        self.assertNotIn("temperature", cfg)
        self.assertEqual(cfg["thinkingConfig"]["thinkingLevel"], "MINIMAL")
        self.assertEqual(cfg["responseMimeType"], "application/json")

    def test_extract_gemini_text_skips_thought_parts(self) -> None:
        fake_response = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"thought": True, "text": "internal reasoning noise"},
                            {"text": '{"level": 0, "badge": null}'},
                        ]
                    }
                }
            ]
        }
        self.assertEqual(llm.extract_gemini_text(fake_response), '{"level": 0, "badge": null}')


class TestGroqClient(unittest.TestCase):
    def test_build_groq_payload_json_mode_and_reasoning_effort(self) -> None:
        payload = llm.build_groq_payload(
            model="openai/gpt-oss-20b",
            system_prompt="rules",
            user_prompt="classify",
            max_completion_tokens=512,
            reasoning_effort="low",
        )
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(payload["reasoning_effort"], "low")
        self.assertNotIn("reasoning_format", payload)
        self.assertEqual(payload["max_completion_tokens"], 512)
        self.assertEqual(payload["messages"][0]["role"], "system")
        self.assertEqual(payload["messages"][1]["role"], "user")

    def test_parse_json_response_strips_markdown_fences(self) -> None:
        fenced = '```json\n{"level": 1, "badge": "Rally appearance"}\n```'
        parsed = llm.parse_json_response(fenced)
        self.assertEqual(parsed["level"], 1)
        self.assertEqual(parsed["badge"], "Rally appearance")

    def test_call_llm_json_errors_cleanly_without_groq_key(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                llm.call_llm_json("groq", None, "sys", "user")
            self.assertIn("GROQ_API_KEY", str(ctx.exception))


class TestQuota(unittest.TestCase):
    def test_live_lookup_does_not_sit_out_a_rate_limit(self) -> None:
        def limited(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "limit", {"Retry-After": "7"}, io.BytesIO(b"{}"))

        with patch.object(llm.urllib.request, "urlopen", limited), patch.object(llm.time, "sleep") as sleep:
            with self.assertRaises(llm.QuotaError):
                llm.post_json_with_retry("https://x.test", {}, {}, wait_for_quota=False)
            sleep.assert_not_called()

    def post(self, *replies, wait_for_quota: bool = False):
        self.sent, waiting = [], list(replies)

        def server(req, timeout):
            self.sent.append(req.data)
            answer = waiting.pop(0)
            if isinstance(answer, dict):
                return io.BytesIO(json.dumps(answer).encode())
            raise urllib.error.HTTPError(req.full_url, answer[0], "error", {}, io.BytesIO(answer[1].encode()))

        with patch.object(llm.urllib.request, "urlopen", server), patch.object(llm.time, "sleep") as self.sleep:
            return llm.post_json_with_retry("https://x.test", {"a": 1}, {}, wait_for_quota=wait_for_quota)

    UNREADABLE = (
        400,
        json.dumps(
            {
                "error": {
                    "message": "Parsing failed. The model generated output that could not be parsed.",
                    "type": "invalid_request_error",
                    "code": "output_parse_failed",
                    "failed_generation": "We have a result " + "x" * 600,
                }
            }
        ),
    )

    def test_unreadable_reply_is_asked_for_again_at_once(self) -> None:
        for wait_for_quota in (False, True):
            self.assertEqual(self.post(self.UNREADABLE, {"ok": 1}, wait_for_quota=wait_for_quota), {"ok": 1})
            self.assertEqual(self.sent, [b'{"a": 1}'] * 2)
            self.sleep.assert_not_called()

    def test_unreadable_reply_is_asked_for_again_only_once(self) -> None:
        for wait_for_quota in (False, True):
            with self.assertRaisesRegex(RuntimeError, "output_parse_failed"):
                self.post(self.UNREADABLE, self.UNREADABLE, {"ok": 1}, wait_for_quota=wait_for_quota)
            self.assertEqual(len(self.sent), 2)

    def test_rate_limit_on_the_second_try_still_counts_as_quota(self) -> None:
        with self.assertRaises(llm.QuotaError):
            self.post(self.UNREADABLE, (429, "{}"), {"ok": 1})
        self.assertEqual(len(self.sent), 2)

    def test_rate_limit_with_a_strange_body_still_counts_as_quota(self) -> None:
        with self.assertRaises(llm.QuotaError):
            self.post((429, "[" * 200_000))

    def test_other_errors_are_not_asked_again(self) -> None:
        bodies = (
            '{"error": {"message": "See \'failed_generation\'"}}',
            '[{"error": {"message": "bad key"}}]',
            '{"error": "failed_generation"}',
            "not json",
            "",
            "null",
        )
        for status, body in [(400, body) for body in bodies] + [(500, self.UNREADABLE[1])]:
            with self.assertRaises(RuntimeError):
                self.post((status, body), {"ok": 1})
            self.assertEqual(len(self.sent), 1, body)

    def test_used_up_credit_counts_as_quota(self) -> None:
        def broke(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 402, "credits", {}, io.BytesIO(b"{}"))

        with patch.object(llm.urllib.request, "urlopen", broke), self.assertRaises(llm.QuotaError):
            llm.post_json_with_retry("https://x.test", {}, {}, wait_for_quota=False)


class TestModelChoice(unittest.TestCase):
    def test_gemini_lookups_use_the_cheap_model(self) -> None:
        with patch.object(llm, "post_json_with_retry", return_value={"choices": [{"message": {}}]}) as post:
            llm.chat_with_tools("gemini", None, [], [])
        self.assertEqual(post.call_args.args[1]["model"], "gemini-3.5-flash-lite")


class TestRefusals(unittest.TestCase):
    NETWORK = (403, '{"error":{"message":"Access denied. Please check your network settings."}}')

    def answer(self, reply):
        self.asked = []

        def server(req, timeout):
            self.asked.append(req)
            if isinstance(reply, Exception):
                raise reply
            if reply[0] == 200:
                return io.BytesIO(reply[1].encode())
            raise urllib.error.HTTPError(req.full_url, reply[0], "error", {}, io.BytesIO(reply[1].encode()))

        return patch.object(llm.urllib.request, "urlopen", server)

    def test_a_lookup_says_what_kind_of_refusal_it_was(self) -> None:
        for reply, kind in (
            (self.NETWORK, llm.NetworkRefusedError),
            ((401, "{}"), llm.KeyRefusedError),
            ((403, "{}"), llm.KeyRefusedError),
            ((400, '{"error":{"message":"API key not valid."}}'), llm.KeyRefusedError),
        ):
            with self.answer(reply), self.assertRaises(kind):
                llm.post_json_with_retry("https://x.test", {}, {}, wait_for_quota=False)

    def test_checks_a_service_without_asking_its_model_anything(self) -> None:
        with patch.dict(llm.os.environ, {"GROQ_API_KEY": "k", "GEMINI_API_KEY": "k"}):
            for provider in ("groq", "gemini"):
                for reply, state in (
                    ((200, "{}"), "reachable"),
                    (self.NETWORK, "network_refused"),
                    ((401, "{}"), "key_refused"),
                    ((429, "{}"), "reachable"),
                    ((500, "{}"), "no_answer"),
                    (TimeoutError(), "no_answer"),
                    (urllib.error.URLError("down"), "no_answer"),
                ):
                    with self.answer(reply):
                        self.assertEqual(llm.check_service(provider), state)
                    self.assertEqual([req.get_method() for req in self.asked], ["GET"])
                    self.assertIn("/models", self.asked[0].full_url)


class TestStage1DualSummary(unittest.TestCase):
    def test_optional_transcript_summary_omitted_when_none_and_capped(self) -> None:
        from pydantic import ValidationError
        from schemas import Stage1TriageOutput

        base = dict(
            should_investigate=True,
            trigger_reason="claim_detected",
            trigger_time_sec=2.5,
            handle="example",
            display_name="Example",
            domain="health_pharma",
            claim_query="blood test recommendations",
        )
        t_none = Stage1TriageOutput(**base)
        dumped_none = t_none.model_dump(mode="json")
        self.assertNotIn("transcript_summary", dumped_none)
        self.assertEqual(len(dumped_none), 11)

        t_blank = Stage1TriageOutput(**base, transcript_summary="   ")
        self.assertIsNone(t_blank.transcript_summary)
        self.assertNotIn("transcript_summary", t_blank.model_dump(mode="json"))

        t_with = Stage1TriageOutput(**base, transcript_summary="  Speaker promotes routine lab panels.  ")
        self.assertEqual(t_with.transcript_summary, "Speaker promotes routine lab panels.")
        self.assertEqual(t_with.model_dump(mode="json")["transcript_summary"], "Speaker promotes routine lab panels.")

        with self.assertRaises(ValidationError):
            Stage1TriageOutput(**base, transcript_summary="x" * 601)


if __name__ == "__main__":
    unittest.main()
