"""Tests for Stage 2 research: the model picks the searches, the server checks what it cites."""

from __future__ import annotations

import datetime
import io
import json
import os
import sys
import unittest
import urllib.error
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch

PIPELINE_DIR = Path(__file__).resolve().parents[1]
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

import llm
import stage2
import web_search
from amounts import quoted_amounts, unsupported_amounts
from research import check_receipts, unsupported_years
from schemas import Stage1TriageOutput

WIKI = "https://en.wikipedia.org/wiki/Jo_Doe_(doctor)"
WIKI_TEXT = (
    "# Jo Doe (doctor)\n\nIn 2021, Doe co-founded _Acme Labs_, \\[24\\] a membership-based\n"
    "[diagnostic health platform](https://acme.com) that sells lab tests."
)
QUOTE = "In 2021, Doe co\u2011founded Acme Labs, a membership-based diagnostic health platform"
THIS_YEAR = str(datetime.date.today().year)


def call(name: str, arguments: str) -> dict:
    return {"id": "c1", "type": "function", "function": {"name": name, "arguments": arguments}}


def says(content: str = "", *calls: dict) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content, "tool_calls": list(calls)}}]}


SEARCHES = says("", call("web_search", '{"query": "Jo Doe founder"}'))


def reply(answer: str) -> list[dict]:
    """A model that searches once, then submits its answer."""
    return [SEARCHES, says("", call("submit_finding", answer))]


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
        page = "Doe is the founder \\[a\\] of **Heart & Soil**, \\[b\\]Austin, Texas-based\ncompany \\[18\\]"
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
        url, text = "https://www.acmelabs.com/about", "For years our co-founder Jo Doe has fought for better testing"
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
        self.assertEqual(unsupported_years(f"Co-founded Acme (2021) (checked in {THIS_YEAR}).", WIKI_TEXT), [])
        for text in (f"Acme, whose tests were checked in {THIS_YEAR} by the FDA.", f"Acme (checked in {THIS_YEAR}) and more."):
            self.assertEqual(unsupported_years(text, WIKI_TEXT), [THIS_YEAR])
        self.assertEqual(unsupported_years("Co-founded Acme (checked in 2019).", WIKI_TEXT), ["2019"])
        self.assertEqual(unsupported_years(f"Co-founded Acme (2021), as of {THIS_YEAR}", WIKI_TEXT), [THIS_YEAR])
        self.assertEqual(unsupported_years("Co-founded Acme (2017).", WIKI_TEXT), ["2017"])


class TestUnsupportedAmounts(unittest.TestCase):
    def assert_proven(self, stated: str, quote: str, proven: bool) -> None:
        missing = unsupported_amounts(f"Acme {stated}, in 2025.", quoted_amounts(f"Acme {quote} in 2025."))
        self.assertEqual(missing == [], proven, f"{stated!r} from {quote!r}: {missing}")

    def test_the_same_amount_written_differently_is_proven(self) -> None:
        for stated, quote in (
            ("paid $8.4M", "paid $8,410,000"), ("paid $8.41 million", "paid US$8.41m"), ("paid $8M", "paid $8.41 million"),
            ("paid $1.1M", "paid $1,150,000"), ("paid $1.2M", "paid $1.15 million"), ("paid $18,400", "paid $18,432.55"),
            ("paid $250K", "paid $250 thousand"), ("paid $3bn", "paid 3 billion dollars"), ("paid $45.50", "paid $45.50"),
            ("paid 8.4 million dollars", "paid $8.4M"), ("paid 8.4 million", "paid $8.4M"), ("raised $1.25M", "raised 1,250,000 U.S. dollars"),
            ("raised $1.25M", "raised $1.25 M"), ("raised $1.25M", "raised $1.25 mil"), ("raised $1.25M", "raised $1.25mm"),
            ("raised $5M to $10M", "raised $5-10 million"), ("raised $5-10 million", "raised between $5 million and $10 million"),
            ("raised $10M", "raised $5M\u201310M"), ("raised \u20ac5M", "raised 5 million euros"), ("raised HK$8M", "raised 8 million Hong Kong dollars"),
            ("raised HK$8M", "raised HK$8 million dollars"), ("raised \u00a35M", "raised 5 million pounds"),
            ("raised $5M to $10M", "raised $5 to $10 million"), ("raised $10M", "raised from $5M to 10M"),
            ("raised $10M", "raised between $5 and 10 million"), ("raised 5-10 million dollars", "raised $5M to $10M"), ("raised $5M", "raised 5-10 million dollars"),
        ):
            self.assert_proven(stated, quote, True)

    def test_a_different_amount_is_not(self) -> None:
        for stated in (
            "$99M", "$8.4B", "$8.4K", "$8.4", "$9M", "$8.1M", "$100M", "$84M", "99 million dollars", "99 million", "99M dollars", "99m USD",
            "USD 99 million", "99M", "99K", "99 thousand", "99 thousand dollars", "99,000 US dollars", "99M U.S. dollars", "99,000 dollar",
            "99,000,000", "$1" + "0" * 400, "$8.4M to 99M", "$8.4-99 million", "$.99M", "99M$", "\u00a599M", "99M euros", "\uff0499M", "\uff0499", "$99-million", "C$8.4M",
        ):
            self.assert_proven(f"paid {stated}", "paid $8.41 million", False)
        self.assertEqual(unsupported_amounts("Paid $5.", []), ["$5"])

    def test_only_dollars_prove_dollars(self) -> None:
        for quote in (
            "has 10 million users", "raised \u00a510 million", "raised 10 million rupees", "raised HK$10 million", "raised C$10M",
            "raised \u20ac10 million", "raised $10M CAD", "raised 10 million Canadian dollars", "raised EUR 10 million",
        ):
            self.assert_proven("paid $10M", quote, False)

    def test_a_number_near_a_dollar_amount_is_not_dollars(self) -> None:
        for stated, quote in (
            ("paid $10M", "raised $2 million and 10 million downloads"), ("paid $50,000", "gave $500 to 50,000 people"),
            ("paid $10,000", "has $500 and 10,000 volunteers"), ("paid $2,021", "grew in 2021 to $5 million"),
            ("paid $10,000", "costs $5 - 10,000 members"), ("paid $10M", "gave $5 to 10 million people"),
        ):
            self.assert_proven(stated, quote, False)
        for text, proven in (
            ("CMS Open Payments 2024-2025 - $18,432.55 total", 18432.55), ("Program years 2024 to 2025 \u2013 $18,432.55", 18432.55),
            ("2024-05-01 - $2,750 to ACME LABS PAC", 2750.0), ("Went from none in 2020 to $5M in 2021", 5e6),
            ("Acme deal, $5M-2021", 5e6), ("Acme fee, $500-2021", 500.0),
        ):
            self.assertEqual(unsupported_amounts(text, [(proven, "USD")]), [], text)
        self.assert_proven("gave $500 to 50,000 people", "gave $500 each to 50,000 people", True)

    def test_large_numbers_that_are_not_money_match_any_number(self) -> None:
        for stated, quote in (
            ("has 3.2 million users", "has 3.2M users"), ("has 10 million users", "has 10,000,000 users"),
            ("has 10,000 members", "has 10K members"), ("lists 3M as a client", "lists 3M as a client"),
        ):
            self.assert_proven(stated, quote, True)
        self.assert_proven("has 10 million users", "has 3.2M users", False)

    def test_over_an_amount_is_proven_by_a_somewhat_larger_one(self) -> None:
        for stated in ("over $1M", "more than $1 million", "at least $1M", "$1M+", "over $1.2M"):
            self.assert_proven(f"raised {stated}", "raised $1.25 million", True)
        for stated in ("over $1.3M", "more than $500,000", "over $2M", "$1M"):
            self.assert_proven(f"raised {stated}", "raised $1.25 million", False)

    def test_other_numbers_are_not_amounts(self) -> None:
        text = "Host of 60 Minutes since 2019, with 12 books, a 401k course, a 2015-2018 role and 50% of Acme."
        text += " Ran 3 CAD trials and 2 CHF clinics, shot on 35 mm film, lost 50 pounds and won a 2018 MN House race."
        self.assertEqual(unsupported_amounts(text, []), [])


