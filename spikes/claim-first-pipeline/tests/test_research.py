"""Tests for Stage 2 research: Groq picks the searches, the server checks what it cites."""

from __future__ import annotations

import datetime
import io
import json
import os
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

PIPELINE_DIR = Path(__file__).resolve().parents[1]
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

import llm
import stage2
from research import check_receipts, read_browser_reply, unsupported_years
from schemas import Stage1TriageOutput

WIKI = "https://en.wikipedia.org/wiki/Jo_Doe_(doctor)"
WIKI_TEXT = (
    "L0: \nL1: URL: https://en.wikipedia.org/wiki/Jo_Doe_(doctor)\nL2: Jo Doe (doctor)\nL3: \n"
    "L4: In 2021, Doe co-founded _Acme Labs_, \\[24\\] a membership-based\n"
    "L5: 【7†diagnostic health platform†acme.com】 that sells lab tests."
)
QUOTE = "In 2021, Doe co\u2011founded Acme Labs, a membership-based diagnostic health platform"
THIS_YEAR = str(datetime.date.today().year)


def reply(answer: str, opened: bool = True, as_text: bool = False) -> dict:
    """The shape Groq returned for a real browser_search call on 2026-12-22.

    The model normally submits its answer as a tool call, but can also write it as text.
    """
    tools = [
        {
            "name": "browser.search",
            "output": "L1: URL: https://exa.ai/search?q=Jo+Doe\nL4: 【0†About Jo†jodoe.com】",
            "search_results": {"results": [{"title": "About Jo", "url": "https://jodoe.com/about", "content": ""}]},
        }
    ]
    if opened:
        tools.append(
            {
                "name": "browser.open",
                "output": WIKI_TEXT,
                "search_results": {"results": [{"title": "viewing lines", "url": WIKI, "content": ""}]},
            }
        )
    message = {"content": answer if as_text else "", "executed_tools": tools}
    if not as_text:
        message["tool_calls"] = [{"type": "function", "function": {"name": "submit_finding", "arguments": answer}}]
    return {"choices": [{"message": message}]}


def verdict_json(**changes) -> str:
    data = {
        "level": 3,
        "organization": "Acme Labs",
        "badge": "Acme Labs co-founder",
        "takeaway": "Co-founded Acme Labs, which sells lab tests (2021).",
        "tie_category": "ownership_equity",
        "gate2_relevant": True,
        "identity_resolved": True,
        "receipts": [{"title": "Wikipedia", "source_type": "web", "url": WIKI, "quote": QUOTE}],
    }
    data.update(changes)
    return json.dumps(data, ensure_ascii=False)


def triage(**changes) -> Stage1TriageOutput:
    data = dict(
        should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=3.0,
        handle="drjodoe", display_name="Jo Doe, MD", domain="health_pharma",
        claim_query="routine blood tests miss disease", mentioned_entities=["Acme Labs"],
    )
    data.update(changes)
    return Stage1TriageOutput(**data)


REGISTRIES = {"identity_resolved": False, "total_ms": 1.0, "sources": {}}


class TestBrowserReply(unittest.TestCase):
    def test_only_opened_pages_count_as_read(self) -> None:
        _, pages = read_browser_reply(reply(verdict_json()))
        self.assertEqual(list(pages), [WIKI])

    def test_submitted_answer_is_read(self) -> None:
        answer, _ = read_browser_reply(reply(verdict_json()))
        self.assertEqual(answer["organization"], "Acme Labs")

    def test_answer_survives_citation_marks_and_surrounding_text(self) -> None:
        text = "Here it is:\n```json\n" + verdict_json(badge="Co-founder【1†L4-L5】") + "\n```"
        answer, _ = read_browser_reply(reply(text, as_text=True))
        self.assertEqual(answer["badge"], "Co-founder")

    def test_answer_without_json_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            read_browser_reply(reply("I could not find anything.", as_text=True))


