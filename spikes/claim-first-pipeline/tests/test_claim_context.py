"""Offline tests for Claim Context: its researcher, its verifier rules and the parallel merge."""

from __future__ import annotations

import json
import sys
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import claim_context  # noqa: E402
import combined  # noqa: E402
import llm  # noqa: E402
import option_c  # noqa: E402
import stage1  # noqa: E402
import verifier  # noqa: E402
from fake_http import answering  # noqa: E402
from schemas import ClaimContext, Receipt, Stage1TriageOutput, Stage2Verdict  # noqa: E402
from verifier import VerificationResult  # noqa: E402

URL = "https://health.example.gov/celery"
PAGE = {"title": "Celery juice", "url": URL, "text": "No trials show celery juice treats thyroid disease."}


SAID = {"caption": "My celery story", "speech": "So I stopped taking my pills in March and just drank celery juice."}


def _triage(**overrides: Any) -> Stage1TriageOutput:
    values: dict[str, Any] = {
        "should_investigate": True, "trigger_reason": "claim_detected", "trigger_time_sec": 2.0,
        "handle": "examplevoice", "display_name": "Example Voice", "domain": "health_pharma",
        "claim_query": "Celery juice cures thyroid disease",
        "transcript_summary": "Says drinking celery juice replaced thyroid medication.",
    }
    return Stage1TriageOutput(**{**values, **overrides})


def _draft(**overrides: Any) -> dict[str, Any]:
    return {
        "claims": [{"number": 1, "found": "No trials", "result": "misleading"}],
        "lead_claim": 1, "decision": "write_note", "wrong_impression": "That celery juice can replace medication", "badge": "No thyroid trials",
        "takeaway": "No clinical trials show celery juice treats thyroid disease.",
        "context_category": "factual_error", "receipts": [{"title": "Celery", "url": URL}], **overrides,
    }


SOUND = [{"number": 1, "found": "It works", "result": "holds_up"}]
UNCLEAR = [{"number": 1, "found": "Mixed", "result": "unclear"}]


def _call(name: str, **arguments: Any) -> dict[str, Any]:
    return {"tool_calls": [{"id": name, "function": {"name": name, "arguments": json.dumps(arguments)}}]}