KEYS = {"GROQ_API_KEY": "groq-key", "GEMINI_API_KEY": "gemini-key", "EXA_API_KEY": "exa-key"}


class LiveCase(unittest.TestCase):
    page_title = "t"

    def run_live(self, replies: list, pages: dict | None = None, keys: dict = KEYS, **triage_changes):
        """Run Stage 2 with scripted model replies. An exception in the list is raised instead."""
        self.asked, self.searched = [], []
        replies = list(replies)
        pages = {WIKI: WIKI_TEXT} if pages is None else pages

        def fake_post(endpoint, payload, headers, **kwargs):
            if "exa.ai" in endpoint:
                self.searched.append(payload)
                return {"results": [{"title": self.page_title, "url": u, "highlights": [t]} for u, t in pages.items()]}
            self.asked.append((endpoint, json.loads(json.dumps(payload))))
            answer = replies.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        blank = {"GEMINI_LIVE_API_KEY": "", **dict.fromkeys(KEYS, "")}
        with patch.dict(os.environ, {**blank, **keys}), \
                patch.object(llm, "post_json_with_retry", fake_post), \
                patch.object(stage2, "run_all_registries", lambda *a, **k: REGISTRIES):
            verdict, self.meta = stage2.run_stage2_with_meta(triage(**triage_changes), mode="live")
        return verdict, [payload for _, payload in self.asked]