class TestCheckReceipts(unittest.TestCase):
    def check(self, organization="Acme Labs", **changes):
        receipt = {"title": "Wikipedia", "url": WIKI, "quote": QUOTE, **changes}
        return check_receipts([receipt], {WIKI: WIKI_TEXT}, set(), organization)

    def test_real_quote_is_kept_and_dated_from_the_quote(self) -> None:
        kept = self.check(date="1999")
        self.assertEqual([(r.url, r.date) for r in kept], [(WIKI, "2021")])
        self.assertIn("Acme Labs", kept[0].detail)

    def test_quote_without_a_year_is_dated_by_when_we_read_it(self) -> None:
        kept = self.check(quote="Acme Labs, a membership-based diagnostic health platform that sells lab tests")
        self.assertEqual(kept[0].date, f"viewed {THIS_YEAR}")

    def test_lettered_footnotes_inside_a_sentence_do_not_matter(self) -> None:
        page = "L29: Doe is the founder \\[a\\] of **Heart & Soil**, \\[b\\]Austin, Texas-based\nL30: company \\[18\\]"
        quote = "Doe is the founder of Heart & Soil, Austin, Texas\u2011based company"
        self.assertEqual(len(check_receipts([{"url": WIKI, "quote": quote}], {WIKI: page}, set(), "Heart & Soil")), 1)

    def test_invented_quote_is_dropped(self) -> None:
        self.assertEqual(self.check(quote="Doe secretly owns most of Acme Labs today"), [])

    def test_joined_quote_needs_every_part_to_be_real(self) -> None:
        real = "In 2021, Doe co-founded Acme Labs\u2026 diagnostic health platform that sells lab tests."
        self.assertEqual(len(self.check(quote=real)), 1)
        self.assertEqual(self.check(quote="In 2021, Doe co-founded Acme Labs... and secretly owns most of it today"), [])

    def test_heading_copied_with_the_quote_is_left_out_of_the_receipt(self) -> None:
        kept = self.check(quote="Jo Doe (doctor)\nIn 2021, Doe co-founded Acme Labs")
        self.assertEqual([r.detail for r in kept], ["In 2021, Doe co-founded Acme Labs"])

    def test_quote_must_name_the_organization(self) -> None:
        self.assertEqual(self.check(organization="Blueprint"), [])
        self.assertEqual(self.check(organization=""), [])
        self.assertEqual(len(self.check(organization="The Acme Labs, Inc.")), 1)

    def test_a_companys_own_site_need_not_repeat_its_name(self) -> None:
        url, text = "https://www.acmelabs.com/about", "L1: For years our co-founder Jo Doe has fought for better testing"
        receipt = {"url": url, "quote": "For years our co-founder Jo Doe has fought"}
        self.assertEqual(len(check_receipts([receipt], {url: text}, set(), "Acme Labs")), 1)

    def test_quote_too_short_to_prove_anything_is_dropped(self) -> None:
        self.assertEqual(self.check(quote="Acme Labs"), [])

    def test_page_that_was_never_opened_is_dropped(self) -> None:
        self.assertEqual(self.check(url="https://jodoe.com/about"), [])

    def test_same_page_written_differently_is_matched(self) -> None:
        kept = self.check(url="https://en.wikipedia.org/wiki/Jo_Doe_%28doctor%29/")
        self.assertEqual([r.url for r in kept], [WIKI])

    def test_gossip_site_is_dropped_even_if_opened(self) -> None:
        url = "https://www.reddit.com/r/x"
        self.assertEqual(check_receipts([{"url": url, "quote": QUOTE}], {url: WIKI_TEXT}, set(), "Acme Labs"), [])

    def test_official_filing_needs_no_quote(self) -> None:
        url = "https://lda.senate.gov/filings/1"
        kept = check_receipts([{"title": "LDA", "url": url, "date": "2025", "detail": "Q4"}], {}, {url}, "")
        self.assertEqual([(r.url, r.date) for r in kept], [(url, "2025")])

    def test_years_must_come_from_the_evidence(self) -> None:
        self.assertEqual(unsupported_years("Co-founded Acme (2021), as of " + THIS_YEAR, WIKI_TEXT), [])
        self.assertEqual(unsupported_years("Co-founded Acme (2017).", WIKI_TEXT), ["2017"])


