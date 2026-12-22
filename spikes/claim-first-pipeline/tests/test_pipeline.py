"""Offline deterministic unit tests for Reframe's Claim-First Two-Stage Pipeline."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parents[1]
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

import os
from unittest.mock import patch

from registries import (
    can_query_openfec,
    fetch_senate_lda,
    is_matching_lda_client,
    pick_lda_spend_report,
    resolve_lda_full_name,
    select_unique_npi,
)
from schemas import CCChunk, Receipt, ReelCaptureInput, Stage1TriageOutput, Stage2Verdict
from search import parse_google_news_rss, search_web
from stage1 import (
    _sanitize_gemini_query,
    build_gemini_stage1_payload,
    extract_gemini_text,
    normalize_handle,
    run_stage1,
)
from stage2 import build_gemini_stage2_payload, run_stage2
from validator import MANUAL_TAP_EMPTY_TAKEAWAY, validate_verdict


class TestPrivacyBoundary(unittest.TestCase):
    def test_raw_cc_never_leaks_into_stage1_output(self) -> None:
        raw_secret = "Secret unique transcript sentence about Ozempic weight loss drugs side effects"
        reel = ReelCaptureInput(
            reel_id="priv_1",
            handle="@dr_example",
            display_name="Dr. Example MD",
            caption_line_1="Important update…",
            cc_chunks=[CCChunk(t_sec=1.0, text=raw_secret)],
        )
        triage = run_stage1(reel, mode="heuristic")
        self.assertTrue(triage.should_investigate)
        dumped = triage.model_dump_json().lower()
        self.assertNotIn("secret unique transcript sentence", dumped)
        self.assertNotIn("cc_chunks", dumped)

    def test_sanitize_gemini_query_blocks_verbatim_overlap(self) -> None:
        source = "The onion has run out of headlines after JD Vance speech yesterday"
        leaked = "The onion has run out of headlines after JD Vance"
        sanitized = _sanitize_gemini_query(leaked, source, "politics_policy", ["JD Vance"])
        self.assertNotIn("onion has run out of", sanitized.lower())
        self.assertIn("JD Vance", sanitized)


class TestStage0FastPath(unittest.TestCase):
    def test_normalize_handle_collab(self) -> None:
        self.assertEqual(normalize_handle("@nightcapshow_\u00a0and 4 others"), "nightcapshow_")

    def test_ig_ad_stays_silent_unless_manual_tap(self) -> None:
        reel = ReelCaptureInput(
            reel_id="ad_1",
            handle="drinkag1",
            display_name="AG1",
            is_ad=True,
            caption_line_1="Foundational nutrition",
        )
        triage = run_stage1(reel)
        self.assertFalse(triage.should_investigate)
        self.assertEqual(triage.trigger_reason, "ig_ad")
        self.assertEqual(triage.trigger_time_sec, 0.0)
        verdict = run_stage2(triage, mode="offline")
        self.assertEqual(verdict.level, 0)
        self.assertIsNone(verdict.badge)
        self.assertEqual(verdict.validation_errors, [])

        # Manual tap still overrides disclosed-promo silence.
        manual = run_stage1(reel.model_copy(update={"manual_tap": True}))
        self.assertTrue(manual.should_investigate)
        self.assertEqual(manual.trigger_reason, "manual_tap")

    def test_hashtag_ad_disclosure(self) -> None:
        reel = ReelCaptureInput(
            reel_id="ad_tag",
            handle="creator1",
            display_name="Creator One",
            caption_line_1="Loving this blender #ad",
        )
        triage = run_stage1(reel)
        self.assertEqual(triage.trigger_reason, "in_post_disclosure")
        self.assertFalse(triage.should_investigate)

    def test_use_code_disclosure(self) -> None:
        reel = ReelCaptureInput(
            reel_id="code_1",
            handle="fitcreator",
            display_name="Fit Creator",
            caption_line_1="Use code SAVE20 at checkout!",
        )
        triage = run_stage1(reel)
        self.assertEqual(triage.trigger_reason, "in_post_disclosure")
        self.assertFalse(triage.should_investigate)

    def test_paid_partnership_brand_extraction(self) -> None:
        reel = ReelCaptureInput(
            reel_id="pp_1",
            handle="wellness_maya",
            display_name="Maya",
            caption_line_1="Paid partnership with AG1 for my morning routine",
        )
        triage = run_stage1(reel)
        self.assertEqual(triage.trigger_reason, "in_post_disclosure")
        self.assertEqual(triage.in_post_brand, "AG1")
        self.assertFalse(triage.should_investigate)

    def test_spoken_disclosure_in_cc_window(self) -> None:
        reel = ReelCaptureInput(
            reel_id="spoken_ad",
            handle="podcaster",
            display_name="Podcaster",
            caption_line_1="New episode out",
            cc_chunks=[CCChunk(t_sec=2.4, text="This video is sponsored by BetterHelp today.")],
        )
        triage = run_stage1(reel, cc_window_sec=5.0)
        self.assertEqual(triage.trigger_reason, "in_post_disclosure")
        self.assertEqual(triage.in_post_brand, "BetterHelp")
        self.assertEqual(triage.trigger_time_sec, 2.4)
        self.assertFalse(triage.should_investigate)

    def test_no_cc_empty_caption_stays_silent(self) -> None:
        reel = ReelCaptureInput(
            reel_id="nocc_1",
            handle="vincentchanco",
            display_name="Vincent Chanco",
            caption_line_1="See more",
            cc_chunks=[],
        )
        triage = run_stage1(reel)
        self.assertFalse(triage.should_investigate)
        self.assertEqual(triage.trigger_reason, "silent_no_cc")

    def test_manual_tap_overrides_no_cc_silence(self) -> None:
        reel = ReelCaptureInput(
            reel_id="manual_1",
            handle="small_bakery",
            display_name="Small Bakery",
            caption_line_1="Fresh loaves!",
            cc_chunks=[],
            manual_tap=True,
        )
        triage = run_stage1(reel)
        self.assertTrue(triage.should_investigate)
        self.assertEqual(triage.trigger_reason, "manual_tap")


class TestWordingValidator(unittest.TestCase):
    def _valid_verdict(self, **overrides) -> Stage2Verdict:
        base = dict(
            level=2,
            badge="Pharma payments",
            takeaway="Received $18,400 from Novo Nordisk (CMS Open Payments, 2025).",
            receipts=[
                Receipt(
                    title="CMS Open Payments",
                    source_type="cms_open_payments",
                    url="https://openpaymentsdata.cms.gov/search?keyword=1234567890",
                    date="2025",
                    detail="Verified NPI record.",
                )
            ],
            tie_category="medical_pharma",
            gate2_relevant=True,
            identity_resolved=True,
        )
        base.update(overrides)
        return Stage2Verdict(**base)

    def test_valid_verdict_passes(self) -> None:
        v = self._valid_verdict()
        errs = validate_verdict(v, allowed_urls={v.receipts[0].url})
        self.assertEqual(errs, [])

    def test_rejects_banned_words_all_4_categories(self) -> None:
        samples = [
            "Shilling for Big Pharma in 2025.",          # motive
            "Rumored deal with Brand X in 2025.",         # gossip
            "Creator may have a material connection (2025).",  # bureaucratic
            "Verified independent creator in 2025.",      # false clearance
        ]
        for text in samples:
            errs = validate_verdict(self._valid_verdict(takeaway=text))
            self.assertTrue(any(e.startswith("banned_phrase:") for e in errs), f"Expected ban error for: {text}")

    def test_rejects_badge_over_4_words(self) -> None:
        errs = validate_verdict(self._valid_verdict(badge="One two three four five"))
        self.assertIn("badge_word_count_invalid:5", errs)

    def test_rejects_gossip_domains(self) -> None:
        v = self._valid_verdict(
            receipts=[
                Receipt(
                    title="Reddit thread",
                    source_type="web",
                    url="https://www.reddit.com/r/news/comments/abc",
                    date="2025",
                    detail="User comment.",
                )
            ]
        )
        errs = validate_verdict(v)
        self.assertTrue(any("banned_domain:reddit.com" in e for e in errs))

    def test_rejects_hallucinated_url(self) -> None:
        v = self._valid_verdict()
        errs = validate_verdict(v, allowed_urls={"https://www.wikidata.org/wiki/Q1"})
        self.assertTrue(any(e.startswith("receipt[0].hallucinated_url:") for e in errs))

    def test_rejects_missing_date_and_year(self) -> None:
        v = self._valid_verdict(
            takeaway="Received payments from Novo Nordisk.",
            receipts=[
                Receipt(
                    title="CMS",
                    source_type="cms",
                    url="https://openpaymentsdata.cms.gov/search?keyword=123",
                    date="",
                    detail="Record.",
                )
            ],
        )
        errs = validate_verdict(v)
        self.assertIn("takeaway_missing_time_or_year", errs)
        self.assertIn("receipt[0].missing_date", errs)

    def test_level0_manual_tap_requires_exact_disclaimer(self) -> None:
        bad = Stage2Verdict(level=0, badge=None, takeaway="Looks clean!", receipts=[])
        errs = validate_verdict(bad, manual_tap=True)
        self.assertIn("level0_manual_tap_exact_disclaimer_required", errs)
        self.assertTrue(any("banned_phrase:takeaway:clean" == e for e in errs))

        good = Stage2Verdict(level=0, badge=None, takeaway=MANUAL_TAP_EMPTY_TAKEAWAY, receipts=[])
        self.assertEqual(validate_verdict(good, manual_tap=True), [])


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


class TestSenateLdaAmounts(unittest.TestCase):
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
        # A parenthetical that names an end client is not an acronym.
        self.assertIsNone(
            resolve_lda_full_name("Meta", rows(("FIRM A", "MERCURY STRATEGIES (META)"), ("FIRM B", "MERCURY STRATEGIES (META)")))
        )
        # Two orgs share the acronym: stay unresolved.
        ambiguous = rows(
            ("FIRM A", "AMERICAN MEDICAL ASSOCIATION (AMA)"),
            ("FIRM B", "AMERICAN MEDICAL ASSOCIATION (AMA)"),
            ("FIRM C", "AMERICAN MARKETING ASSOCIATION (AMA)"),
        )
        self.assertIsNone(resolve_lda_full_name("AMA", ambiguous))

    def test_offline_wording_passes_validator(self) -> None:
        from stage2 import _offline_synthesize

        triage = Stage1TriageOutput(
            should_investigate=True,
            trigger_reason="claim_detected",
            trigger_time_sec=1.0,
            handle="acme",
            display_name="Acme",
            is_ad=False,
            domain="politics_policy",
            claim_query="drug pricing bill",
        )
        base = {"client_name": "ACME", "years": [2025], "filing_document_url": "https://lda.gov/own/"}
        for spend, period, expected in (
            (8410000.0, "Q4 2025", "ACME reported $8.4M in lobbying expenses for Q4 2025 (Senate LDA, 2025)."),
            (None, None, "ACME is a named client in federal lobbying filings (Senate LDA, 2025)."),
        ):
            match = {**base, "lobbying_spend_usd": spend, "spend_period": period}
            verdict = _offline_synthesize(triage, {"sources": {"senate_lda": {"data": [match]}}})
            self.assertEqual(verdict.takeaway, expected)
            self.assertEqual(validate_verdict(verdict), [])

    def _live_verdict(self, handle: str, takeaway: str, receipts: list[dict]) -> Stage2Verdict:
        """Run live synthesis with a canned model answer and one Senate filing as evidence."""
        from stage2 import _llm_synthesize

        filing = {
            "query_org": "PhRMA", "client_name": "PHRMA", "years": [2025], "lobbying_spend_usd": 8410000.0,
            "spend_period": "Q4 2025", "filing_document_url": "https://lda.gov/own/",
        }
        triage = Stage1TriageOutput(
            should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=1.0, handle=handle,
            display_name=handle, is_ad=False, domain="health_pharma", claim_query="drug prices",
        )
        answer = {"level": 2, "badge": "Pharma lobby", "takeaway": takeaway, "gate2_relevant": True,
                  "tie_category": "institutional_lobbying", "identity_resolved": True, "receipts": receipts}
        with patch("stage2.call_llm_json", return_value=answer):
            return _llm_synthesize(triage, {"sources": {"senate_lda": {"data": [filing]}}}, {}, set())[0]

    def test_lobbying_wording_comes_from_the_filing(self) -> None:
        lda = {"title": "x", "url": "https://lda.gov/own/", "date": "2025", "detail": "Shows its influence on policy."}
        summary = "reported $8.4M in lobbying expenses for Q4 2025"

        own = self._live_verdict("phrma", "PhRMA spent $8,410,000 in Q4 2025, influencing healthcare policy.", [lda])
        self.assertEqual(own.badge, "Lobbies Congress")
        self.assertEqual(own.takeaway, f"PhRMA {summary} (Senate LDA, 2025).")
        self.assertEqual(own.receipts[0].detail, f"PHRMA {summary}.")
        self.assertEqual(validate_verdict(own), [])

        # Someone else's tie to the filer must survive; only the unproven ending goes.
        person = self._live_verdict("jane", "Fellow at PhRMA (2022–present), influencing $1.5M policy.", [lda])
        self.assertEqual(person.badge, "Pharma lobby")
        self.assertEqual(person.takeaway, "Fellow at PhRMA (2022–present).")

        for wording, expected in (
            ("Think tank founded in 1973 influencing policy debates.", "Think tank founded in 1973."),
            ("Filed lobbying reports for 2023, showing its role in policy influence.", "Filed lobbying reports for 2023."),
            ("Has a role in influencing policy (2025).", "Has a role in influencing policy (2025)."),  # Left to the validator.
        ):
            self.assertEqual(self._live_verdict("jane", wording, [lda]).takeaway, expected)

        news = {"title": "How PhRMA influences Congress", "url": "https://apnews.com/a", "date": "2026",
                "detail": "PhRMA sued CMS, reflecting its active role in influencing drug pricing."}
        mixed = self._live_verdict("phrma", "PhRMA sued CMS over drug prices in 2026.", [news, lda])
        self.assertEqual(mixed.takeaway, "PhRMA sued CMS over drug prices in 2026.")
        self.assertEqual(mixed.receipts[0].detail, "PhRMA sued CMS.")
        self.assertEqual(validate_verdict(mixed), [])

    def test_validator_rejects_unproven_effects(self) -> None:
        def errors(takeaway: str) -> list[str]:
            receipt = Receipt(title="AP", source_type="news", url="https://apnews.com/a", date="2025", detail="")
            return validate_verdict(Stage2Verdict(
                level=2, badge="Lobbies Congress", takeaway=takeaway, receipts=[receipt],
                tie_category="institutional_lobbying", gate2_relevant=True, identity_resolved=True))

        for bad in ("Acme influenced health policy in 2025.", "Acme swayed votes in 2025.",
                    "Acme shaped federal drug policy in 2025."):
            self.assertEqual(errors(bad), ["unproven_effect:takeaway"], bad)
        for ok in ("Co-founder of Influence Media (2019–present).", "Paid influencer for Acme in 2025.",
                   "Owns a body shaping brand (2025)."):
            self.assertEqual(errors(ok), [], ok)

    def test_validator_rejects_money_paid_to_congress(self) -> None:
        def errors(takeaway: str) -> list[str]:
            return validate_verdict(
                Stage2Verdict(
                    level=2,
                    badge="Lobbies Congress",
                    takeaway=takeaway,
                    receipts=[Receipt(title="LDA", source_type="senate_lda", url="https://lda.gov/x/", date="2025", detail="")],
                    tie_category="institutional_lobbying",
                    gate2_relevant=True,
                    identity_resolved=True,
                )
            )

        for bad in (
            "PhRMA reported $656,500 in lobbying payments to the Senate in 2025.",
            "Acme paid $2M to Congress in 2025.",
            "Acme reported payments of $2M to U.S. lawmakers in 2025.",
        ):
            self.assertTrue(errors(bad), bad)
        for ok in (
            "Acme reported $8.4M in lobbying expenses for Q4 2025.",
            "Org X spent $380K lobbying Congress on energy policy (Senate LDA, 2025).",
            "Gave $3,300 to Senate candidate Jane Roe (FEC, 2025).",
        ):
            self.assertEqual(errors(ok), [], ok)


class TestEvalScoring(unittest.TestCase):
    def test_wide_open_bands_are_not_scored(self) -> None:
        from eval import _has_known_level

        self.assertTrue(_has_known_level(0, 0))
        self.assertTrue(_has_known_level(2, 3))
        self.assertFalse(_has_known_level(0, 3))


class TestSearchAdapter(unittest.TestCase):
    def test_google_news_rss_filters_gossip_domains(self) -> None:
        rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>Mason Rudolph appears at rally - AP News</title>
            <link>https://news.google.com/rss/articles/ap1</link>
            <pubDate>Sun, 27 Oct 2024 12:00:00 GMT</pubDate>
            <description>Event coverage.</description>
            <source url="https://apnews.com">AP News</source>
          </item>
          <item>
            <title>Rumor spotted online - TMZ</title>
            <link>https://news.google.com/rss/articles/tmz1</link>
            <pubDate>Mon, 28 Oct 2024 12:00:00 GMT</pubDate>
            <description>Tabloid blurb.</description>
            <source url="https://www.tmz.com">TMZ</source>
          </item>
          <item>
            <title>Reddit thread explodes - Reddit</title>
            <link>https://news.google.com/rss/articles/rd1</link>
            <pubDate>Tue, 29 Oct 2024 12:00:00 GMT</pubDate>
            <description>Forum chatter.</description>
            <source url="https://www.reddit.com">Reddit</source>
          </item>
          <item>
            <title>Manufacturing speech recap - Reuters</title>
            <link>https://news.google.com/rss/articles/r1</link>
            <pubDate>Wed, 30 Oct 2024 12:00:00 GMT</pubDate>
            <description>Wire report.</description>
            <source url="https://www.reuters.com">Reuters</source>
          </item>
        </channel></rss>"""
        results, filtered = parse_google_news_rss(rss_xml)
        self.assertEqual(filtered, 2)
        self.assertEqual(len(results), 2)
        self.assertEqual([r["publisher"] for r in results], ["AP News", "Reuters"])
        self.assertEqual(results[0]["title"], "Mason Rudolph appears at rally")

    def test_paid_search_providers_error_cleanly_without_keys(self) -> None:
        triage = Stage1TriageOutput(
            should_investigate=True,
            trigger_reason="claim_detected",
            trigger_time_sec=3.2,
            handle="rudolph2mason",
            display_name="Mason Rudolph",
            domain="politics_policy",
            claim_query="US manufacturing policy",
            mentioned_entities=["Pennsylvania"],
        )
        with patch.dict(os.environ, {}, clear=True):
            for provider, expected_env in (
                ("serper", "SERPER_API_KEY"),
                ("perplexity", "PERPLEXITY_API_KEY"),
                ("exa", "EXA_API_KEY"),
            ):
                res = search_web(triage, provider=provider, use_cache=False)  # type: ignore[arg-type]
                self.assertEqual(res["status"], "error")
                self.assertIn(expected_env, res.get("error", ""))