class TestLiveStage2(LiveCase):
    def test_model_gets_the_claim_and_no_search_words(self) -> None:
        _, sent = self.run_live(reply(verdict_json()))
        names = [tool["function"]["name"] for tool in sent[0]["tools"]]
        self.assertEqual(names, ["web_search", "submit_finding"])
        prompt = sent[0]["messages"][-1]["content"]
        for expected in ("drjodoe", "Jo Doe, MD", "routine blood tests miss disease", "Acme Labs"):
            self.assertIn(expected, prompt)
        self.assertNotIn(" OR ", prompt)

    def test_model_chooses_the_search_and_reads_the_results(self) -> None:
        _, sent = self.run_live(reply(verdict_json()))
        self.assertEqual([search["query"] for search in self.searched], ["Jo Doe founder"])
        result = sent[1]["messages"][-1]
        self.assertEqual((result["role"], result["tool_call_id"]), ("tool", "c1"))
        self.assertIn(WIKI, result["content"])
        self.assertIn("membership-based", result["content"])

    def test_answer_before_searching_is_sent_back(self) -> None:
        early = says("", call("submit_finding", verdict_json(level=0, badge=None, receipts=[])))
        verdict, sent = self.run_live([early, *reply(verdict_json())])
        self.assertIn("Search first", sent[1]["messages"][-1]["content"])
        self.assertEqual(verdict.level, 3)

    def test_wrong_tool_name_is_corrected_instead_of_losing_the_lookup(self) -> None:
        verdict, sent = self.run_live([says("", call("open", '{"id": 0}')), *reply(verdict_json())])
        self.assertIn("no tool called open", sent[1]["messages"][-1]["content"])
        self.assertEqual(verdict.level, 3)

    def test_answer_sent_to_a_made_up_tool_or_written_as_text_still_counts(self) -> None:
        for last in (says("", call("json", verdict_json())), says("```json\n" + verdict_json() + "\n```")):
            verdict, _ = self.run_live([SEARCHES, last])
            self.assertEqual((verdict.level, verdict.validation_errors), (3, []))

    def test_searching_stops_at_the_limit(self) -> None:
        searches = [says("", call("web_search", json.dumps({"query": f"search {n}"}))) for n in range(4)]
        self.run_live(searches + reply(verdict_json())[1:])
        self.assertEqual(len(self.searched), 3)

    def test_model_that_never_answers_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            self.run_live([SEARCHES] * 20, keys={"GROQ_API_KEY": "k", "EXA_API_KEY": "k"})

    def test_text_joined_from_separate_excerpts_is_not_a_quote(self) -> None:
        page = "Doe spoke about the founder of\n\n...\n\nAcme Labs sells lab tests to many people"
        fake = [{"title": "x", "url": WIKI, "quote": "the founder of Acme Labs sells lab tests"}]
        verdict, _ = self.run_live(reply(verdict_json(receipts=fake)), pages={WIKI: page})
        self.assertEqual(verdict.level, 0)

    def test_gossip_sites_are_not_shown_to_the_model(self) -> None:
        _, sent = self.run_live(reply(verdict_json()), pages={"https://www.reddit.com/r/x": "Doe secret", WIKI: WIKI_TEXT})
        self.assertNotIn("reddit", sent[1]["messages"][-1]["content"])

    def test_past_tie_without_a_year_is_not_made_to_look_current(self) -> None:
        quote = "Doe left Acme Labs in 2012 after two years as a paid analyst"
        for text in (
            "Worked as a paid analyst at Acme Labs.", f"Worked as a paid analyst at Acme Labs ({THIS_YEAR}).",
            f"Worked as a paid analyst at Acme Labs (as of {THIS_YEAR}).", f"Worked as a paid analyst at Acme Labs, as of {THIS_YEAR}.",
            f"Worked as a paid analyst at Acme Labs in {THIS_YEAR}.",
        ):
            answer = verdict_json(takeaway=text, receipts=[{"title": "x", "url": WIKI, "quote": quote}])
            verdict, _ = self.run_live(reply(answer), pages={WIKI: quote})
            expected = f"Worked as a paid analyst at Acme Labs (checked in {THIS_YEAR})."
            self.assertEqual((verdict.takeaway, verdict.validation_errors), (expected, []), text)

    def test_as_of_an_older_year_is_never_cut(self) -> None:
        """The model is saying the fact is old. Cutting that would make it look current."""
        for text in ("Co-founder of Acme Labs as of 2019.", "Co-founder of Acme Labs (as of 2019).", "As of 2019, Doe owned Acme Labs."):
            self.assertIn("unsupported_year:2019", self.takeaway_verdict(text).validation_errors, text)

    def test_cutting_a_year_leaves_a_whole_sentence(self) -> None:
        checked = f"(checked in {THIS_YEAR})."
        for text, shown in (
            (f"As of {THIS_YEAR}, Doe has run Acme Labs since 2021.", "Doe has run Acme Labs since 2021."),
            (f"As of {THIS_YEAR}, the founder of Acme Labs.", f"The founder of Acme Labs {checked}"),
            (f"Has run Acme Labs since 2021 and, as of {THIS_YEAR}, still owns it.", "Has run Acme Labs since 2021 and still owns it."),
            (f"Former adviser to Acme Labs, as of {THIS_YEAR}, founder of Beta.", f"Former adviser to Acme Labs, founder of Beta {checked}"),
            (f"Founder of Acme Labs as of {THIS_YEAR}, a testing company.", f"Founder of Acme Labs, a testing company {checked}"),
            (f"Founder of Acme Labs, in {THIS_YEAR}, and its head.", f"Founder of Acme Labs, and its head {checked}"),
            (f"Has run Acme Labs since {THIS_YEAR}.", f"Has run Acme Labs {checked}"),
            (f"Runs Acme Labs (since {THIS_YEAR}).", f"Runs Acme Labs {checked}"),
            ("Worked in 2017 at Acme Labs.", f"Worked at Acme Labs {checked}"),
        ):
            verdict = self.takeaway_verdict(text)
            self.assertEqual((verdict.takeaway, verdict.validation_errors), (shown, []), text)

    def test_year_is_not_cut_if_that_would_break_the_sentence(self) -> None:
        for text in (
            f"Worked at Acme Labs in 2021 and in {THIS_YEAR}.", f"Worked at Acme Labs until 2021 but not in {THIS_YEAR}.",
            f"Worked at Acme Labs in {THIS_YEAR}\u2013present.", f"Founder of Acme Labs (founded in {THIS_YEAR}).",
            f"Joined Acme Labs early in {THIS_YEAR}.", f"Worked at Acme Labs in {THIS_YEAR}'s first months.",
        ):
            verdict = self.takeaway_verdict(text)
            self.assertEqual((verdict.takeaway.split(" (checked")[0], verdict.validation_errors), (text, [f"unsupported_year:{THIS_YEAR}"]))
        for word in ("and", "or", "but", "not", "until", "from", "to", "by", "early", "late", "later",
                     "only", "than", "then", "again", "back", "earlier", "never", "except"):
            text = f"Worked at Acme Labs {word} in {THIS_YEAR}."
            self.assertEqual(self.takeaway_verdict(text).takeaway, text)
        for rest in ("and 2021", "to 2021", "and in 2021", "or since 2021", "\u2013 present", "- 2021"):
            text = f"Worked at Acme Labs in 2017 {rest}."
            verdict = self.takeaway_verdict(text)
            self.assertIn("unsupported_year:2017", verdict.validation_errors, text)
            self.assertIn(text.rstrip("."), verdict.takeaway)

    def takeaway_verdict(self, text: str):
        return self.run_live(reply(verdict_json(takeaway=text)))[0]

    def test_this_year_needs_proof_like_any_other(self) -> None:
        for changes in ({"takeaway": f"Ran Acme Labs from 2021 to {THIS_YEAR}."}, {"badge": f"Acme founder until {THIS_YEAR}"}):
            verdict, _ = self.run_live(reply(verdict_json(**changes)))
            self.assertEqual(verdict.validation_errors, [f"unsupported_year:{THIS_YEAR}"], changes)

    def test_filing_may_be_dated_by_when_it_was_viewed(self) -> None:
        url = "https://www.fec.gov/data/receipts/?contributor_name=Jo+Doe"
        fec = {"contributor": "Jo Doe", "sample_total_usd": 2750.0, "latest_date": "2024-05-01", "url": url}
        for date, errors in ((f"viewed {THIS_YEAR}", []), (THIS_YEAR, []), ("2017", ["unsupported_year:2017"])):
            receipt = {"title": "FEC", "url": url, "date": date, "detail": "Donations"}
            answer = verdict_json(takeaway="Gave $2,750 to Acme Labs PAC (2024).", receipts=[receipt])
            with patch.dict(REGISTRIES, {"sources": {"openfec": {"status": "hit", "data": fec}}}):
                self.assertEqual(self.run_live(reply(answer))[0].validation_errors, errors, date)

    def test_this_year_is_kept_when_the_source_gives_it(self) -> None:
        quote = f"In {THIS_YEAR}, Acme Labs hired Doe as a paid adviser to its board"
        text = f"Paid adviser to Acme Labs (as of {THIS_YEAR})."
        verdict, _ = self.run_live(reply(verdict_json(takeaway=text, receipts=[{"title": "x", "url": WIKI, "quote": quote}])), pages={WIKI: quote})
        self.assertEqual((verdict.takeaway, verdict.validation_errors), (text, []))

    def test_longest_sentence_still_fits_with_our_date(self) -> None:
        text = "Co-founded Acme Labs, which sells lab tests " + "a" * 155 + "."
        self.assertEqual(len(text), 200)  # The most we ask the model for.
        verdict, _ = self.run_live(reply(verdict_json(takeaway=text)))
        self.assertEqual(verdict.validation_errors, [])

    def test_model_is_told_to_say_when_a_tie_ended(self) -> None:
        _, sent = self.run_live(reply(verdict_json()))
        self.assertIn("If the tie is over, say so", sent[0]["messages"][0]["content"])
        self.assertIn("If the quote or filing gives a year for that tie, include it", sent[0]["messages"][0]["content"])

    def test_model_must_give_a_badge_and_an_organization(self) -> None:
        _, sent = self.run_live(reply(verdict_json()))
        form = next(t["function"] for t in sent[0]["tools"] if t["function"]["name"] == "submit_finding")
        self.assertLessEqual({"badge", "organization"}, set(form["parameters"]["required"]))

    def test_model_is_asked_once_for_a_missing_or_long_badge(self) -> None:
        for badge in (None, "", "null", "N/A", "None.", "-", "unknown", "No badge", "\u200b", ["Co-founder"], "A co-founder of Acme Labs"):
            first, second = verdict_json(badge=badge), verdict_json(badge="Acme Labs co-founder")
            verdict, sent = self.run_live([*reply(first), says("", call("submit_finding", second))])
            self.assertEqual((verdict.level, verdict.badge, verdict.validation_errors), (3, "Acme Labs co-founder", []), badge)
            self.assertEqual(len(sent), 3)
            self.assertIn("2 to 4 words", sent[-1]["messages"][-1]["content"])
            self.assertIn("is a dispute", sent[-1]["messages"][-1]["content"])
            self.assertEqual([t["function"]["name"] for t in sent[-1]["tools"]], ["submit_finding"])

    def test_model_that_answers_in_text_is_asked_in_text(self) -> None:
        verdict, sent = self.run_live([SEARCHES, says(verdict_json(badge=None)), says(verdict_json())])
        self.assertEqual((verdict.badge, verdict.validation_errors), ("Acme Labs co-founder", []))
        self.assertEqual(sent[-1]["messages"][-1]["role"], "user")

    def test_badge_of_four_words_needs_no_second_question(self) -> None:
        verdict, sent = self.run_live(reply(verdict_json(badge="Acme  Labs founding partner")))
        self.assertEqual((verdict.badge, len(sent)), ("Acme Labs founding partner", 2))

    def test_every_tool_call_is_answered_before_asking_for_a_badge(self) -> None:
        both = says("", call("submit_finding", verdict_json(badge=None)), call("web_search", '{"query": "more"}'))
        _, sent = self.run_live([SEARCHES, both, says("", call("submit_finding", verdict_json()))])
        messages = sent[-1]["messages"]
        self.assertEqual([m["role"] for m in messages[-3:]], ["assistant", "tool", "tool"])
        self.assertEqual(len(self.searched), 1)

    def test_only_the_badge_is_taken_from_the_second_answer(self) -> None:
        second = verdict_json(level=2, takeaway="Owns Acme Labs (2021).", receipts=[])
        verdict, _ = self.run_live([*reply(verdict_json(badge=None)), says(second)])
        self.assertEqual((verdict.level, verdict.badge), (3, "Acme Labs co-founder"))
        self.assertTrue(verdict.takeaway.startswith("Co-founded"))
        self.assertEqual(len(verdict.receipts), 1)

    def test_badge_for_another_finding_is_not_used(self) -> None:
        for changes in ({"organization": "Beta Corp", "badge": "Beta Corp founder"}, {"level": 1, "badge": "Conference speaker"}):
            verdict, _ = self.run_live([*reply(verdict_json(badge=None)), says("", call("submit_finding", verdict_json(**changes)))])
            self.assertEqual((verdict.badge, verdict.validation_errors), (None, ["missing_badge"]), changes)

    def test_second_answer_may_spell_the_name_differently_or_hold_only_the_badge(self) -> None:
        for second in (verdict_json(organization="ACME Labs, Inc."), verdict_json(organization="The Acme Labs"),
                       verdict_json(organization="Acme"), verdict_json(organization="Acme Labs of Boston"),
                       verdict_json(organization=None), '{"badge": "Acme Labs co-founder"}'):
            for answer in (says("", call("submit_finding", second)), says(second)):
                verdict, _ = self.run_live([*reply(verdict_json(badge=None)), answer])
                self.assertEqual((verdict.level, verdict.badge, verdict.validation_errors), (3, "Acme Labs co-founder", []), second)

    def test_year_in_a_badge_must_be_in_the_evidence(self) -> None:
        for badge, errors in (("Acme founder since 2021", []), ("Acme founder until 2015", ["unsupported_year:2015"])):
            verdict, _ = self.run_live(reply(verdict_json(badge=badge)))
            self.assertEqual(verdict.validation_errors, errors, badge)

    def test_second_badge_must_pass_every_check(self) -> None:
        for badge, error in ((None, "missing_badge"), ("None", "missing_badge"), ("Corrupt Acme shill", "shill"), ("Shaping drug policy", "unproven_effect:badge"),
                             ("$99M Acme co-founder", "unsupported_amount:$99M"), ("A co-founder of Acme Labs", "badge_word_count_invalid:5")):
            verdict, _ = self.run_live([*reply(verdict_json(badge=None)), says("", call("submit_finding", verdict_json(badge=badge)))])
            self.assertTrue(any(error in e for e in verdict.validation_errors), (badge, verdict.validation_errors))

    def test_model_may_withdraw_the_finding_when_asked_for_a_badge(self) -> None:
        second = verdict_json(level=0, badge=None, receipts=[])
        verdict, _ = self.run_live([*reply(verdict_json(badge=None)), says("", call("submit_finding", second))])
        self.assertEqual((verdict.level, verdict.badge, verdict.validation_errors), (0, None, []))

    def test_finding_stands_if_asking_for_a_badge_fails(self) -> None:
        """An organization's own lobbying finding gets its badge from us, so it must not be lost."""
        no_function = {"choices": [{"message": {"content": "", "tool_calls": [{"id": "c1"}]}}]}
        for failure in (RuntimeError("HTTP 429"), TimeoutError(), IncompleteRead(b""), says("Sorry."), {"choices": []},
                        {"choices": [{"message": None}]}, no_function, says("[1]")):
            verdict, sent = self.run_live([*reply(verdict_json(badge=None)), failure])
            self.assertEqual((verdict.level, verdict.badge, verdict.validation_errors), (3, None, ["missing_badge"]))
            self.assertEqual(len(sent), 3)

    def test_model_is_not_asked_again_when_nothing_was_found(self) -> None:
        for level in (0, "0"):
            verdict, sent = self.run_live(reply(verdict_json(level=level, badge=None, receipts=[])))
            self.assertEqual((verdict.level, verdict.badge, len(sent)), (0, None, 2))

    def test_proven_tie_becomes_a_badge(self) -> None:
        verdict, _ = self.run_live(reply(verdict_json()))
        self.assertEqual((verdict.level, verdict.badge, verdict.validation_errors), (3, "Acme Labs co-founder", []))

    def test_unproven_tie_stays_silent(self) -> None:
        fake = [{"title": "x", "url": WIKI, "quote": "Doe secretly owns most of Acme Labs today"}]
        verdict, _ = self.run_live(reply(verdict_json(receipts=fake)))
        self.assertEqual((verdict.level, verdict.badge, verdict.receipts), (0, None, []))

    def test_model_is_told_when_there_is_no_particular_claim(self) -> None:
        _, sent = self.run_live(
            reply(verdict_json()), trigger_reason="manual_tap", domain="none",
            claim_query="manual creator context lookup",
        )
        self.assertNotIn("manual creator context lookup", sent[0]["messages"][-1]["content"])

    def test_invented_year_is_removed_but_the_proven_tie_is_kept(self) -> None:
        answer = reply(verdict_json(takeaway="Co-founded Acme Labs in 2017, which sells lab tests."))
        verdict, _ = self.run_live(answer, pages={WIKI: WIKI_TEXT + " Doe moved house in 2017."})
        self.assertEqual(verdict.takeaway, f"Co-founded Acme Labs, which sells lab tests (checked in {THIS_YEAR}).")
        self.assertEqual(verdict.validation_errors, [])

    def test_invented_year_that_cannot_be_cut_out_fails_validation(self) -> None:
        verdict, _ = self.run_live(reply(verdict_json(takeaway="Ran Acme Labs from 2017 until it was sold.")))
        self.assertIn("unsupported_year:2017", verdict.validation_errors)

    def test_server_dates_a_takeaway_that_has_no_year(self) -> None:
        verdict, _ = self.run_live(reply(verdict_json(takeaway="Co-founded Acme Labs, which sells lab tests.")))
        self.assertEqual(verdict.takeaway, f"Co-founded Acme Labs, which sells lab tests (checked in {THIS_YEAR}).")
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


