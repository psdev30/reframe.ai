"""Offline deterministic unit tests for Reframe's Claim-First Two-Stage Pipeline."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parents[1]
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

import json
import os
from unittest.mock import patch
from urllib.request import Request

from llm import default_model_for
from registries import (
    can_query_openfec,
    fetch_senate_lda,
    is_matching_lda_client,
    pick_lda_spend_report,
    resolve_lda_full_name,
    select_unique_npi,
)
from schemas import CCChunk, Receipt, ReelCaptureInput, Stage1TriageOutput, Stage2Verdict
from stage1 import (
    _sanitize_gemini_query,
    build_gemini_stage1_payload,
    extract_gemini_text,
    normalize_handle,
    run_stage1,
)
from stage2 import run_stage2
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

    def test_topics_come_from_the_cited_filing(self) -> None:
        def areas(*names: str) -> list[dict]:
            return [{"general_issue_code_display": name, "description": "S. 1: Some Act of 2019"} for name in names]

        own = _lda_row(self.ORG, "fourth_quarter", expenses="8410000.00",
                       lobbying_activities=[None, *areas("Health Issues", "Trade (domestic/foreign)", "Health Issues", "Sales (retail) Tax")])
        match = self._fetch([own], [_lda_row("OUTSIDE FIRM LLC", income="1.00", lobbying_activities=areas("Tobacco"))])
        self.assertEqual(match["topics"], ["Health Issues", "Trade", "Sales (retail) Tax"])
        no_topics = _lda_row(self.ORG, expenses="1.00")
        self.assertEqual(self._fetch([no_topics], [no_topics])["topics"], [])

    def test_receipt_lists_topics_and_counts_the_rest(self) -> None:
        from stage2 import _lda_detail

        match = {"client_name": "ACME", "topics": ["Banking"]}
        self.assertEqual(_lda_detail(match), "ACME is a named client in federal lobbying filings. Topics listed: Banking.")
        match["topics"] = [f"T{n}" for n in range(1, 10)]
        self.assertTrue(_lda_detail(match).endswith("Topics listed: T1, T2, T3, T4, T5, T6 and 3 more."))
        self.assertTrue(_lda_detail({"client_name": "ACME"}).endswith("lobbying filings."))

    def test_official_topic_name_is_not_a_false_clearance(self) -> None:
        def errors(takeaway: str) -> list[str]:
            receipt = Receipt(title="LDA", source_type="senate_lda", url="https://lda.gov/x/", date="2025", detail="")
            return validate_verdict(Stage2Verdict(level=2, badge="Lobbies Congress", takeaway=takeaway, receipts=[receipt]))

        self.assertEqual(errors("Acme lobbied on Clean Air and Water in 2025."), [])
        for bad in ("Acme has a clean record in 2025.", "Acme has a clean air and water record in 2025."):
            self.assertEqual(errors(bad), ["banned_phrase:takeaway:clean"])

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
        base = {"client_name": "ACME", "topics": ["Banking"], "years": [2025], "filing_document_url": "https://lda.gov/own/"}
        for spend, period, expected in (
            (8410000.0, "Q4 2025", "ACME reported $8.4M in lobbying expenses for Q4 2025 (Senate LDA, 2025)."),
            (None, None, "ACME is a named client in federal lobbying filings (Senate LDA, 2025)."),
        ):
            match = {**base, "lobbying_spend_usd": spend, "spend_period": period}
            verdict = _offline_synthesize(triage, {"sources": {"senate_lda": {"data": [match]}}})
            self.assertEqual(verdict.takeaway, expected)
            self.assertTrue(verdict.receipts[0].detail.endswith("Topics listed: Banking."))
            wikidata = {"label": "Acme", "parties": ["Acme Party"], "wikidata_url": "https://www.wikidata.org/wiki/Q1"}
            sources = {"senate_lda": {"data": [match]}, "wikidata": {"data": wikidata}}
            political = _offline_synthesize(triage, {"sources": sources})
            self.assertTrue(political.receipts[-1].detail.endswith("Topics listed: Banking."))
            self.assertEqual(validate_verdict(verdict), [])

    def test_validator_rejects_unproven_effects(self) -> None:
        def errors(takeaway: str, badge: str = "Lobbies Congress", source_type: str = "filing", detail: str = "",
                   title: str = "LDA") -> list[str]:
            receipt = Receipt(title=title, source_type=source_type,
                              url="https://apnews.com/a", date="2025", detail=detail)
            return validate_verdict(Stage2Verdict(
                level=2, badge=badge, takeaway=takeaway, receipts=[receipt],
                tie_category="institutional_lobbying", gate2_relevant=True, identity_resolved=True))

        for bad in ("Acme influenced health policy in 2025.", "Acme swayed votes in 2025.",
                    "Acme shaped federal drug policy in 2025.", "Influencing health policy since 2025.",
                    "Acme helped shape U.S. drug policy in 2025.", "Acme shaped the pro-industry federal drug pricing law (2025).",
                    "Acme shaped the healthcare debate in 2025.", "Influence over Congress since 2025."):
            self.assertEqual(errors(bad), ["unproven_effect:takeaway"], bad)
        for ok in ("Co-founder of Influence Media (2019–present).", "Paid influencer for Acme in 2025.",
                   "Owns a body shaping brand (2025).", "Co-founded Acme (2021), an influence marketing agency.",
                   "Registered under the foreign influence law FARA (2021).",
                   "Former Shape magazine editor who opposes soda laws (2021).", "Acme was shaped by the drug law (2021)."):
            self.assertEqual(errors(ok), [], ok)

        fine = "Fellow at Acme (2025)."
        for badge in ("Influences Congress", "Shaping drug policy", "Policy Influence", "Influence on Congress",
                      "Influence Peddler", "Sway over Congress", "INFLUENCES CONGRESS", "Shapes U.S. policy"):
            self.assertEqual(errors(fine, badge=badge), ["unproven_effect:badge"], badge)
        for name in ("Influence Media", "Viral Influence", "Under the Influence", "Influence & Co"):
            self.assertEqual(errors(f"Founded {name} (2019).", badge=f"{name} CEO"), [], name)
        self.assertEqual(errors("Founded Influence Media (2019).", badge="Influence over Congress"), ["unproven_effect:badge"])
        self.assertEqual(errors(fine, title="Acme swayed Congress"), ["unproven_effect:receipt[0].title"])
        # A web receipt's detail is a proven quote, so the words are the page's and not ours.
        self.assertEqual(errors(fine, detail="Acme swayed votes."), ["unproven_effect:receipt[0].detail"])
        self.assertEqual(errors(fine, source_type="web", detail="Acme swayed votes."), [])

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


class TestGeminiPayloads(unittest.TestCase):
    def test_stage1_payload_omits_temperature_and_sets_minimal_thinking(self) -> None:
        payload = build_gemini_stage1_payload("classify this")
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
                call_llm_json("groq", None, "sys", "user")
            self.assertIn("GROQ_API_KEY", str(ctx.exception))


class TestStage1WithModel(unittest.TestCase):
    ANSWER = {
        "should_investigate": True,
        "domain": "health_pharma",
        "claim_query": "GLP-1 drug safety",
        "mentioned_entities": ["Ozempic"],
    }

    def _run_with_reply(self, provider: str, reply: dict) -> tuple[Stage1TriageOutput, Request]:
        """Run Stage 1 with a faked network, and return the result and the request it sent."""
        reel = ReelCaptureInput(
            reel_id="llm_1",
            handle="@dr_example",
            display_name="Dr. Example MD",
            caption_line_1="What nobody tells you about Ozempic",
            cc_chunks=[CCChunk(t_sec=1.0, text="These drugs carry a risk most people never hear about")],
        )
        keys = {"GROQ_API_KEY": "test-key", "GEMINI_API_KEY": "test-key"}
        with patch.dict(os.environ, keys, clear=True), patch("llm.urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(reply).encode()
            triage = run_stage1(reel, mode="llm", llm_provider=provider)
        urlopen.assert_called_once()
        return triage, urlopen.call_args.args[0]

    def _assert_uses_the_answer(self, triage: Stage1TriageOutput) -> None:
        self.assertTrue(triage.should_investigate)
        self.assertEqual(triage.trigger_reason, "claim_detected")
        self.assertEqual(triage.domain, "health_pharma")
        self.assertEqual(triage.claim_query, "GLP-1 drug safety")
        self.assertEqual(triage.mentioned_entities, ["Ozempic"])

    def test_groq_reply_becomes_a_triage_result(self) -> None:
        reply = {"choices": [{"message": {"content": json.dumps(self.ANSWER)}}]}
        triage, request = self._run_with_reply("groq", reply)
        self._assert_uses_the_answer(triage)
        self.assertEqual(json.loads(request.data)["model"], default_model_for("groq", "stage1"))

    def test_gemini_reply_becomes_a_triage_result(self) -> None:
        reply = {"candidates": [{"content": {"parts": [{"text": json.dumps(self.ANSWER)}]}}]}
        triage, request = self._run_with_reply("gemini", reply)
        self._assert_uses_the_answer(triage)
        self.assertIn(default_model_for("gemini", "stage1"), request.full_url)


class TestStage2CompactionAndSocialBlock(unittest.TestCase):
    def test_registry_results_reach_the_model_as_json_with_their_urls(self) -> None:
        from stage2 import _compact_registries

        reg_url = "https://en.wikipedia.org/wiki/Ben_Shapiro"
        data = {"label": "Ben Shapiro", "founded_orgs": ["The Daily Wire"], "wikipedia_url": reg_url}
        parsed = json.loads(_compact_registries({"sources": {"wikidata": {"status": "hit", "data": data}}}))
        self.assertEqual(parsed["urls"], [reg_url])
        self.assertEqual(parsed["registries"]["wikidata"]["founded_orgs"], ["The Daily Wire"])

    def test_facebook_and_threads_are_banned_sources(self) -> None:
        from validator import is_banned_domain

        for url in (
            "https://www.facebook.com/reel/123",
            "https://fb.com/watch/?v=123",
            "https://www.threads.net/@user/post/abc",
        ):
            self.assertTrue(is_banned_domain(url), f"Expected banned: {url}")


if __name__ == "__main__":
    unittest.main()