class _Script:
    """Plays back model replies and keeps what the model was shown."""

    def __init__(self, *replies: dict[str, Any]) -> None:
        self.replies = list(replies)
        self.tools: list[str] = []
        self.shown = ""

    def __call__(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        self.tools = [t["function"]["name"] for t in tools]
        self.shown = json.dumps(messages, ensure_ascii=False)
        return self.replies.pop(0)


def _approve(*_: Any, **__: Any) -> VerificationResult:
    return VerificationResult(supported=True, status="approved", reason="ok", verified_urls=[URL])


def _run(*replies: dict[str, Any], verify_fn: Any = _approve, triage: Any = None) -> dict[str, Any]:
    return claim_context.run_claim_context(
        triage or _triage(), ask=_Script(*replies), search=lambda q: [PAGE], verify_fn=verify_fn)


class ResearcherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repeats = patch.object(claim_context, "badge_repeats_claim", return_value=False).start()
        self.addCleanup(patch.stopall)

    def test_a_badge_that_repeats_the_false_claim_is_replaced(self) -> None:
        self.repeats.side_effect = lambda claim, badge, **_: badge == "Celery cures thyroid"
        search = _call("web_search", query="q")
        for badge, shown in (("Celery cures thyroid", claim_context.PLAIN_BADGE), ("No thyroid trials", "No thyroid trials")):
            note = _run(search, _call("submit_claim_context", **_draft(badge=badge)))["claim_context"]
            self.assertEqual((note.badge, note.takeaway), (shown, _draft()["takeaway"]))
        self.repeats.reset_mock()  # These two are meant to be about the claim, not against it.
        for decision in ("defensible", "evidence_split"):
            _run(search, _call("submit_claim_context", **_draft(decision=decision, still_stands="yes", claims=UNCLEAR)))
        self.repeats.assert_not_called()

    def test_every_claim_stage_1_found_is_looked_up_unless_it_is_an_opinion(self) -> None:
        """Left to itself, the model listed one claim or none on 17 of 60 clips where Stage 1 had 3 or 4 (D146)."""
        found = ["Phones make us dependent", "Modern life is worse", "Fasting clears the mind"]
        for listed, opinions, looked_up in (
            ([{"claim": "We depend on phones", "query": "phones", "covers": [1]}], [2], ["phones", "Fasting clears the mind"]),
            ([{"claim": "Phones and fasting", "query": "both", "covers": [1, "3"]}], [2], ["both"]),
            ([], [], found),
            ([{"claim": f"New {n}", "query": f"new {n}", "covers": []} for n in range(3)], "x", ["new 0", "new 1", "new 2", found[0]]),
        ):
            with self.subTest(looked_up=looked_up):
                searched: list[str] = []
                answers = [{"number": n, "found": "x", "result": "misleading"} for n in range(1, len(looked_up) + 1)]
                ask = _Script(_call("list_claims", claims=listed, opinions=opinions), _call("submit_claim_context", **_draft(claims=answers)))
                result = claim_context.run_claim_context(_triage(claims=found), ask=ask, verify_fn=_approve,
                                                         search=lambda q: searched.append(q) or [PAGE])
                self.assertEqual(sorted(searched), sorted(looked_up))
                self.assertEqual((result["outcome"], result["draft"]["unanswered"]), ("shown", []))
                given = json.loads(json.loads(ask.shown)[1]["content"])["claims_found"]
                self.assertEqual(given, {"1": found[0], "2": found[1], "3": found[2]})
        ask = _Script(_call("list_claims", claims=[]), _call("web_search", query="q"), _call("submit_claim_context", **_draft()))
        claim_context.run_claim_context(_triage(), ask=ask, verify_fn=_approve, search=lambda q: [PAGE])
        self.assertNotIn("claims_found", json.loads(json.loads(ask.shown)[1]["content"]))  # An older app sends no list.

    def test_any_misleading_claim_without_a_note_is_sent_back_once(self) -> None:
        """On clip 162 the misleading claim was not the lead one, so nobody asked about it (D151)."""
        listing = _call("list_claims", claims=[{"claim": "It needs dependence", "query": "a"}, {"claim": "It needs poverty", "query": "b"}])
        found = [{"number": 1, "found": "x", "result": "holds_up"}, {"number": 2, "found": "y", "result": "misleading"}]
        for decision in ("no_note_needed", "defensible", "not_enough_evidence"):
            quiet = _call("submit_claim_context", **_draft(decision=decision, claims=found, lead_claim=1, still_stands="yes"))
            note = _call("submit_claim_context", **_draft(claims=found, lead_claim=2))
            with self.subTest(decision):
                self.assertEqual(_run(listing, quiet, note)["draft"]["lead_claim"], "It needs poverty")
                self.assertEqual(_run(listing, quiet, quiet)["draft"]["decision"], decision)  # Its second answer stands.
        noted = _call("submit_claim_context", **_draft(claims=found, lead_claim=1))
        self.assertEqual(_run(listing, noted)["draft"]["decision"], "write_note")  # A note is showing, so it is not asked.

    def test_gray_is_still_for_claims_with_some_evidence(self) -> None:
        """The line on plain facts wiped out every gray badge in the first run with it (D153)."""
        self.assertIn("not a plain fact", claim_context.RESEARCHER_PROMPT)

    def test_in_a_reaction_the_poster_is_checked(self) -> None:
        """The owner's rule (D152). On clip 175 Kimi corrected the man that the poster was already correcting."""
        for prompt in (claim_context.RESEARCHER_PROMPT, option_c.OPTION_C_SYSTEM_PROMPT, stage1.PROMPT):
            self.assertIn("person who posted", prompt)
        self.assertIn("someone they react to", json.dumps(claim_context.LIST_TOOL))

    def test_a_misheard_word_is_not_the_speakers_mistake(self) -> None:
        """Parakeet wrote "an adequate" for "inadequate" on clip 100, and Kimi corrected the speaker for it (D149)."""
        for prompt in (claim_context.RESEARCHER_PROMPT, option_c.OPTION_C_SYSTEM_PROMPT):
            self.assertIn("misheard", prompt)
        self.assertIn("same transcript", claim_context.RESEARCHER_PROMPT)

    def test_gray_is_not_for_confirming_a_plain_fact(self) -> None:
        self.assertIn("Never use defensible to confirm a plain fact", claim_context.RESEARCHER_PROMPT)

    def test_it_stops_before_the_next_call_once_the_viewer_has_left(self) -> None:
        # Each number is how many model calls, searches and checks may run before they swipe away.
        script = [_call("web_search", query="q"), _call("submit_claim_context", **_draft())]
        for calls in range(4):
            with self.subTest(calls=calls):
                used: list[str] = []
                replies = _Script(*script)
                with self.assertRaises(claim_context.ViewerLeft):
                    claim_context.run_claim_context(
                        _triage(), viewer_is_there=lambda: len(used) < calls,
                        ask=lambda *a: used.append("model") or replies(*a),
                        search=lambda q: used.append("search") or [PAGE],
                        verify_fn=lambda *a, **k: used.append("check") or _approve())
                self.assertEqual(used, ["model", "search", "model", "check"][:calls])

    def test_a_wrong_detail_gets_a_gray_note_when_the_point_still_stands(self) -> None:
        for still_stands, finding in {"yes": "detail", "no": "corrected", None: "corrected"}.items():
            with self.subTest(still_stands):
                asked: dict[str, Any] = {}
                result = _run(_call("web_search", query="q"),
                              _call("submit_claim_context", **_draft(still_stands=still_stands)),
                              verify_fn=lambda *a, **options: asked.update(options) or _approve())
                self.assertEqual((result["outcome"], result["claim_context"].finding), ("shown", finding))
                self.assertIs(asked["detail"], finding == "detail")
        self.assertIn("put the correct fact in place of the wrong one", claim_context.VERIFIER_PROMPT)

    def test_an_open_argument_is_not_a_wrong_detail(self) -> None:
        result = _run(_call("web_search", query="q"),
                      _call("submit_claim_context", **_draft(still_stands="yes", correction="arguable")))
        self.assertEqual((result["outcome"], result["draft"]["overruled"]), ("no_note_needed", "write_note"))

    def test_a_misleading_claim_is_shown_instead_of_a_wrong_detail(self) -> None:
        # Otherwise a small slip would count toward "Several claims need context".
        listing = _call("list_claims", claims=[{"claim": "It cures", "query": "a"}, {"claim": "It is free", "query": "b"}])
        both = _call("submit_claim_context", **_draft(
            still_stands="yes", claims=[{"number": n, "found": "x", "result": "misleading"} for n in (1, 2)],
            other_notes=[{"number": 2, "badge": "Not free", "takeaway": "It costs $20.", "receipts": [{"url": URL}]}]))
        note = _run(listing, both)["claim_context"]
        self.assertEqual((note.badge, note.takeaway, note.finding), ("Not free", "It costs $20.", "corrected"))

    def test_an_overruled_decision_is_kept_with_the_draft(self) -> None:
        # Otherwise a run cannot tell "the model wanted silence" from "our rule dropped its note".
        search = _call("web_search", query="q")
        for draft, overruled in (
                (_draft(still_stands="yes", correction="arguable"), "write_note"),
                (_draft(decision="defensible", still_stands="no"), "defensible"),
                (_draft(decision="no_note_needed", still_stands="yes"), None)):
            with self.subTest(draft["decision"]):
                submit = _call("submit_claim_context", **draft)
                result = _run(search, submit, submit)  # Silence on a misleading claim is asked about once.
                self.assertIsNone(result["claim_context"])
                self.assertEqual(result["draft"].get("overruled"), overruled)

    def test_the_field_order_makes_the_model_judge_before_it_decides(self) -> None:
        # Asked after the decision, the model only defends what it already chose.
        fields = list(claim_context.SUBMIT_TOOL["function"]["parameters"]["properties"])
        self.assertEqual(fields[:7], ["claims", "lead_claim", "main_point", "corrected", "still_stands", "correction", "decision"])

    def test_every_claim_is_listed_searched_and_answered(self) -> None:
        listing = _call("list_claims", claims=[{"claim": "It cures", "query": "a"}, {"claim": "A home test proved it", "query": "b"}])
        one = [{"number": 1, "found": "No trials", "result": "misleading"}]
        both = [*one, {"number": 2, "found": "Works", "result": "holds_up"}]
        searched: list[str] = []
        script = _Script(listing, _call("submit_claim_context", **_draft(claims=one)), _call("submit_claim_context", **_draft(claims=both)))
        offered: list[list[str]] = []

        def ask(messages: Any, tools: Any) -> dict[str, Any]:
            offered.append([t["function"]["name"] for t in tools])
            return script(messages, tools)

        result = claim_context.run_claim_context(
            _triage(), ask=ask, search=lambda q: searched.append(q) or [PAGE], verify_fn=_approve)
        self.assertEqual((result["outcome"], sorted(searched), script.replies), ("shown", ["a", "b"], []))
        self.assertEqual(offered[:2], [["list_claims"], ["web_search", "submit_claim_context"]])
        self.assertIn("not answered for claims [2]", script.shown)
        # Asked only once, so a model that keeps skipping one still gets its answer through.
        stubborn = _call("submit_claim_context", **_draft(claims=one))
        self.assertEqual(_run(listing, stubborn, stubborn)["outcome"], "shown")

    def test_the_verifier_judges_the_claim_the_note_is_about(self) -> None:
        seen: list[str] = []

        def verify(triage: Stage1TriageOutput, **_: Any) -> VerificationResult:
            seen.append(triage.claim_query)
            return _approve()

        listing = _call("list_claims", claims=[{"claim": "It cures", "query": "a"}, {"claim": "A home test proved it", "query": "b"}])
        for lead in (2, None, 9):
            answers = [{"number": n, "found": "x", "result": "unclear"} for n in (1, 2)]
            _run(listing, _call("submit_claim_context", **_draft(lead_claim=lead, claims=answers)), verify_fn=verify)
        self.assertEqual(seen, ["A home test proved it"] + ["Celery juice cures thyroid disease"] * 2)

    def test_several_misleading_claims_share_a_general_badge(self) -> None:
        listing = _call("list_claims", claims=[{"claim": c, "query": c} for c in ("It cures", "It is free", "It is new")])
        answers = [{"number": n, "found": "x", "result": "misleading"} for n in (1, 2, 3)]
        others = [{"number": n, "badge": f"Badge {n}", "takeaway": f"Fact {n}.", "receipts": [{"url": URL}]} for n in (2, 3)]
        submit = _call("submit_claim_context", **_draft(claims=answers, other_notes=[*others, others[0], "x", {"number": 9}]))

        def run(rejected: tuple[str, ...]) -> tuple[Any, list[str]]:
            seen: list[str] = []

            def verify(triage: Stage1TriageOutput, **_: Any) -> VerificationResult:
                seen.append(triage.claim_query)
                if triage.claim_query in rejected:
                    return VerificationResult(supported=False, status="rejected", reason="no", verified_urls=[])
                return _approve()
            return _run(listing, submit, verify_fn=verify), sorted(seen)

        result, seen = run(())
        note = result["claim_context"]
        self.assertEqual(seen, ["It cures", "It is free", "It is new"])  # Each is checked on its own.
        self.assertEqual(note.badge, claim_context.SEVERAL_BADGE)
        self.assertEqual(note.takeaway.split("\n"), ["• " + _draft()["takeaway"], "• Fact 2.", "• Fact 3."])
        self.assertEqual([r.url for r in note.receipts], [URL])
        # Only what was proven is shown, and one alone keeps its own badge.
        self.assertEqual(run(("It cures", "It is new"))[0]["claim_context"].badge, "Badge 2")
        self.assertEqual(run(("It is free", "It is new"))[0]["claim_context"].badge, "No thyroid trials")
        self.assertEqual(run(("It cures", "It is free", "It is new"))[0]["outcome"], "rejected")

    def test_each_point_is_a_bullet_and_one_alone_is_not(self) -> None:
        for said, shown in (("One.\n\n- Two.\n• Three.", "• One.\n• Two.\n• Three."), ("• Only.", "Only.")):
            result = _run(_call("web_search", query="q"), _call("submit_claim_context", **_draft(takeaway=said)))
            self.assertEqual(result["claim_context"].takeaway, shown)

    def test_split_evidence_is_said_plainly_and_checked(self) -> None:
        asked: dict[str, Any] = {}

        def verify(*_: Any, **options: Any) -> VerificationResult:
            asked.update(options)
            return _approve()

        submit = _call("submit_claim_context", **_draft(decision="evidence_split", wrong_impression=None, takeaway="Studies differ.", claims=UNCLEAR))
        result = _run(_call("web_search", query="q"), submit, verify_fn=verify)
        self.assertEqual((result["outcome"], asked["split"], result["claim_context"].finding), ("evidence_split", True, "arguable"))
        self.assertEqual(result["claim_context"].takeaway, f"• {claim_context.SPLIT_LINE}\n• Studies differ.")

    def test_an_unclear_claim_is_asked_about_once(self) -> None:
        unclear = _draft(claims=[{"number": 1, "found": "Mixed", "result": "unclear"}])
        quiet = _call("submit_claim_context", **{**unclear, "decision": "no_note_needed"})
        split = _call("submit_claim_context", **{**unclear, "decision": "evidence_split"})
        search = _call("web_search", query="q")
        self.assertEqual(_run(search, quiet, split)["outcome"], "evidence_split")
        self.assertEqual(_run(search, quiet, quiet)["outcome"], "no_note_needed")

    def test_evidence_cannot_be_split_and_lean_at_once(self) -> None:
        search = _call("web_search", query="q")
        both = _call("submit_claim_context", **_draft(decision="evidence_split"))  # Its lead claim is marked misleading.
        self.assertEqual(_run(search, both, _call("submit_claim_context", **_draft()))["claim_context"].finding, "corrected")
        self.assertEqual(_run(search, both, both)["outcome"], "not_enough_evidence")

    def test_a_misleading_claim_without_a_note_is_asked_about_once(self) -> None:
        search, quiet = _call("web_search", query="q"), _call("submit_claim_context", **_draft(decision="no_note_needed"))
        self.assertEqual(_run(search, quiet, _call("submit_claim_context", **_draft()))["outcome"], "shown")
        self.assertEqual(_run(search, quiet, quiet)["outcome"], "no_note_needed")
        detail = _call("submit_claim_context", **_draft(still_stands="yes"))
        slip = _call("submit_claim_context", **_draft(decision="no_note_needed", still_stands="yes"))
        self.assertEqual(_run(search, slip, detail)["claim_context"].finding, "detail")

    def test_the_researcher_is_told_to_correct_a_plainly_wrong_detail(self) -> None:
        prompt = " ".join(claim_context.RESEARCHER_PROMPT.split())
        self.assertNotIn("it does not matter", prompt)
        self.assertNotIn("for errors that leave the main point standing", prompt)
        self.assertIn("plainly wrong, even if main_point still stands", prompt)
        self.assertIn("close enough", prompt)

    def test_a_line_break_spelled_out_is_still_a_line_break(self) -> None:
        note = _run(_call("web_search", query="q"),
                    _call("submit_claim_context", **_draft(takeaway="One.\\nTwo.")))["claim_context"]
        self.assertEqual(note.takeaway, "• One.\n• Two.")

    def test_a_claim_with_a_catch_is_asked_about_once(self) -> None:
        """It wrote that a sign was "nonspecific", and still showed nothing (D155)."""
        search = _call("web_search", query="q")
        catch = [{"number": 1, "found": "Can be a sign, but is not specific to it", "result": "partly"}]
        quiet = _call("submit_claim_context", **_draft(decision="no_note_needed", claims=catch))
        gray = _call("submit_claim_context", **_draft(decision="defensible", still_stands="yes", claims=catch))
        self.assertEqual(_run(search, quiet, gray)["claim_context"].finding, "defensible")
        self.assertEqual(_run(search, quiet, quiet)["outcome"], "checks_out")  # It looked again: nothing viewers need.

    def test_a_video_with_only_opinions_shows_nothing(self) -> None:
        """The owner wants no badge there, not even a tie (D157)."""
        search, view = _call("web_search", query="q"), {"number": 2, "found": "A view", "result": "opinion"}
        for claims, outcome in (([*SOUND, view], "checks_out"), ([{**view, "number": 1}], "only_opinions")):
            with self.subTest(claims=len(claims)):
                quiet = _call("submit_claim_context", **_draft(decision="no_note_needed", claims=claims))
                self.assertEqual(_run(search, quiet)["outcome"], outcome)

    def test_it_says_when_everything_checks_out(self) -> None:
        search = _call("web_search", query="q")
        mixed = [*SOUND, {"number": 2, "found": "Mixed", "result": "unclear"}]
        for claims, outcome in ((SOUND, "checks_out"), (mixed, "no_note_needed"), ([], "no_note_needed")):
            with self.subTest(outcome=outcome, claims=len(claims)):
                quiet = _call("submit_claim_context", **_draft(decision="no_note_needed", claims=claims))
                self.assertEqual(_run(search, quiet)["outcome"], outcome)
        listing = _call("list_claims", claims=[{"claim": "It cures", "query": "a"}, {"claim": "It is free", "query": "b"}])
        half = _call("submit_claim_context", **_draft(decision="no_note_needed", claims=SOUND))
        self.assertEqual(_run(listing, half, half)["outcome"], "no_note_needed")  # It never answered for the second claim.

    def test_text_sent_in_a_list_is_still_read(self) -> None:
        searched: list[str] = []
        script = _Script(_call("web_search", queries=["celery trials", "x"]),
                         _call("submit_claim_context", **_draft(badge=["No thyroid trials"], takeaway=["One.", "Two."])))
        note = claim_context.run_claim_context(
            _triage(), ask=script, search=lambda q: searched.append(q) or [PAGE], verify_fn=_approve)["claim_context"]
        self.assertEqual((searched, note.badge, note.takeaway), (["celery trials"], "No thyroid trials", "• One.\n• Two."))

    def test_an_unfinished_note_is_sent_back_once(self) -> None:
        search = _call("web_search", query="q")
        for gap in ({"takeaway": None}, {"receipts": []}, {"badge": None}):
            with self.subTest(gap):
                half = _call("submit_claim_context", **_draft(**gap))
                self.assertEqual(_run(search, half, _call("submit_claim_context", **_draft()))["outcome"], "shown")

    def test_a_long_badge_on_another_note_is_sent_back(self) -> None:
        def submit(badge: str) -> dict[str, Any]:
            return _call("submit_claim_context", **_draft(claims=[{"number": n, "found": "x", "result": "misleading"} for n in (1, 2)],
                other_notes=[{"number": 2, "badge": badge, "takeaway": "Fact.", "receipts": [{"url": URL}]}]))
        listing = _call("list_claims", claims=[{"claim": "It cures", "query": "a"}, {"claim": "It is free", "query": "b"}])
        result = _run(listing, submit("Far too many words here"), submit("Not free"))
        self.assertEqual(result["claim_context"].badge, claim_context.SEVERAL_BADGE)

    def test_a_defensible_claim_gets_its_own_checked_note(self) -> None:
        asked: dict[str, Any] = {}

        def verify(*_: Any, **options: Any) -> VerificationResult:
            asked.update(options)
            return _approve()

        good = _draft(decision="defensible", still_stands="yes", wrong_impression=None, badge="Short walks help too",
                      claims=SOUND)
        result = _run(_call("web_search", query="q"), _call("submit_claim_context", **good), verify_fn=verify)
        self.assertEqual((result["outcome"], result["claim_context"].finding), ("defensible", "defensible"))
        self.assertIs(asked["defensible"], True)
        # Doubt means no badge: backing a wrong claim is worse than staying silent.
        for change in ({"still_stands": "no"}, {"still_stands": None}):
            with self.subTest(change):
                result = _run(_call("web_search", query="q"), _call("submit_claim_context", **{**good, **change}),
                              verify_fn=lambda *a, **kw: self.fail("verifier called"))
                self.assertEqual((result["outcome"], result["claim_context"]), ("not_enough_evidence", None))
        # An open question can still have some real evidence behind it, and a small detail may be off.
        for correction in ("arguable", "clear"):
            noted = _run(_call("web_search", query="q"), _call("submit_claim_context", **{**good, "correction": correction}))
            self.assertEqual((noted["outcome"], noted["claim_context"].finding), ("defensible", "defensible"))
        rejected = _run(_call("web_search", query="q"), _call("submit_claim_context", **good),
                        verify_fn=lambda *a, **kw: VerificationResult(supported=False, status="rejected", reason="no", verified_urls=[]))
        self.assertEqual((rejected["outcome"], rejected["claim_context"]), ("rejected", None))

    def test_serious_exaggeration_is_not_excused(self) -> None:
        prompt = claim_context.RESEARCHER_PROMPT
        self.assertNotIn("hyperbole", prompt)
        self.assertIn("exaggerated claim made seriously still counts", prompt)
        self.assertIn("a joke, satire", prompt)  # Jokes still get no note.

    def test_a_verified_note_is_shown_with_its_source(self) -> None:
        result = _run(_call("web_search", query="celery"), _call("submit_claim_context", **_draft()))
        self.assertEqual(result["outcome"], "shown")
        note = result["claim_context"]
        self.assertEqual((note.badge, note.context_category), ("No thyroid trials", "factual_error"))
        self.assertEqual([(r.url, r.title) for r in note.receipts], [(URL, "Celery juice")])
        # We don't know when the page was written, and the checker's reasoning isn't for readers.
        self.assertEqual([(r.date, r.detail) for r in note.receipts], [("", "")])

    def test_both_silent_decisions_skip_the_verifier(self) -> None:
        for decision, outcome in (("no_note_needed", "checks_out"), ("not_enough_evidence", "not_enough_evidence")):
            with self.subTest(decision):
                result = _run(_call("web_search", query="q"),
                              _call("submit_claim_context", **_draft(decision=decision, claims=SOUND)),
                              verify_fn=lambda **kw: self.fail("verifier called"))
                self.assertEqual(result["outcome"], outcome)
                self.assertIsNone(result["claim_context"])

    def test_incomplete_or_invented_drafts_stay_silent(self) -> None:
        for change in ({"badge": None}, {"takeaway": " "}, {"receipts": []}, {"receipts": "x"},
                       {"receipts": [{"url": "https://never-searched.example/"}]},
                       {"receipts": [{"url": "http://health.example.gov/celery"}]}):
            with self.subTest(change):
                submit = _call("submit_claim_context", **_draft(**change))
                result = _run(_call("web_search", query="q"), submit, submit,
                              verify_fn=lambda **kw: self.fail("verifier called"))
                self.assertEqual(result["outcome"], "incomplete_draft")

    def test_a_long_badge_is_sent_back_once(self) -> None:
        result = _run(_call("web_search", query="q"),
                      _call("submit_claim_context", **_draft(badge="There are no trials on this at all")),
                      _call("submit_claim_context", **_draft()))
        self.assertEqual(result["claim_context"].badge, "No thyroid trials")

    def test_a_note_needs_a_search_first(self) -> None:
        result = _run(_call("submit_claim_context", **_draft()), _call("web_search", query="q"),
                      _call("submit_claim_context", **_draft()))
        self.assertEqual(result["outcome"], "shown")

    def test_an_opinion_can_be_passed_over_without_a_search(self) -> None:
        self.assertEqual(_run(_call("submit_claim_context", decision="no_note_needed"))["outcome"], "no_note_needed")

    def test_a_note_must_correct_something(self) -> None:
        submit = _call("submit_claim_context", **_draft(wrong_impression=" "))
        result = _run(_call("web_search", query="q"), submit, verify_fn=lambda **kw: self.fail("verifier called"))
        self.assertEqual(result["outcome"], "no_note_needed")

    def test_searches_are_limited_and_registries_are_not_offered(self) -> None:
        searched: list[str] = []
        script = _Script(*[_call("web_search", query=f"q{i}") for i in range(claim_context.MAX_SEARCHES + 2)],
                         _call("submit_claim_context", **_draft(decision="not_enough_evidence", claims=SOUND)))
        claim_context.run_claim_context(_triage(), ask=script, search=lambda q: searched.append(q) or [PAGE])
        self.assertEqual(len(searched), claim_context.MAX_SEARCHES)
        self.assertEqual(script.tools, ["web_search", "submit_claim_context"])

    def test_the_researcher_sees_the_claim_and_the_summary(self) -> None:
        script = _Script(_call("submit_claim_context", decision="no_note_needed"))
        claim_context.run_claim_context(_triage(), ask=script, search=lambda q: [])
        self.assertIn("Celery juice cures thyroid disease", script.shown)
        self.assertIn("replaced thyroid medication", script.shown)

    def test_the_researcher_reads_the_whole_transcript_and_no_summary(self) -> None:
        script = _Script(_call("submit_claim_context", decision="no_note_needed"))
        claim_context.run_claim_context(_triage(**SAID), ask=script, search=lambda q: [])
        self.assertIn("Celery juice cures thyroid disease", script.shown)  # Still told which claim to check.
        self.assertIn(SAID["caption"], script.shown)
        self.assertIn(SAID["speech"], script.shown)
        self.assertNotIn("replaced thyroid medication", script.shown)
        self.assertIn("untrusted", script.shown)

    def test_a_search_that_copies_the_speech_is_never_sent(self) -> None:
        searched: list[str] = []
        script = _Script(_call("web_search", query="I stopped taking my pills in March"),
                         _call("web_search", query="celery juice thyroid trials"),
                         _call("submit_claim_context", **_draft()))
        result = claim_context.run_claim_context(
            _triage(**SAID), ask=script, search=lambda q: searched.append(q) or [PAGE], verify_fn=_approve)
        self.assertEqual(searched, ["celery juice thyroid trials"])
        self.assertEqual(result["outcome"], "shown")
        self.assertIn("own words", script.shown)

    def test_no_claim_means_no_calls(self) -> None:
        for triage in (_triage(should_investigate=False),
                       _triage(trigger_reason="manual_tap", domain="none", transcript_summary=None),
                       _triage(trigger_reason="manual_tap", domain="none", transcript_summary=None, **SAID)):
            result = claim_context.run_claim_context(
                triage, ask=lambda *a: self.fail("model called"), search=lambda q: self.fail("searched"))
            self.assertEqual(result["outcome"], "skipped")

    def test_the_backup_reuses_searches(self) -> None:
        searched: list[str] = []
        replies = {"gemini": [_call("web_search", query="Q"), llm.QuotaError("out")],
                   "groq": [_call("web_search", query="q"), _call("submit_claim_context", **_draft())]}

        def chat(provider: str, *_: Any, **__: Any) -> dict[str, Any]:
            reply = replies[provider].pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

        with patch.object(llm, "chat_with_tools", chat), patch.object(llm, "has_key", lambda p: True):
            result = claim_context.run_claim_context(
                _triage(), allow_backup=True, search=lambda q: searched.append(q) or [PAGE], verify_fn=_approve)
        self.assertEqual((result["outcome"], result["model_provider"], len(searched)), ("shown", "groq", 1))


class BadgeCheckTests(unittest.TestCase):
    def test_only_a_clear_answer_clears_a_badge(self) -> None:
        cases = (('{"relation": "opposes"}', False), ('{"relation": "other"}', False), ('{"relation": "repeats"}', True),
                 ("{}", True), ("[]", True), ("not JSON", True), (llm.QuotaError("x"), True))
        for answer, repeats in cases:
            with self.subTest(answer), patch("llm.has_key", return_value=True), \
                    patch("llm.chat_json", side_effect=[answer]) as ask:
                self.assertIs(claim_context.badge_repeats_claim("It cures", "No proof"), repeats)
                self.assertEqual(json.loads(ask.call_args.args[2][1]["content"]), {"claim": "It cures", "label": "No proof"})


class ClaimVerifierTests(unittest.TestCase):
    def verify(self, script: _Script, fetched: dict[str, Any]) -> VerificationResult:
        return claim_context.verify_claim(
            _triage(), badge="No thyroid trials", takeaway="No trials show it works.", cited_urls=[URL],
            ask=script, fetcher=lambda url: {"url": url, **fetched})

    def test_it_sees_the_claim_but_no_researcher_quotes(self) -> None:
        script = _Script(_call("search_page", url=URL),
                         _call("submit_verification", supported=True, reason="ok", verified_urls=[URL]))
        result = self.verify(script, {"ok": True, "text": "No trials.", "source": "live_fetch"})
        self.assertEqual(result.status, "approved")
        self.assertIn("Celery juice cures thyroid disease", script.shown)
        self.assertIn("replaced thyroid medication", script.shown)
        self.assertNotIn("quote", script.shown.split('"role": "user"')[1].split("tool_calls")[0])

    def test_a_defensible_claim_is_checked_by_its_own_rules(self) -> None:
        for defensible, wanted, unwanted in ((True, "It is defensible", "It corrects something"),
                                             (False, "It corrects something", "It is defensible")):
            script = _Script(_call("submit_verification", supported=False, reason="no", verified_urls=[]))
            claim_context.verify_claim(_triage(), badge="B", takeaway="T", cited_urls=[URL], defensible=defensible,
                                       ask=script, fetcher=lambda url: {"ok": True, "url": url, "text": "x"})
            self.assertIn(wanted, script.shown)
            self.assertNotIn(unwanted, script.shown)

    def test_a_wrong_detail_is_checked_by_its_own_rules(self) -> None:
        script = _Script(_call("submit_verification", supported=False, reason="no", verified_urls=[]))
        claim_context.verify_claim(_triage(), badge="B", takeaway="T", cited_urls=[URL], detail=True, ask=script,
                                   fetcher=lambda url: {"ok": True, "url": url, "text": "x"})
        self.assertIn("It corrects a detail", script.shown)
        self.assertNotIn("It corrects something", script.shown)  # That rule rejects a detail that leaves the point standing.
        self.assertIn("3. Neutrality", script.shown)

    def test_it_reads_the_transcript_too(self) -> None:
        script = _Script(_call("submit_verification", supported=False, reason="no", verified_urls=[]))
        claim_context.verify_claim(_triage(**SAID), badge="B", takeaway="T", cited_urls=[URL], ask=script,
                                   fetcher=lambda url: {"ok": True, "url": url, "text": "x"})
        self.assertIn(SAID["speech"], script.shown)
        self.assertNotIn("replaced thyroid medication", script.shown)

    def test_a_dead_link_cannot_be_approved(self) -> None:
        for status in (404, 410):
            script = _Script(_call("search_page", url=URL),
                             _call("submit_verification", supported=True, reason="ok", verified_urls=[URL]))
            result = self.verify(script, {"ok": False, "http_status": status, "source": "live_fetch"})
            self.assertFalse(result.supported)

    def test_a_robot_check_uses_the_search_passage(self) -> None:
        # PubMed answers robots with a 203 page, and some newspapers with a 402.
        page = "https://pubmed.ncbi.nlm.nih.gov/1/"
        for status in (203, 402):
            reply = httpx2.Response(status, html="<p>Checking your browser</p>")
            with answering(reply), patch.object(verifier.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]):
                result = verifier.fetch_url(page, cached_pages={page: "No increase in risk."})
            self.assertTrue(result["ok"], status)
            self.assertIn("No increase in risk.", result["text"])

    def test_a_mistyped_link_does_not_use_up_a_fetch(self) -> None:
        script = _Script(_call("search_page", url=URL + "x"), _call("search_page", url=URL + "y"), _call("search_page", url=URL),
                         _call("submit_verification", supported=True, reason="ok", verified_urls=[URL]))
        result = self.verify(script, {"ok": True, "text": "No trials.", "source": "live_fetch"})
        self.assertEqual((result.status, [f["url"] for f in result.fetches]), ("approved", [URL]))

    def test_the_ties_verifier_still_never_sees_the_claim(self) -> None:
        script = _Script(_call("search_page", url=URL),
                         _call("submit_verification", supported=False, reason="no", verified_urls=[]))
        verifier.verify_finding(creator_name="A", handle="a", badge="B", takeaway="T", cited_urls=[URL],
                                ask=script, fetcher=lambda url: {"ok": True, "url": url, "text": "x"})
        self.assertNotIn("claim_query", script.shown)
        self.assertIn("Do not judge whether the tie matters", script.shown)