class TestUnprovenEffects(LiveCase):
    """A source shows a payment, role or filing, not what it achieved."""

    URL = "https://lda.gov/own/"
    FILING = {
        "query_org": "PhRMA", "client_name": "PHRMA", "years": [2025], "lobbying_spend_usd": 8410000.0,
        "spend_period": "Q4 2025", "filing_document_url": URL,
    }
    SUMMARY = "reported $8.4M in lobbying expenses for Q4 2025"

    def lobby(self, takeaway: str, handle: str = "jane", receipts: list | None = None, page: str = WIKI_TEXT, **answer_changes):
        """A live lookup where the registries hold one Senate filing, cited unless told otherwise."""
        cited = [{"title": "x", "url": self.URL, "date": "2019", "detail": "Shows its influence on policy."}]
        answer = verdict_json(
            **{"organization": "PhRMA", "tie_category": "ownership_equity", "badge": "Pharma lobby", **answer_changes},
            level=3, takeaway=takeaway, receipts=cited if receipts is None else receipts,
        )
        with patch.dict(REGISTRIES, {"sources": {"senate_lda": {"status": "hit", "data": [self.FILING]}}}):
            return self.run_live(reply(answer), pages={WIKI: page}, handle=handle, display_name=handle)[0]

    def test_model_is_told_not_to_claim_effects(self) -> None:
        _, sent = self.run_live(reply(verdict_json()))
        self.assertIn("not effects", sent[0]["messages"][0]["content"])

    def takeaway(self, text: str, **changes):
        return self.run_live(reply(verdict_json(takeaway=text, **changes)))[0]

    def test_unproven_ending_is_cut_and_the_proven_tie_kept(self) -> None:
        for text in (
            "Co-founded Acme Labs (2021), influencing healthcare policy.",
            "Co-founded Acme Labs (2021), influencing $1.5M of U.S. drug policy.",
            "Co-founded Acme Labs (2021), thereby shaping policy.",
            "Co-founded Acme Labs, influencing policy (2021).",
            "Co-founded Acme Labs, influencing U.S. drug policy (2021).",
        ):
            verdict = self.takeaway(text)
            self.assertEqual((verdict.takeaway, verdict.validation_errors), ("Co-founded Acme Labs (2021).", []), text)

    def test_ending_that_says_more_than_an_effect_is_never_cut(self) -> None:
        """Cutting these would turn a past tie into a current one, or break the sentence."""
        for text in (
            "Paid by Acme Labs, influencing policy from 2015 to 2018.",
            "Paid by Acme Labs, influencing policy until 2021.",
            "Co-founded Acme Labs (2021), shaping drug policy but later ousted.",
            "Co-founded Acme Labs (2021), influencing policy, and sold it.",
            "Co-founded Acme Labs (2021), influencing policy at Pfizer Inc. and other firms.",
            "Co-founded Acme Labs, influencing FDA (Food and Drug Administration) policy in 2021.",
            "Co-founded Acme Labs (2021, influencing policy).",
            "Co-founded Acme Labs, which focuses on influencing health policy (2021).",
            "Fellow influencing drug policy at Acme Labs (2021).",
            "Fellow (2021), influencing drug policy at Acme Labs.",
            "Paid by Acme Labs, influencing policy in the 1990s.",
            "Paid by Acme Labs, influencing policy during the Obama administration.",
            "Paid by Acme Labs, influencing Obama-era drug policy.",
            "Co-founded Acme Labs (2021), influencing policy as its previous chairman.",
            "Works at Acme Labs on research, lobbying, and influencing policy (2021).",
        ):
            verdict = self.takeaway(text)
            self.assertEqual(verdict.takeaway.split(" (checked in")[0].rstrip("."), text.rstrip("."))
            self.assertIn("unproven_effect:takeaway", verdict.validation_errors, text)

    def test_nothing_is_cut_if_the_year_left_is_invented(self) -> None:
        verdict = self.takeaway("Paid by Acme Labs (2017), influencing Obama-era drug policy.")
        self.assertIn("Obama-era", verdict.takeaway)
        self.assertIn("unproven_effect:takeaway", verdict.validation_errors)

    def test_nothing_is_cut_unless_the_named_organization_stays(self) -> None:
        for organization in (None, "Pharmaceutical Research and Manufacturers of America"):
            verdict = self.lobby("Fellow at a drug group (2025), influencing policy.", organization=organization)
            self.assertIn("unproven_effect:takeaway", verdict.validation_errors)

    def test_true_words_after_a_comma_are_kept(self) -> None:
        for text in (
            "Co-founded Acme Labs, shaping its first products, but left in 2021.",
            "Listed by Acme Labs, showing a paid advisory role (2021).",
        ):
            verdict = self.takeaway(text)
            self.assertEqual((verdict.takeaway, verdict.validation_errors), (text, []))

    def test_web_receipt_title_comes_from_the_page_and_not_the_model(self) -> None:
        for page_title, shown in (("Jo Doe - Wikipedia", "Jo Doe - Wikipedia"), ("Is Jo Doe corrupt?", "en.wikipedia.org"),
                                  ("How Acme influences Congress", "en.wikipedia.org"), (" ", "en.wikipedia.org"),
                                  ("a" * 600, "a" * 120)):
            self.page_title = page_title
            fake = [{"title": "Acme money swayed Congress", "url": WIKI, "quote": QUOTE}]
            verdict = self.takeaway("Co-founded Acme Labs (2021).", receipts=fake)
            self.assertEqual((verdict.receipts[0].title, verdict.validation_errors), (shown, []))

    def test_source_whose_name_breaks_a_wording_rule_is_still_shown(self) -> None:
        url, self.page_title = "https://www.independent.co.uk/a", "Jo Doe | The Independent"
        answer = verdict_json(receipts=[{"title": "x", "url": url, "quote": QUOTE}])
        verdict, _ = self.run_live(reply(answer), pages={url: WIKI_TEXT})
        self.assertEqual((verdict.receipts[0].title, verdict.validation_errors), ("Web page", []))

    def test_link_target_hidden_in_a_quote_is_not_shown(self) -> None:
        quote = "In 2021, Doe co-founded [Acme Labs](which swayed Congress_(US)), a membership-based diagnostic health platform"
        verdict = self.takeaway("Co-founded Acme Labs (2021).", receipts=[{"title": "x", "url": WIKI, "quote": quote}])
        self.assertEqual(verdict.receipts[0].detail, "In 2021, Doe co-founded Acme Labs, a membership-based diagnostic health platform")

    def test_unproven_effect_that_cannot_be_cut_out_fails_validation(self) -> None:
        verdict, _ = self.run_live(reply(verdict_json(takeaway="Has a role in influencing policy at Acme Labs (2021).")))
        self.assertEqual(verdict.takeaway, "Has a role in influencing policy at Acme Labs (2021).")
        self.assertEqual(verdict.validation_errors, ["unproven_effect:takeaway"])

    def test_filers_own_sentence_comes_from_the_filing(self) -> None:
        verdict = self.lobby("PhRMA spent $9,999,999 in Q4 2019, influencing healthcare policy.", handle="phrma")
        self.assertEqual((verdict.badge, verdict.level, verdict.tie_category), ("Lobbies Congress", 2, "institutional_lobbying"))
        self.assertEqual(verdict.takeaway, f"PhRMA {self.SUMMARY} (Senate LDA, 2025).")
        receipt = verdict.receipts[0]
        self.assertEqual(
            (receipt.title, receipt.source_type, receipt.date, receipt.detail),
            ("U.S. Senate LDA", "senate_lda", "2025", f"PHRMA {self.SUMMARY}."),
        )
        self.assertEqual(verdict.validation_errors, [])

    def topic_sentence(self, picked: object, listed: list[str], org: str = "PhRMA") -> str:
        """The takeaway for an org's own filing, given the topics the model picked and the filing lists."""
        with patch.dict(self.FILING, {"topics": listed, "query_org": org}):
            verdict = self.lobby(f"{org} lobbies on everything (2025).", handle=org, lobbying_topics=picked)
        self.assertEqual((verdict.level, verdict.validation_errors), (2, []))
        self.listed = verdict.receipts[0].detail
        return verdict.takeaway

    def test_topics_the_model_picks_are_shown_if_the_filing_lists_them(self) -> None:
        listed = ["Budget/Appropriations", "Health Issues", "Medicare/Medicaid", "Trade"]
        for picked, shown in (
            (["Medicare/Medicaid"], ", on topics including Medicare/Medicaid"),
            (["health issues", "Trade"], ", on topics including Health Issues and Trade"),
            (["Drug pricing", "Trade"], ", on topics including Trade"),
            (["Trade", "Health Issues", "Medicare/Medicaid"], ", on topics including Trade and Health Issues"),
            (["Trade", "Trade"], ", on topics including Trade"),
            (["Tobacco"], ""), ([], ""), (None, ""), ("Trade", ""), (5, ""), ([None, ["Trade"]], ""),
        ):
            self.assertEqual(self.topic_sentence(picked, listed), f"PhRMA {self.SUMMARY}{shown} (Senate LDA, 2025).", picked)
        self.assertEqual(self.listed, f"PHRMA {self.SUMMARY}. Topics listed: {', '.join(listed)}.")

    def test_topic_wording_never_claims_to_be_the_full_list(self) -> None:
        for listed, shown in (
            (["Banking"], "on topics including Banking"),
            (["Banking", "Trade"], "on topics including Banking and Trade"),
            (["Clean Air and Water", "Agriculture"], "on topics including Clean Air and Water, and Agriculture"),
        ):
            self.assertEqual(self.topic_sentence(listed, listed), f"PhRMA {self.SUMMARY}, {shown} (Senate LDA, 2025).")

    def test_receipt_shows_the_picked_topic_first(self) -> None:
        listed = [f"T{n}" for n in range(1, 9)]
        self.topic_sentence(["T8"], listed)
        self.assertTrue(self.listed.endswith("Topics listed: T8, T1, T2, T3, T4, T5 and 2 more."))
        with patch.dict(self.FILING, {"topics": listed}):
            person = self.lobby("Fellow at PhRMA (2025).", lobbying_topics=["T8"])
        self.assertIn("Topics listed: T8, T1", person.receipts[0].detail)

    def test_topics_are_added_even_beside_a_web_page(self) -> None:
        quote = "PhRMA sued the agency in 2023 over how drug prices are set"
        with patch.dict(self.FILING, {"topics": ["Health Issues", "Trade"]}):
            verdict = self.lobby(
                "PhRMA reported $80K in lobbying expenses, on topics including Tobacco (2025).", handle="phrma", page=quote,
                receipts=[{"title": "News", "url": WIKI, "quote": quote}, {"title": "x", "url": self.URL}],
                lobbying_topics=["Trade"],
            )
        self.assertEqual(verdict.takeaway, f"PhRMA {self.SUMMARY}, on topics including Trade (Senate LDA, 2025).")

    def test_topics_never_push_a_proven_finding_over_the_length_limit(self) -> None:
        picked = ["Financial Institutions/Investments/Securities", "Waste"]
        for length, ending in ((86, ", on topics including Waste (Senate LDA, 2025)."), (140, "for Q4 2025 (Senate LDA, 2025).")):
            org = "Long Name " * 14
            self.assertTrue(self.topic_sentence(picked, [*picked, "Trade"], org[:length].strip()).endswith(ending), length)

    def test_model_is_asked_for_topics_and_shown_the_filings_list(self) -> None:
        with patch.dict(self.FILING, {"topics": ["Health Issues"]}):
            self.lobby("PhRMA lobbies (2025).", handle="phrma")
        sent = self.asked[0][1]
        self.assertIn('"topics": ["Health Issues"]', sent["messages"][-1]["content"])
        self.assertIn("lobbying_topics", sent["tools"][1]["function"]["parameters"]["properties"])
        self.assertIn("lobbying_topics", sent["messages"][0]["content"])

    def test_someone_elses_tie_to_the_filer_is_kept(self) -> None:
        verdict = self.lobby("Fellow at PhRMA (2025), influencing drug policy.")
        self.assertEqual((verdict.badge, verdict.takeaway), ("Pharma lobby", "Fellow at PhRMA (2025)."))
        self.assertEqual(verdict.receipts[0].detail, f"PHRMA {self.SUMMARY}.")
        self.assertEqual(verdict.validation_errors, [])

    def test_lobbying_amount_beside_someone_elses_tie_must_match_the_filing(self) -> None:
        for text, errors in (
            ("Fellow at PhRMA, which reported $8.4M in lobbying expenses for Q4 2025.", []),
            ("Fellow at PhRMA, which spent $8.41 million on lobbying in the fourth quarter of 2025.", []),
            ("Fellow at PhRMA (2025).", []),
            ("Fellow at PhRMA, which reported $8.4M in lobbying expenses for the fourth quarter (Q4) of 2025 (Senate LDA, 2025).", []),
            ("Fellow at PhRMA, which reported $8.4M in lobbying expenses for 2025 (Q4).", []),
            ("Fellow at PhRMA, which reported $8.4M in lobbying expenses for Q4 2025 (U.S. Senate LDA, 2025).", []),
            ("Fellow at PhRMA, which reported $8.4M in lobbying expenses for Q4 2025 (Senate filing, 2025).", []),
            ("Fellow at PhRMA, which in the 4th quarter of 2025 spent $8.4M on lobbying.", []),
            ("Fellow at PhRMA, which spent $8.4M on lobbying (4Q 2025).", []),
            ("Fellow at PhRMA, which spent $8.4M on lobbying in 2025's fourth quarter.", []),
            ("Fellow at PhRMA, which reported $99M in lobbying expenses for Q4 2025.", ["unsupported_amount:$99M"]),
            # The filing covers one quarter, so this would understate the year.
            ("Fellow at PhRMA, which spent $8.4M on lobbying in 2025.", ["unsupported_amount:$8.4M"]),
            ("Fellow at PhRMA, which spent $8.4M on lobbying in 2025 (Q4 2025 filing).", ["unsupported_amount:$8.4M"]),
            ("In 2025 PhRMA, a client, spent $8.4M on lobbying, per its Q4 2025 filing.", ["unsupported_amount:$8.4M"]),
            ("Fellow at PhRMA, which spent $8.4M on lobbying in Q3 2025 and more in Q4 2025.", ["unsupported_amount:$8.4M"]),
            ("Fellow at PhRMA, which spent $8.4M on lobbying from Q1 2025 to Q4 2025.", ["unsupported_amount:$8.4M"]),
            ("Fellow at PhRMA, which spent $8.4M on lobbying in Q3 and Q4 2025.", ["unsupported_amount:$8.4M"]),
            ("Fellow at PhRMA, which spends $8.4M a year on lobbying (Q4 2025).", ["unsupported_amount:$8.4M"]),
            ("Fellow at PhRMA, which had an $8.4M-a-day lobbying budget in Q4 2025.", ["unsupported_amount:$8.4M"]),
        ):
            self.assertEqual(self.lobby(text).validation_errors, errors, text)

    def test_first_date_after_a_lobbying_amount_must_be_its_quarter(self) -> None:
        quote = "Jane has been a fellow at PhRMA since 2021"
        receipts = [{"title": "News", "url": WIKI, "quote": quote}, {"title": "x", "url": self.URL}]
        for text, errors in (
            ("Fellow at PhRMA since 2021, which reported $8.4M in lobbying expenses for Q4 2025.", []),
            ("Fellow at PhRMA, which has spent $8.4M on lobbying since 2021, per its Q4 2025 filing.", ["unsupported_amount:$8.4M"]),
        ):
            self.assertEqual(self.lobby(text, page=quote, receipts=receipts).validation_errors, errors, text)

    def test_amount_in_a_badge_is_checked(self) -> None:
        verdict = self.lobby("Fellow at PhRMA (2025).", badge="$99M lobby fellow")
        self.assertEqual(verdict.validation_errors, ["unsupported_amount:$99M"])

    def test_amount_from_a_filing_that_is_not_cited_does_not_count(self) -> None:
        receipts = [{"title": "News", "url": WIKI, "quote": "Jane has been a fellow at PhRMA since 2021"}]
        text = "Fellow at PhRMA, which reported $8.4M in lobbying expenses for Q4 2025."
        verdict = self.lobby(text, page=receipts[0]["quote"], receipts=receipts)
        self.assertIn("unsupported_amount:$8.4M", verdict.validation_errors)

    def test_amount_from_a_web_page_must_be_in_the_quote(self) -> None:
        quote = "In 2021, Acme Labs paid Doe $1.25 million for his work as an adviser"
        for amount, errors in (("$1.25M", []), ("$1.3M", []), ("$5M", ["unsupported_amount:$5M"])):
            answer = verdict_json(takeaway=f"Paid {amount} by Acme Labs (2021).", receipts=[{"title": "x", "url": WIKI, "quote": quote}])
            verdict, _ = self.run_live(reply(answer), pages={WIKI: quote + ". It once raised $5M."})
            self.assertEqual(verdict.validation_errors, errors)

    def test_a_number_in_the_filers_name_needs_no_other_proof(self) -> None:
        with patch.dict(self.FILING, {"client_name": "3M COMPANY", "query_org": "3M"}):
            verdict = self.lobby("3M lobbies Congress (2025).", handle="3m", organization="3M")
        self.assertEqual((verdict.level, verdict.validation_errors), (2, []))

    def payments(self, text: str, cms: dict, cite: str = "", **receipt) -> list[str]:
        """The errors for a finding that cites the payment records in `cms`."""
        cited = {"title": "CMS", "url": cite or cms["cms_url"], "date": "2025", "detail": "7 records", **receipt}
        sources = {"openfec": None, "cms_open_payments": {"status": "hit", "data": cms}}
        with patch.dict(REGISTRIES, {"sources": sources}):
            return self.run_live(reply(verdict_json(takeaway=text, receipts=[cited])))[0].validation_errors

    CMS = {"cms_url": "https://openpaymentsdata.cms.gov/search?keyword=1", "npi_url": "https://npiregistry.cms.hhs.gov/provider-view/1",
           "total_usd": 18432.55, "row_count": 7, "years": ["2025"], "top_manufacturers": [{"name": "Acme Labs", "usd": 12000.0}]}

    def test_payment_total_over_several_years_is_not_given_for_one(self) -> None:
        cms = {**self.CMS, "years": ["2025", "2024"]}
        for years, errors in (("in 2024 and 2025", []), ("from 2024 to 2025", []), ("in 2024-25", []), ("in 2025", ["unsupported_amount:$18,400"])):
            self.assertEqual(self.payments(f"Received $18,400 from firms led by Acme Labs {years}.", cms), errors, years)

    def test_numbers_in_a_web_pages_title_are_not_checked(self) -> None:
        quote = "In 2021, Acme Labs hired Doe as an adviser to its board"
        self.page_title = "The 10,000 biggest deals of $5M"
        answer = verdict_json(takeaway="Adviser to Acme Labs (2021).", receipts=[{"title": "x", "url": WIKI, "quote": quote}])
        verdict, _ = self.run_live(reply(answer), pages={WIKI: quote})
        self.assertEqual((verdict.receipts[0].title, verdict.validation_errors), ("The 10,000 biggest deals of $5M", []))

    def test_page_that_only_shows_who_the_doctor_is_proves_no_payment(self) -> None:
        errors = self.payments("Received $18,400 from firms led by Acme Labs (2025).", self.CMS, cite=self.CMS["npi_url"])
        self.assertEqual(errors, ["unsupported_amount:$18,400"])

    def test_amount_in_a_filing_title_is_checked(self) -> None:
        errors = self.payments("Received payments from Acme Labs (2025).", self.CMS, title="CMS: $90,000")
        self.assertEqual(errors, ["unsupported_amount:$90,000"])

    def test_donations_are_checked(self) -> None:
        fec = {"contributor": "Jane Doe", "sample_count": 3, "sample_total_usd": 2750.0, "latest_date": "2024-05-01",
               "committees": ["100K WOMEN PAC"], "url": "https://www.fec.gov/data/receipts/individual-contributions/?contributor_name=Jane+Doe"}
        for amount, errors in (("$2,750", []), ("$99,000", ["unsupported_amount:$99,000"])):
            receipt = {"title": "FEC", "url": fec["url"], "date": "2024", "detail": "To 100K WOMEN PAC"}
            answer = verdict_json(takeaway=f"Gave {amount} to 100K Women PAC (2024).", receipts=[receipt])
            with patch.dict(REGISTRIES, {"sources": {"openfec": {"status": "hit", "data": fec}}}):
                self.assertEqual(self.run_live(reply(answer))[0].validation_errors, errors)

    def test_payment_records_prove_the_total_and_each_company(self) -> None:
        for amount, detail, errors in (
            ("$18,400", "7 records", []), ("$12,000", "7 records", []),
            ("$7", "7 records", ["unsupported_amount:$7"]), ("$12K", "Total $90,000", ["unsupported_amount:$90,000"]),
        ):
            found = self.payments(f"Received {amount} from Acme Labs (2025).", self.CMS, detail=detail)
            self.assertEqual(found, errors, amount)

    def test_filers_other_tie_and_its_quote_are_kept_word_for_word(self) -> None:
        quote = "PhRMA sued the agency in 2023, influencing how drug prices are set"
        verdict = self.lobby(
            "PhRMA sued the agency over drug prices (2023).", handle="phrma", page=quote,
            receipts=[{"title": "News", "url": WIKI, "quote": quote}, {"title": "x", "url": self.URL}],
        )
        self.assertEqual(verdict.takeaway, "PhRMA sued the agency over drug prices (2023).")
        self.assertEqual([r.detail for r in verdict.receipts], [quote, f"PHRMA {self.SUMMARY}."])
        self.assertEqual(verdict.validation_errors, [])

    def test_filers_lobbying_sentence_comes_from_the_filing_even_beside_a_web_page(self) -> None:
        quote = "PhRMA sued the agency in 2023 over how drug prices are set"
        for text, category in (
            ("PhRMA reported $80K in lobbying expenses for Q4 2025.", "none"),
            ("PhRMA spent $99M to lobby Congress in 2025.", "none"),
            ("PhRMA paid lobbyists $99M in 2025.", "none"),
            ("PhRMA reported $99M in Senate LDA expenses for 2025.", "none"),
            ("PhRMA spent $99M in Washington in 2025.", "institutional_lobbying"),
        ):
            verdict = self.lobby(
                text, handle="phrma", page=quote, tie_category=category,
                receipts=[{"title": "News", "url": WIKI, "quote": quote}, {"title": "x", "url": self.URL}],
            )
            self.assertEqual(verdict.takeaway, f"PhRMA {self.SUMMARY} (Senate LDA, 2025).")
            self.assertEqual([r.url for r in verdict.receipts], [self.URL])
            self.assertEqual((verdict.level, verdict.validation_errors), (2, []))

    def test_filers_full_name_or_congress_is_not_another_organization(self) -> None:
        full = "Pharmaceutical Research and Manufacturers of America"
        for organization, text in ((full, f"{full} spent $99M lobbying in 2025."), ("Congress", "PhRMA spent $99M lobbying Congress in 2025."),
                                   ("U.S. Senate", "PhRMA spent $99M lobbying the U.S. Senate in 2025.")):
            quote = f"{organization} heard from PhRMA about how drug prices are set"
            with patch.dict(self.FILING, {"client_name": f"{full.upper()} (PhRMA)"}):
                verdict = self.lobby(
                    text, handle="phrma", page=quote, organization=organization,
                    receipts=[{"title": "News", "url": WIKI, "quote": quote}, {"title": "x", "url": self.URL}],
                )
            self.assertEqual(verdict.takeaway, f"PhRMA {self.SUMMARY} (Senate LDA, 2025).")

    def test_filers_finding_that_is_not_about_lobbying_is_kept(self) -> None:
        text = quote = "PhRMA is a trade group that published a drug price plan in 2023."
        verdict = self.lobby(
            text, handle="phrma", page=quote, tie_category="institutional_lobbying",
            receipts=[{"title": "News", "url": WIKI, "quote": quote}, {"title": "x", "url": self.URL}],
        )
        self.assertEqual((verdict.takeaway, verdict.validation_errors), (text, []))

    def test_filers_tie_to_another_group_that_lobbied_is_kept(self) -> None:
        text = quote = "PhRMA gave $5 million to Patients First, a group that lobbied against the pricing bill in 2023."
        verdict = self.lobby(
            text, handle="phrma", page=quote, organization="Patients First",
            receipts=[{"title": "News", "url": WIKI, "quote": quote}, {"title": "x", "url": self.URL}],
        )
        self.assertEqual((verdict.takeaway, len(verdict.receipts), verdict.validation_errors), (text, 2, []))

    def test_order_of_cited_filings_does_not_matter(self) -> None:
        other = {**self.FILING, "query_org": "Comcast", "client_name": "COMCAST", "filing_document_url": "https://lda.gov/other/"}
        cited = [{"title": "x", "url": self.URL}, {"title": "x", "url": other["filing_document_url"]}]
        text = "PhRMA is owned by Comcast (2025)."
        for receipts in (cited, cited[::-1]):
            answer = verdict_json(organization="Comcast", takeaway=text, receipts=receipts)
            with patch.dict(REGISTRIES, {"sources": {"senate_lda": {"status": "hit", "data": [self.FILING, other]}}}):
                verdict, _ = self.run_live(reply(answer), handle="phrma", display_name="phrma")
            self.assertEqual((verdict.takeaway, verdict.validation_errors), (text, []))

    def test_model_cannot_pass_off_its_own_words_as_a_quote(self) -> None:
        url = "https://www.fec.gov/data/x"
        fec = {"status": "hit", "data": {"url": url, "latest_date": "2025-01-01"}}
        filing = {"title": "FEC", "source_type": "web", "url": url, "date": "2025", "detail": "Swayed the 2025 race."}
        answer = verdict_json(takeaway="Gave to Acme Labs PAC (2025).", receipts=[filing])
        with patch.dict(REGISTRIES, {"sources": {"openfec": fec}}):
            verdict, _ = self.run_live(reply(answer))
        self.assertEqual(verdict.validation_errors, ["unproven_effect:receipt[0].detail"])