class TestLiveStage2(unittest.TestCase):
    def run_live(self, response: dict, **triage_changes):
        sent = []

        def fake_post(endpoint, payload, headers, **kwargs):
            sent.append(payload)
            return response

        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}), \
                patch.object(llm, "post_json_with_retry", fake_post), \
                patch.object(stage2, "run_all_registries", lambda *a, **k: REGISTRIES):
            verdict, _ = stage2.run_stage2_with_meta(triage(**triage_changes), mode="live")
        return verdict, sent

    def test_groq_gets_the_claim_and_a_browser_and_no_search_words(self) -> None:
        _, sent = self.run_live(reply(verdict_json()))
        self.assertEqual(len(sent), 1)
        self.assertEqual([tool["type"] for tool in sent[0]["tools"]], ["browser_search", "function"])
        self.assertNotIn("response_format", sent[0])  # Groq rejects JSON mode with tools.
        prompt = sent[0]["messages"][-1]["content"]
        for expected in ("drjodoe", "Jo Doe, MD", "routine blood tests miss disease", "Acme Labs"):
            self.assertIn(expected, prompt)
        self.assertNotIn(" OR ", prompt)

    def test_groq_is_not_forced_to_use_a_tool_for_its_final_answer(self) -> None:
        _, sent = self.run_live(reply(verdict_json()))
        self.assertNotIn("tool_choice", sent[0])

    def test_answer_without_any_research_is_an_error(self) -> None:
        response = reply(verdict_json(level=0))
        response["choices"][0]["message"]["executed_tools"] = []
        with self.assertRaises(ValueError):
            self.run_live(response)

    def test_proven_tie_becomes_a_badge(self) -> None:
        verdict, _ = self.run_live(reply(verdict_json()))
        self.assertEqual((verdict.level, verdict.badge, verdict.validation_errors), (3, "Acme Labs co-founder", []))

    def test_unproven_tie_stays_silent(self) -> None:
        fake = [{"title": "x", "url": WIKI, "quote": "Doe secretly owns most of Acme Labs today"}]
        verdict, _ = self.run_live(reply(verdict_json(receipts=fake)))
        self.assertEqual((verdict.level, verdict.badge, verdict.receipts), (0, None, []))

    def test_groq_is_told_when_there_is_no_particular_claim(self) -> None:
        _, sent = self.run_live(
            reply(verdict_json()), trigger_reason="manual_tap", domain="none",
            claim_query="manual creator context lookup",
        )
        self.assertNotIn("manual creator context lookup", sent[0]["messages"][-1]["content"])

    def test_invented_year_is_removed_but_the_proven_tie_is_kept(self) -> None:
        response = reply(verdict_json(takeaway="Co-founded Acme Labs in 2017, which sells lab tests."))
        response["choices"][0]["message"]["executed_tools"][1]["output"] += "\nL9: Doe moved house in 2017."
        verdict, _ = self.run_live(response)
        self.assertEqual(verdict.takeaway, f"Co-founded Acme Labs, which sells lab tests (as of {THIS_YEAR}).")
        self.assertEqual(verdict.validation_errors, [])

    def test_invented_year_that_cannot_be_cut_out_fails_validation(self) -> None:
        verdict, _ = self.run_live(reply(verdict_json(takeaway="Ran Acme Labs from 2017 until it was sold.")))
        self.assertIn("unsupported_year:2017", verdict.validation_errors)

    def test_server_dates_a_takeaway_that_has_no_year(self) -> None:
        verdict, _ = self.run_live(reply(verdict_json(takeaway="Co-founded Acme Labs, which sells lab tests.")))
        self.assertEqual(verdict.takeaway, f"Co-founded Acme Labs, which sells lab tests (as of {THIS_YEAR}).")
        self.assertEqual(verdict.validation_errors, [])

    def test_silent_answer_is_not_dated(self) -> None:
        text = "Nothing documented found."
        verdict, _ = self.run_live(reply(verdict_json(level=0, badge=None, receipts=[], takeaway=text)))
        self.assertEqual(verdict.takeaway, text)

    def test_takeaway_must_be_about_the_proven_organization(self) -> None:
        verdict, _ = self.run_live(reply(verdict_json(takeaway="Co-founded Other Corp (2021).")))
        self.assertEqual(verdict.level, 0)

    def test_filing_years_are_checked_against_the_filing(self) -> None:
        url = "https://lda.senate.gov/filings/1"
        lda = {"status": "hit", "data": [{"client_name": "Acme", "filing_document_url": url, "spend_period": "Q4 2025"}]}
        filing = lambda year: verdict_json(
            level=2, badge="Lobbies Congress", takeaway=f"Acme reported lobbying expenses for Q4 {year}.",
            receipts=[{"title": "LDA", "url": url, "date": year, "detail": f"Q4 {year}"}],
        )
        with patch.dict(REGISTRIES, {"sources": {"senate_lda": lda}}):
            good, _ = self.run_live(reply(filing("2025")))
            bad, _ = self.run_live(reply(filing("2019")))
        self.assertEqual((good.level, good.validation_errors), (2, []))
        self.assertIn("unsupported_year:2019", bad.validation_errors)


class TestBrowserRetry(unittest.TestCase):
    def ask(self, outcomes: list):
        calls = []

        def fake_post(*args, **kwargs):
            calls.append(1)
            outcome = outcomes[len(calls) - 1]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}), patch.object(llm, "post_json_with_retry", fake_post):
            return llm.call_groq_browser("openai/gpt-oss-120b", "s", "u", {}), len(calls)

    def test_a_malformed_tool_call_is_tried_once_more(self) -> None:
        slip = RuntimeError('HTTP 400: {"code":"tool_use_failed"}')
        self.assertEqual(self.ask([slip, {"ok": 1}]), ({"ok": 1}, 2))
        with self.assertRaises(RuntimeError):
            self.ask([slip, slip, {"ok": 1}])

    def test_other_errors_are_not_retried(self) -> None:
        with self.assertRaises(RuntimeError):
            self.ask([RuntimeError("HTTP 401: bad key"), {"ok": 1}])


class TestQuota(unittest.TestCase):
    def test_live_lookup_does_not_sit_out_a_rate_limit(self) -> None:
        def limited(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "limit", {"Retry-After": "7"}, io.BytesIO(b"{}"))

        with patch.object(llm.urllib.request, "urlopen", limited), patch.object(llm.time, "sleep") as sleep:
            with self.assertRaises(llm.QuotaError):
                llm.post_json_with_retry("https://x.test", {}, {}, wait_for_quota=False)
            sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