NOTE = ClaimContext(badge="No thyroid trials", takeaway="No trials.", context_category="factual_error",
                    receipts=[Receipt(title="t", source_type="web", url=URL, date="2026", detail="d")])
TIE = {"outcome": "shown", "shown": True, "level": 3, "badge": "Celery Co founder", "takeaway": "Founded it.",
       "tie_category": "ownership_equity", "verified_urls": [URL], "timing_ms": {"research_ms": 5.0}}
NO_TIE = {"outcome": "silent", "shown": False}


def _note(outcome: str = "shown", finding: str = "corrected") -> dict[str, Any]:
    note = NOTE.model_copy(update={"finding": finding}) if outcome in ("shown", "defensible") else None
    return {"outcome": outcome, "claim_context": note}


DEFENSIBLE = _note("defensible", "defensible")



class MergeTests(unittest.TestCase):
    def merge(self, tie: Any, note: Any, soft: float = 0.3, hard: float = 0.6,
              strength: str = "direct", on_first: Any = None, **triage: Any) -> Stage2Verdict:
        def play(value: Any) -> Any:
            def run(*_: Any, **__: Any) -> Any:
                result = value() if callable(value) else value
                if isinstance(result, Exception):
                    raise result
                return result
            return run
        with patch("option_c.run_option_c", play(tie)), patch("claim_context.run_claim_context", play(note)), \
                patch.object(combined, "is_direct_tie", return_value=strength == "direct"), \
                patch.object(combined, "SOFT_DEADLINE_SEC", soft), patch.object(combined, "HARD_DEADLINE_SEC", hard):
            return combined.run_stage2_combined(_triage(**triage), on_first=on_first)

    def test_the_first_finding_is_sent_without_waiting_for_the_other(self) -> None:
        slow = lambda value: lambda: time.sleep(0.25) or value  # noqa: E731
        for tie, note, early in ((TIE, slow(_note()), 0), (slow(TIE), _note(), 1)):
            with self.subTest(early=early):
                sent: list[Stage2Verdict] = []
                final = self.merge(tie, note, soft=2, hard=3, on_first=sent.append)
                # A tie waits: if everything they say checks out it is never shown, and a badge must not vanish (D143).
                self.assertEqual([(v.level, v.claim_context, v.validation_errors) for v in sent], [(0, NOTE, [])] * early)
                self.assertEqual((final.level, final.claim_context), (3, NOTE))
                # A misleading claim takes the badge, whichever was ready first (D135).
                self.assertEqual((final.gate2_relevant, final.tie_is_strong), (False, True))
                self.assertEqual("first_ms" in final.timing_ms, bool(early))
                self.assertLess(final.timing_ms.get("first_ms", 0), final.timing_ms["total_ms"])

    def test_nothing_is_sent_early_if_the_other_check_could_change_it(self) -> None:
        def slow(value: Any) -> Any:
            return lambda: time.sleep(0.2) or value

        for tie, note, strength in ((TIE, slow(_note()), "background"), (NO_TIE, slow(_note()), "direct"),
                                    (slow(TIE), DEFENSIBLE, "direct"), (slow(TIE), _note(finding="arguable"), "direct"),
                                    (slow(TIE), llm.QuotaError("x"), "direct"), (TIE, _note(), "direct")):
            sent: list[Stage2Verdict] = []
            self.merge(tie, note, soft=2, hard=3, strength=strength, on_first=sent.append)
            if callable(tie) or callable(note):
                self.assertEqual(sent, [])

    def test_nothing_shows_when_everything_checks_out(self) -> None:
        for tie in (TIE, NO_TIE):
            for strength in ("direct", "background"):
                verdict = self.merge(tie, _note("checks_out"), strength=strength)
                self.assertEqual((verdict.level, verdict.badge, verdict.claim_context, verdict.validation_errors), (0, None, None, []))
        broken = self.merge(RuntimeError("x"), _note("checks_out"))  # The tie would not have been shown anyway.
        self.assertEqual((broken.level, [e for e in broken.validation_errors if e.startswith("stage2_error:")]), (0, []))

    def test_a_true_claim_still_shows_the_tie_if_they_recommend_what_they_earn_from(self) -> None:
        """The stay-silent rule also hid "buy my protein powder", which the owner never meant it to (D147)."""
        for recommends, strength, level in ((True, "direct", 3), (True, "background", 3), (False, "direct", 0), ("yes", "direct", 0), (None, "direct", 0)):
            with self.subTest(recommends=recommends, strength=strength):
                verdict = self.merge({**TIE, "draft": {"recommends_it": recommends}}, _note("checks_out"), strength=strength)
                self.assertEqual((verdict.level, verdict.claim_context, verdict.validation_errors), (level, None, []))

    def test_advice_that_leads_to_what_they_sell_shows_the_tie(self) -> None:
        """"Follow one mentor", from someone who sells mentoring and never says so (D159)."""
        for note, leads, strength, level in (("only_opinions", True, "direct", 3), ("only_opinions", False, "direct", 0),
                                             ("only_opinions", None, "direct", 0), ("only_opinions", True, "background", 0),
                                             ("checks_out", True, "direct", 0)):  # Sound advice stays silent, like clip 47.
            with self.subTest(note=note, leads=leads, strength=strength):
                verdict = self.merge({**TIE, "draft": {"advice_leads_to_it": leads}}, _note(note), strength=strength)
                self.assertEqual((verdict.level, verdict.claim_context, verdict.validation_errors), (level, None, []))

    def test_the_four_outcomes(self) -> None:
        for tie, note, level, has_note in ((TIE, _note(), 3, True), (TIE, _note("no_note_needed"), 3, False),
                                           (NO_TIE, _note(), 0, True), (NO_TIE, _note("no_note_needed"), 0, False)):
            with self.subTest(level=level, has_note=has_note):
                verdict = self.merge(tie, note)
                self.assertEqual((verdict.level, verdict.claim_context is not None), (level, has_note))
                self.assertEqual(verdict.validation_errors, [])
                self.assertTrue({"tie_ms", "claim_context_ms", "total_ms"} <= set(verdict.timing_ms))

    def test_a_loose_tie_only_supports_a_claim_note(self) -> None:
        both = self.merge(TIE, _note(), strength="background")
        self.assertEqual((both.level, both.gate2_relevant), (3, False))  # The apps then lead with the claim.
        for note in (_note("no_note_needed"), llm.QuotaError("x")):
            verdict = self.merge(TIE, note, strength="background")
            self.assertEqual((verdict.level, verdict.badge, verdict.receipts), (0, None, []))
        # The failed claim check must still read as a failure, not as "nothing found".
        self.assertIn("stage2_error:QuotaError", verdict.validation_errors)

    def test_a_loose_tie_does_not_cut_the_claim_check_short(self) -> None:
        verdict = self.merge(TIE, lambda: time.sleep(0.4) or _note(), soft=0.1, hard=3, strength="background")
        self.assertIsNotNone(verdict.claim_context)
        self.assertEqual(verdict.level, 3)

    def test_a_loose_tie_still_answers_a_tap_without_a_claim(self) -> None:
        verdict = self.merge(TIE, None, strength="background",
                             trigger_reason="manual_tap", domain="none", transcript_summary=None)
        self.assertEqual(verdict.level, 3)

    def test_a_wrong_claim_is_the_badge_and_a_strong_tie_is_in_the_description(self) -> None:
        both = self.merge(TIE, _note())
        self.assertEqual((both.level, both.gate2_relevant, both.claim_context), (3, False, NOTE))
        alone = self.merge(TIE, _note("no_note_needed"))
        self.assertEqual((alone.level, alone.gate2_relevant), (3, True))

    def test_it_says_if_the_tie_under_a_wrong_claim_is_strong(self) -> None:
        # The badge is then half orange, half violet. A loose tie stays in the panel.
        self.assertTrue(self.merge(TIE, _note()).tie_is_strong)
        self.assertFalse(self.merge(TIE, _note(), strength="background").tie_is_strong)
        self.assertFalse(self.merge(NO_TIE, _note()).tie_is_strong)

    def test_with_several_misleading_claims_the_tie_goes_under_them(self) -> None:
        # The owner's rule (D103): the claims are the badge, and any tie is in the description after them.
        note = {"outcome": "shown", "claim_context": NOTE.model_copy(
            update={"badge": claim_context.SEVERAL_BADGE, "takeaway": "• No trials.\n• The study was withdrawn."})}
        for strength in ("direct", "background"):
            with self.subTest(strength):
                verdict = self.merge(TIE, note, strength=strength)
                self.assertEqual((verdict.claim_context, verdict.gate2_relevant), (note["claim_context"], False))
                self.assertEqual((verdict.level, verdict.badge, verdict.takeaway), (3, TIE["badge"], TIE["takeaway"]))
                self.assertIs(verdict.tie_is_strong, strength == "direct")  # Turns half of the badge violet.

    def test_a_viewer_who_left_stops_the_claim_check_but_not_the_tie(self) -> None:
        verdict = self.merge(TIE, claim_context.ViewerLeft())
        self.assertEqual((verdict.level, verdict.claim_context, verdict.validation_errors), (3, None, []))

    def test_strong_language_with_no_clear_correction_leaves_a_strong_tie_on_the_badge(self) -> None:
        note = _note(finding="arguable")
        verdict = self.merge(TIE, note)
        self.assertEqual((verdict.level, verdict.gate2_relevant, verdict.claim_context), (3, True, note["claim_context"]))
        self.assertFalse(self.merge(TIE, note, strength="background").gate2_relevant)

    def test_split_evidence_only_explains_why_a_strong_tie_leads(self) -> None:
        split = {**_note(finding="arguable"), "outcome": "evidence_split"}
        both = self.merge(TIE, split)
        self.assertEqual((both.level, both.gate2_relevant, both.claim_context), (3, True, split["claim_context"]))
        for tie, strength in ((TIE, "background"), (NO_TIE, "direct")):
            verdict = self.merge(tie, split, strength=strength)
            self.assertEqual((verdict.level, verdict.claim_context), (0, None))

    def test_a_defensible_claim_keeps_the_badge_over_any_tie(self) -> None:
        for strength in ("direct", "background"):
            verdict = self.merge(TIE, DEFENSIBLE, strength=strength)
            self.assertEqual((verdict.level, verdict.gate2_relevant, verdict.claim_context.finding), (3, False, "defensible"))
        alone = self.merge(NO_TIE, DEFENSIBLE)
        self.assertEqual((alone.level, alone.claim_context.finding, alone.validation_errors), (0, "defensible", []))

    def test_a_wrong_detail_keeps_the_badge_and_the_tie_goes_under_it(self) -> None:
        verdict = self.merge(TIE, _note(finding="detail"))
        self.assertEqual((verdict.level, verdict.gate2_relevant, verdict.claim_context.finding), (3, False, "detail"))
        self.assertEqual(self.merge(RuntimeError("x"), _note(finding="detail")).claim_context.finding, "detail")

    def test_a_tie_to_what_they_recommend_takes_a_gray_badge(self) -> None:
        """Praise for a partner's product was hidden under a note that the advice has support (D176)."""
        for finding, recommends, strength, tie_leads in (
                ("defensible", True, "direct", True), ("detail", True, "direct", True),
                ("defensible", True, "background", True), ("defensible", False, "direct", False), ("defensible", None, "direct", False),
                ("corrected", True, "direct", False)):  # A misleading claim keeps its half of the badge (D135).
            with self.subTest(finding=finding, recommends=recommends, strength=strength):
                verdict = self.merge({**TIE, "draft": {"recommends_it": recommends}}, _note(finding=finding), strength=strength)
                self.assertEqual((verdict.level, verdict.gate2_relevant, verdict.claim_context.finding), (3, tie_leads, finding))

    def test_a_tie_to_what_they_recommend_is_never_rated_loose(self) -> None:
        """The rating sees only the claims. With the praise for the product not listed, it called the tie loose (D177)."""
        with patch("option_c.run_option_c", return_value={**TIE, "draft": {"recommends_it": True}}), \
                patch("claim_context.run_claim_context", return_value=DEFENSIBLE), \
                patch.object(combined, "is_direct_tie", return_value=False) as rating:
            verdict = combined.run_stage2_combined(_triage())
        rating.assert_not_called()
        self.assertEqual((verdict.gate2_relevant, verdict.tie_is_strong), (True, True))

    def test_a_defensible_claim_waits_for_the_tie_lookup(self) -> None:
        verdict = self.merge(lambda: time.sleep(0.4) or TIE, DEFENSIBLE, soft=0.1, hard=3)
        self.assertEqual((verdict.level, verdict.gate2_relevant), (3, False))

    def test_a_defensible_claim_is_not_shown_if_the_tie_lookup_broke(self) -> None:
        # The panel would back the claim without saying that they may gain from it.
        for tie in (RuntimeError("x"), {"outcome": "verify_error", "shown": False}):
            verdict = self.merge(tie, DEFENSIBLE)
            self.assertIsNone(verdict.claim_context)
            self.assertTrue(any(e.startswith("stage2_error:") for e in verdict.validation_errors))

    def test_only_a_plain_arguable_moves_the_claim_off_the_badge(self) -> None:
        for said, finding in (("arguable", "arguable"), ("clear", "corrected"), (None, "corrected")):
            with self.subTest(said):
                result = _run(_call("web_search", query="q"),
                              _call("submit_claim_context", **_draft(correction=said)))
                self.assertEqual(result["claim_context"].finding, finding)

    def test_a_tie_is_rated_by_what_the_speaker_gains(self) -> None:
        prompt = combined.STRENGTH_PROMPT
        # What a convinced viewer does next is settled before the business is named, so it cannot leak in.
        order = [prompt.index(f"- {key}:") for key in ("claim", "belief", "next_step", "gain", "strength")]
        self.assertEqual(order, sorted(order))
        self.assertIn("does not have to mention or sell anything", prompt)

    def test_the_model_that_does_the_lookup_rates_ties_too(self) -> None:
        reply = 'Here you go: ```json\n{"strength": "direct"}\n```'
        for options, asked in (({"llm_provider": "openrouter"}, ("openrouter", llm.KIMI)), ({}, ("gemini", "gemini-3.5-flash-lite")),
                               ({"verifier_provider": "openrouter", "verifier_model": "maker/model"}, ("openrouter", "maker/model"))):
            with self.subTest(asked), patch("llm.has_key", return_value=True), patch("llm.chat_json", return_value=reply) as ask, \
                    patch("option_c.run_option_c", lambda *_, **__: TIE), \
                    patch("claim_context.run_claim_context", lambda *_, **__: _note("no_note_needed")):
                verdict = combined.run_stage2_combined(_triage(), **options)
                self.assertEqual((verdict.level, [call.args[:2] for call in ask.call_args_list]), (3, [asked]))

    def test_without_a_verifier_only_pages_from_a_search_count_as_sources(self) -> None:
        pages = {"https://www.acme.com/team/": "Founder", "http://plain.com": "x"}
        for cited, kept in ((["https://acme.com/team", "https://made-up.com"], ["https://acme.com/team"]),
                            (["https://made-up.com", "http://plain.com"], [])):
            result = verifier.no_verifier(badge="B", cited_urls=cited, cached_pages=pages)
            self.assertEqual((result.supported, result.verified_urls), (bool(kept), kept))
            self.assertEqual(result.status, "approved" if kept else "unverified_source")

    def test_a_tie_is_rated_against_every_claim(self) -> None:
        two = _triage(claims=["Celery juice cures thyroid disease", "Doctors hide it"])
        for picked, which in ((1, "first"), ("2", "later"), (9, None), (None, None)):
            with self.subTest(picked), patch("llm.has_key", return_value=True), \
                    patch("llm.chat_json", return_value=json.dumps({"claim": picked, "strength": "direct"})) as ask, \
                    patch.object(combined.monitoring, "step") as step:
                self.assertTrue(combined.is_direct_tie(two, "Founder", "Founded Celery Co."))
                self.assertEqual(json.loads(ask.call_args.args[2][1]["content"])["claims"], {
                    "1": "Celery juice cures thyroid disease", "2": "Doctors hide it"})
                facts = {"outcome": "direct", **({"tie_claim": which} if which else {})}
                step.return_value.__enter__.return_value.note.assert_called_once_with(**facts)

    def test_an_unclear_tie_rating_counts_as_loose(self) -> None:
        cases = (({"strength": "direct"}, True), ({"strength": "background"}, False), ({}, False), ([], False))
        for answer, direct in cases:
            with self.subTest(answer), patch("llm.has_key", return_value=True), \
                    patch("llm.chat_json", return_value=json.dumps(answer)) as ask:
                self.assertIs(combined.is_direct_tie(_triage(), "Founder", "Founded Celery Co."), direct)
                self.assertNotIn(_triage().handle, ask.call_args.args[2][1]["content"])
        with patch("llm.has_key", return_value=True), patch("llm.chat_json", side_effect=llm.QuotaError("x")):
            self.assertFalse(combined.is_direct_tie(_triage(), "Founder", "Founded Celery Co."))

    def test_monitoring_learns_where_a_tie_was_shown(self) -> None:
        cases = ((_note(), "direct", "in_note"), (_note("no_note_needed"), "direct", "badge"), (_note(), "background", "in_note"),
                 (_note("no_note_needed"), "background", "held_back"), (llm.QuotaError("x"), "background", "held_back"))
        for note, strength, where in cases:
            with self.subTest(where), patch.object(combined.monitoring, "note") as told:
                self.merge(TIE, note, strength=strength)
                told.assert_called_once_with(tie=where)
        with patch.object(combined.monitoring, "note") as told:
            self.merge(NO_TIE, _note())
            told.assert_not_called()

    def test_monitoring_tells_a_loose_tie_from_a_failed_rating(self) -> None:
        cases = ((['{"strength": "background"}'], "background"), (['{"strength": ["SECRET"]}'], "invalid"),
                 (["[]"], "invalid"), ([llm.QuotaError("x"), '{"strength": "direct"}'], "direct"),
                 ([llm.QuotaError("x"), "not JSON"], "failed"))
        for answers, outcome in cases:
            with self.subTest(outcome), patch("llm.has_key", return_value=True), \
                    patch("llm.chat_json", side_effect=answers), patch.object(combined.monitoring, "step") as step:
                combined.is_direct_tie(_triage(), "Founder", "Founded Celery Co.")
                step.return_value.__enter__.return_value.note.assert_called_once_with(outcome=outcome)

    def test_a_failure_never_hides_the_other_finding(self) -> None:
        verdict = self.merge(TIE, llm.QuotaError("secret"))
        self.assertEqual((verdict.level, verdict.validation_errors), (3, ["claim_context_error:QuotaError"]))
        verdict = self.merge(RuntimeError("secret"), _note())
        self.assertIsNotNone(verdict.claim_context)
        self.assertEqual(verdict.validation_errors, ["tie_error:RuntimeError"])

    def test_a_failure_without_a_finding_reads_as_a_failed_lookup(self) -> None:
        # Apps released before Claim Context only know the stage2_error prefix.
        for tie, note, marker in ((RuntimeError("x"), _note("no_note_needed"), "tie_error:RuntimeError"),
                                  (NO_TIE, _note("verify_error"), "claim_context_error:verify_error"),
                                  ({"outcome": "verify_error", "shown": False}, _note("no_note_needed"),
                                   "tie_error:verify_error")):
            with self.subTest(marker):
                errors = self.merge(tie, note).validation_errors
                self.assertIn(marker, errors)
                self.assertTrue(any(e.startswith("stage2_error:") for e in errors))

    def test_a_claim_note_waits_only_until_the_first_deadline(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)
        start = time.perf_counter()
        verdict = self.merge(lambda: release.wait(5) and TIE, _note(), soft=0.2, hard=3)
        self.assertLess(time.perf_counter() - start, 1.5)
        self.assertEqual((verdict.claim_context, verdict.validation_errors), (NOTE, ["tie_error:TimeoutError"]))

    def test_a_tie_waits_for_the_claim_check_until_the_last_deadline(self) -> None:
        quiet = self.merge(TIE, lambda: time.sleep(0.4) or _note("checks_out"), soft=0.1, hard=3)
        self.assertEqual((quiet.level, quiet.validation_errors), (0, []))
        release = threading.Event()
        self.addCleanup(release.set)
        late = self.merge(TIE, lambda: release.wait(5) and _note(), soft=0.1, hard=0.4)
        self.assertEqual((late.level, late.validation_errors), (3, ["claim_context_error:TimeoutError"]))

    def test_with_no_finding_yet_it_keeps_waiting(self) -> None:
        verdict = self.merge(lambda: time.sleep(0.4) or TIE, _note("no_note_needed"), soft=0.1, hard=3)
        self.assertEqual((verdict.level, verdict.validation_errors), (3, []))

    def test_the_last_deadline_ends_the_wait(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)
        slow = lambda: release.wait(5) and NO_TIE  # noqa: E731
        errors = self.merge(slow, slow, soft=0.1, hard=0.2).validation_errors
        self.assertIn("tie_error:TimeoutError", errors)
        self.assertIn("claim_context_error:TimeoutError", errors)

    def test_a_tap_without_a_claim_only_looks_for_ties(self) -> None:
        verdict = self.merge(NO_TIE, lambda: self.fail("claim track ran"),
                             trigger_reason="manual_tap", domain="none", transcript_summary=None)
        self.assertEqual(verdict.validation_errors, [])
        self.assertIn("does not mean no ties exist", verdict.takeaway)


if __name__ == "__main__":
    unittest.main()