class TestBackupModel(LiveCase):
    def hosts(self) -> list[str]:
        return ["gemini" if "googleapis" in endpoint else "groq" for endpoint, _ in self.asked]

    def test_gemini_goes_first(self) -> None:
        self.run_live(reply(verdict_json()))
        self.assertEqual(self.hosts(), ["gemini", "gemini"])

    def test_groq_takes_over_when_gemini_is_out_of_quota(self) -> None:
        verdict, _ = self.run_live([SEARCHES, llm.QuotaError("402"), *reply(verdict_json())])
        self.assertEqual((verdict.level, self.hosts()), (3, ["gemini", "gemini", "groq", "groq"]))
        self.assertEqual(len(self.searched), 1)  # The same search is not paid for twice.
        self.assertEqual(self.meta["model_provider"], "groq")

    def test_a_provider_without_a_key_is_skipped(self) -> None:
        self.run_live(reply(verdict_json()), keys={"GROQ_API_KEY": "k", "EXA_API_KEY": "k"})
        self.assertEqual(self.hosts(), ["groq", "groq"])

    def test_error_is_raised_when_every_model_fails(self) -> None:
        with self.assertRaises(llm.QuotaError):
            self.run_live([llm.QuotaError("402"), llm.QuotaError("429")])

    def test_failed_search_does_not_blame_the_model(self) -> None:
        with patch.object(web_search, "search", side_effect=web_search.SearchError("down")):
            with self.assertRaises(web_search.SearchError):
                self.run_live([SEARCHES] * 4)
        self.assertEqual(self.hosts(), ["gemini"])