class TestGeminiPayloads(unittest.TestCase):
    def test_stage1_payload_omits_temperature_and_sets_minimal_thinking(self) -> None:
        payload = build_gemini_stage1_payload("classify this")
        cfg = payload["generationConfig"]
        self.assertNotIn("temperature", cfg)
        self.assertEqual(cfg["thinkingConfig"]["thinkingLevel"], "MINIMAL")
        self.assertEqual(cfg["responseMimeType"], "application/json")

    def test_stage2_payload_omits_temperature_and_sets_low_thinking(self) -> None:
        payload = build_gemini_stage2_payload("rules", "prompt")
        cfg = payload["generationConfig"]
        self.assertNotIn("temperature", cfg)
        self.assertEqual(cfg["thinkingConfig"]["thinkingLevel"], "LOW")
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
        self.assertEqual(extract_gemini_text(fake_response), '{"level": 0, "badge": null}')


class TestGroqClient(unittest.TestCase):
    def test_build_groq_payload_json_mode_and_reasoning_effort(self) -> None:
        from llm import build_groq_payload

        payload = build_groq_payload(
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
        from llm import parse_json_response

        fenced = "```json\n{\"level\": 1, \"badge\": \"Rally appearance\"}\n```"
        parsed = parse_json_response(fenced)
        self.assertEqual(parsed["level"], 1)
        self.assertEqual(parsed["badge"], "Rally appearance")

    def test_call_llm_json_errors_cleanly_without_groq_key(self) -> None:
        from llm import call_llm_json

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                call_llm_json("groq", None, "sys", "user", stage="stage1")
            self.assertIn("GROQ_API_KEY", str(ctx.exception))


class TestStage2CompactionAndSocialBlock(unittest.TestCase):
    def test_compact_evidence_preserves_valid_json_and_registry_urls(self) -> None:
        import json
        from stage2 import _compact_evidence_for_llm

        reg_url = "https://en.wikipedia.org/wiki/Ben_Shapiro"
        reg_bundle = {
            "sources": {
                "wikidata": {
                    "status": "hit",
                    "data": {
                        "label": "Ben Shapiro",
                        "description": "American conservative political commentator",
                        "parties": ["Republican Party"],
                        "founded_orgs": ["The Daily Wire"],
                        "wikipedia_url": reg_url,
                        "wikipedia_extract": "Short bio " * 40,
                    },
                }
            }
        }
        long_web_results = [
            {
                "title": f"Long headline {i} " + ("word " * 20),
                "publisher": "Example News",
                "date": "2026-12-01",
                "url": f"https://news.google.com/rss/articles/{i}/" + ("a" * 500),
                "snippet": "Snippet text " * 20,
            }
            for i in range(6)
        ]
        allowed = {reg_url} | {r["url"] for r in long_web_results}
        serialized = _compact_evidence_for_llm(reg_bundle, {"results": long_web_results}, allowed)
        self.assertLessEqual(len(serialized), 6000)
        parsed = json.loads(serialized)
        self.assertIn(reg_url, parsed["allowed_urls"])
        self.assertEqual(parsed["allowed_urls"][0], reg_url)

    def test_facebook_and_threads_filtered_pre_llm(self) -> None:
        from validator import is_banned_domain

        for url in (
            "https://www.facebook.com/reel/123",
            "https://fb.com/watch/?v=123",
            "https://www.threads.net/@user/post/abc",
        ):
            self.assertTrue(is_banned_domain(url), f"Expected banned: {url}")

        rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>Hot take clip - Facebook</title>
            <link>https://news.google.com/rss/articles/fb1</link>
            <pubDate>Sun, 27 Oct 2024 12:00:00 GMT</pubDate>
            <description>Social repost.</description>
            <source url="https://www.facebook.com">Facebook</source>
          </item>
          <item>
            <title>Verified filing report - AP News</title>
            <link>https://news.google.com/rss/articles/ap2</link>
            <pubDate>Mon, 28 Oct 2024 12:00:00 GMT</pubDate>
            <description>Primary reporting.</description>
            <source url="https://apnews.com">AP News</source>
          </item>
        </channel></rss>"""
        results, filtered = parse_google_news_rss(rss_xml)
        self.assertEqual(filtered, 1)
        self.assertEqual([r["publisher"] for r in results], ["AP News"])


if __name__ == "__main__":
    unittest.main()