class TestQuota(unittest.TestCase):
    def test_live_lookup_does_not_sit_out_a_rate_limit(self) -> None:
        def limited(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "limit", {"Retry-After": "7"}, io.BytesIO(b"{}"))

        with patch.object(llm.urllib.request, "urlopen", limited), patch.object(llm.time, "sleep") as sleep:
            with self.assertRaises(llm.QuotaError):
                llm.post_json_with_retry("https://x.test", {}, {}, wait_for_quota=False)
            sleep.assert_not_called()

    def post(self, *replies, wait_for_quota: bool = False):
        """Send one request. Each reply is a dict, or a status code and body for an error."""
        self.sent, waiting = [], list(replies)

        def server(req, timeout):
            self.sent.append(req.data)
            answer = waiting.pop(0)
            if isinstance(answer, dict):
                return io.BytesIO(json.dumps(answer).encode())
            raise urllib.error.HTTPError(req.full_url, answer[0], "error", {}, io.BytesIO(answer[1].encode()))

        with patch.object(llm.urllib.request, "urlopen", server), patch.object(llm.time, "sleep") as self.sleep:
            return llm.post_json_with_retry("https://x.test", {"a": 1}, {}, wait_for_quota=wait_for_quota)

    # What Groq sends when it cannot read the model's own reply. Shortened from a real answer.
    UNREADABLE = (400, json.dumps({"error": {
        "message": "Parsing failed. The model generated output that could not be parsed.",
        "type": "invalid_request_error", "code": "output_parse_failed", "failed_generation": "We have a result " + "x" * 600,
    }}))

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
        bodies = ('{"error": {"message": "See \'failed_generation\'"}}', '[{"error": {"message": "bad key"}}]', '{"error": "failed_generation"}',
                  "not json", "", "null")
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
    # What Groq really sent when the owner's Mac used a VPN.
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
        for reply, kind in [(self.NETWORK, llm.NetworkRefusedError), ((401, "{}"), llm.KeyRefusedError), ((403, "{}"), llm.KeyRefusedError),
                            ((400, '{"error":{"message":"API key not valid."}}'), llm.KeyRefusedError)]:
            with self.answer(reply), self.assertRaises(kind):
                llm.post_json_with_retry("https://x.test", {}, {}, wait_for_quota=False)

    def test_checks_a_service_without_asking_its_model_anything(self) -> None:
        with patch.dict(llm.os.environ, {"GROQ_API_KEY": "k", "GEMINI_API_KEY": "k"}):
            for provider in ("groq", "gemini"):
                for reply, state in [((200, "{}"), "reachable"), (self.NETWORK, "network_refused"), ((401, "{}"), "key_refused"),
                                     ((429, "{}"), "reachable"), ((500, "{}"), "no_answer"), (TimeoutError(), "no_answer"),
                                     (urllib.error.URLError("down"), "no_answer")]:
                    with self.answer(reply):
                        self.assertEqual(llm.check_service(provider), state)
                    self.assertEqual([req.get_method() for req in self.asked], ["GET"])
                    self.assertIn("/models", self.asked[0].full_url)


if __name__ == "__main__":
    unittest.main()
