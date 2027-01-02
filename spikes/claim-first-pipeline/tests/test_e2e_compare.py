import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import combined  # noqa: E402
import e2e_compare as e2e  # noqa: E402
import llm  # noqa: E402
import stage1_compare  # noqa: E402
from recorded_benchmark import is_graded_on_its_task, recorded  # noqa: E402
from schemas import Stage2Verdict  # noqa: E402

CLIP = {"id": "a", "n": 7, "handle": "someone", "caption": "private caption", "speech": "private speech"}
YES = {"said": True, "why": "makes a claim", "claim": "x cures y", "claims": ["x cures y"], "domain": "health_pharma",
       "names": ["Acme"], "cost": 0.01, "seconds": 1.0}


class EndToEndTests(unittest.TestCase):
    def _benchmark(self, **lookup):
        """Run one clip through Langfuse's real package, as (spans, grades, saved row)."""
        import tempfile
        item = mock.Mock(id="d-7", dataset_id="d", input={"clip": 7}, expected_output={"look_up": "yes", "badge": "yes"}, metadata=None)
        with recorded() as (client, spans, grades), tempfile.TemporaryDirectory() as folder, mock.patch("builtins.print"), \
                mock.patch.multiple(client, create_dataset=mock.DEFAULT, create_dataset_item=mock.DEFAULT,
                                    get_dataset=mock.Mock(return_value=mock.Mock(items=[item]))), \
                mock.patch.object(e2e.monitoring, "_langfuse", client), \
                mock.patch.object(stage1_compare, "ask", return_value=YES), \
                mock.patch.object(combined, "run_stage2_combined", **lookup):
            out = Path(folder) / "o.jsonl"
            e2e.run("m", [CLIP], {"a": {"look_up": "yes", "badge": "yes"}}, out, client=client, dataset="d", name="n", budget=1.0, max_searches=9)
            return spans(), grades, json.loads(out.read_text())

    def test_each_clip_has_only_the_records_that_say_something(self):
        spans, grades, row = self._benchmark(return_value=Stage2Verdict(level=2, badge="b", takeaway="t", gate2_relevant=True))
        self.assertEqual(set(spans), {"experiment-item-run", "experiment-item-task", "claim check"})
        task = spans["experiment-item-task"]
        self.assertEqual(spans["claim check"].parent.span_id, task.context.span_id)
        self.assertEqual(json.loads(task.attributes["langfuse.observation.output"])["lead"], "tie")
        self.assertEqual(json.loads(task.attributes["langfuse.observation.metadata.model"]), "m")  # Which setup was asked for.
        self.assertEqual(row["trace"], format(task.context.trace_id, "032x"))
        of_the_clip = [g for g in grades if "trace_id" in g.kwargs]
        is_graded_on_its_task(self, spans, of_the_clip, {"stage 1": "right", "badge or silence": "right"})
        of_the_run = {g.kwargs["name"]: g.kwargs["value"] for g in grades if "trace_id" not in g.kwargs}
        self.assertEqual(of_the_run, {"right answers": "1 of 1", "total cost ($)": 0.01, "cost per right answer ($)": 0.01})

    def test_a_crash_is_graded_as_a_failure_without_its_message(self):
        spans, grades, row = self._benchmark(side_effect=RuntimeError("private caption"))
        self.assertEqual(row["cost"], 0.01)  # Stage 1 was paid for before the crash.
        of_the_clip = [g for g in grades if "trace_id" in g.kwargs]
        is_graded_on_its_task(self, spans, of_the_clip, {"stage 1": "wrong", "badge or silence": "failed"})
        self.assertNotIn("private caption", str(spans["experiment-item-task"].attributes) + str(spans["experiment-item-run"].attributes))

    def test_uses_the_models_own_thinking_setting_and_host(self):
        asked = e2e.with_setup({"model": "x", "temperature": 0, "reasoning_effort": "low"}, "anthropic/claude-haiku-5.5:off@anthropic")
        self.assertEqual(asked, {"model": "anthropic/claude-haiku-5.5", "extra_body": {
            "reasoning": {"enabled": False}, "provider": {"only": ["anthropic"]}}})
        self.assertEqual(e2e.with_setup({"model": "x"}, "openai/gpt-oss-safeguard-20b")["extra_body"], {"reasoning": {"effort": "low"}})

    def test_a_clip_stage_1_skips_never_reaches_the_lookup(self):
        with mock.patch.object(stage1_compare, "ask", return_value={**YES, "said": False, "why": "no claim"}), \
                mock.patch.object(combined, "run_stage2_combined") as lookup:
            result = e2e.look_up("m", CLIP)
        lookup.assert_not_called()
        self.assertEqual((result["shown"], result["lead"], result["in_time"]), ("skipped", "none", None))

    def _stage_1_step(self, answer, **given):
        """What Langfuse gets for Stage 1, as (input, output, metadata)."""
        langfuse = mock.MagicMock()
        with mock.patch.object(e2e.monitoring, "_langfuse", langfuse), \
                mock.patch.object(stage1_compare, "ask", return_value=answer), \
                mock.patch.object(combined, "run_stage2_combined", return_value=Stage2Verdict(level=0)):
            e2e.look_up("m", CLIP, **given)
        started = langfuse.start_as_current_observation
        started.assert_called_once_with(as_type="chain", name="claim check")
        sent = {"metadata": {}}
        for call in started.return_value.__enter__.return_value.update.call_args_list:
            for key, value in call.kwargs.items():
                sent[key] = {**sent["metadata"], **value} if key == "metadata" else value
        return sent["input"], sent["output"], sent["metadata"]

    def test_stage_1_is_a_step_in_langfuse(self):
        read, answer, facts = self._stage_1_step(YES)
        self.assertEqual((read["caption"], read["speech"], read["handle"]), ("private caption", "private speech", "someone"))
        self.assertEqual(read["instructions"], e2e.stage1.PROMPT)
        self.assertEqual(answer, {"look_up": True, "why": "makes a claim", "claims": ["x cures y"], "domain": "health_pharma",
                                  "names": ["Acme"], "answer_from": "m"})
        self.assertEqual(facts, {"outcome": "yes", "reason": "makes a claim"})

    def test_a_saved_stage_1_answer_says_so(self):
        read, answer, _ = self._stage_1_step(None, first=YES)
        self.assertEqual(answer["answer_from"], "saved earlier")
        self.assertNotIn("instructions", read)  # It may have been asked with an older wording.

    def test_stage_1_says_no_or_fails_in_langfuse(self):
        self.assertEqual(self._stage_1_step({**YES, "said": False, "why": "no claim"})[2], {"outcome": "no", "reason": "no claim"})
        self.assertEqual(self._stage_1_step({"said": None, "why": "HTTP 429", "cost": 0.0, "seconds": 1.0})[2],
                         {"outcome": "failed", "reason": "other"})

    def test_a_broken_lookup_is_a_failure_not_silence(self):
        broken = Stage2Verdict(level=0, validation_errors=["claim_context_error:QuotaError"])
        with mock.patch.object(stage1_compare, "ask", return_value=YES), \
                mock.patch.object(combined, "run_stage2_combined", return_value=broken) as lookup:
            result = e2e.look_up("m", CLIP)
        self.assertEqual(result["shown"], "failed")
        triage = lookup.call_args.args[0]
        self.assertEqual((triage.speech, triage.claim_query, triage.mentioned_entities), ("private speech", "x cures y", ["Acme"]))
        self.assertFalse(lookup.call_args.kwargs["allow_backup"])

    def test_counts_cost_and_puts_the_app_back_afterwards(self):
        def lookup(*args, **kwargs):
            llm.chat_json("openrouter", "m@host", [])
            return Stage2Verdict(level=2, badge="Sells x", takeaway="t", gate2_relevant=True, timing_ms={"tie_ms": 19000.0})

        reply = {"choices": [{"message": {"content": "{}"}}], "usage": {"cost": 0.02, "prompt_tokens": 5}}
        with mock.patch.object(llm, "_complete", return_value=reply) as real, \
                mock.patch.object(stage1_compare, "ask", return_value=YES), \
                mock.patch.object(combined, "run_stage2_combined", side_effect=lookup):
            result = e2e.look_up("m@host", CLIP)
            self.assertIs(llm._complete, real)
        self.assertAlmostEqual(result["cost"], 0.03)
        self.assertEqual((result["shown"], result["lead"], result["in_time"], result["calls"]), ("tie", "tie", False, 2))
        self.assertEqual(real.call_args.args[1]["extra_body"]["provider"], {"only": ["host"]})

    def test_a_refused_search_is_tried_again(self):
        found = [{"title": "t", "url": "https://a.org", "text": "x"}]

        def lookup(*args, **kwargs):
            self.assertEqual(e2e.web_search.search("q"), found)
            return Stage2Verdict(level=0)

        with mock.patch.object(e2e.web_search, "search", side_effect=[e2e.web_search.SearchError("429"), found]), \
                mock.patch.object(stage1_compare, "ask", return_value=YES), mock.patch.object(e2e, "REAL_SLEEP"), \
                mock.patch.object(combined, "run_stage2_combined", side_effect=lookup):
            result = e2e.look_up("m", CLIP)
        self.assertEqual((result["shown"], result["searches"], result["search_retries"]), ("nothing", 1, 1))

    def _costs(self, lookup, **given):
        with mock.patch.object(stage1_compare, "ask", return_value=YES), mock.patch.object(e2e, "REAL_SLEEP"), \
                mock.patch.object(combined, "run_stage2_combined", side_effect=lookup):
            return e2e.look_up("m", CLIP, **given)

    def test_adds_up_what_exa_says_each_search_cost(self):
        def lookup(*args, **kwargs):
            for _ in range(2):
                e2e.web_search.search("q")
            return Stage2Verdict(level=0)

        def searched(price):
            reply = mock.Mock(results=[], cost_dollars=price)
            with mock.patch.dict("os.environ", {"EXA_API_KEY": "x"}), mock.patch.object(e2e.web_search.Exa, "search", return_value=reply):
                return self._costs(lookup)

        row = searched(mock.Mock(total=0.004))
        self.assertAlmostEqual(row["search_cost"], 0.008)
        self.assertAlmostEqual(row["cost"], 0.01)  # Models only, as before.
        self.assertIsNone(searched(None)["search_cost"])  # Unknown, which is not the same as free.

    def test_a_failed_call_that_was_charged_counts(self):
        def complete(provider, request, label, wait_for_quota=True, usage=None):
            usage += [{"cost": 0.02}, {}]
            raise RuntimeError("HTTP 502")

        def lookup(*args, **kwargs):
            with self.assertRaises(RuntimeError):
                llm.chat_json("openrouter", "m", [])
            return Stage2Verdict(level=0)

        with mock.patch.object(llm, "_complete", complete):
            self.assertAlmostEqual(self._costs(lookup)["cost"], 0.03)

    def test_research_cost_is_kept_for_each_half_and_counted_again_when_reused(self):
        url = "https://a.gov/x"

        def ties(*args, **kwargs):
            llm.chat_json("openrouter", "m", [])
            e2e.web_search.search("tie")
            return {"level": 0, "receipts": []}, {}, {}, "openrouter", []

        def claims(ask, search, *args):
            from concurrent.futures import ThreadPoolExecutor
            llm.chat_json("openrouter", "m", [])
            with ThreadPoolExecutor() as pool:  # As the app does.
                list(pool.map(search, ["a", "b", "c"]))
            return {"decision": "no_note_needed", "claims": []}, {url: "text"}

        reply = {"choices": [{"message": {"content": "{}"}}], "usage": {"cost": 0.02}}
        found = mock.Mock(results=[], cost_dollars=mock.Mock(total=0.004))
        with mock.patch.dict("os.environ", {"OPENROUTER_API_KEY": "x", "EXA_API_KEY": "x"}), \
                mock.patch.object(llm, "_complete", return_value=reply), \
                mock.patch.object(e2e.web_search.Exa, "search", return_value=found), \
                mock.patch.object(e2e.option_c, "_research_with_backup", side_effect=ties), \
                mock.patch.object(e2e.claim_context, "_research", side_effect=claims):
            first = e2e.look_up("A", CLIP, checker="none", first=YES)
            drafts = e2e.join_drafts({"a": first}, None, "A", "A")["a"]
            again = e2e.look_up("A", CLIP, checker="B", first=YES, research=drafts)
        self.assertAlmostEqual(first["research_cost"]["tie"], 0.024)
        self.assertAlmostEqual(first["research_cost"]["claim"], 0.032)
        self.assertAlmostEqual(first["reused_cost"], 0.01)  # The saved Stage 1 answer.
        self.assertEqual((again["cost"], again["search_cost"]), (0.0, 0.0))
        self.assertAlmostEqual(again["reused_cost"], 0.01 + 0.024 + 0.032)

    def test_research_saved_before_costs_were_kept_has_no_known_cost(self):
        drafts = self._pair("none")[0]["research"]
        self.assertIsNone(self._pair("B", drafts)[0]["reused_cost"])

    def test_right_means_the_right_kind_of_badge(self):
        def right(lead, errors=(), **label):
            return e2e.is_right({"lead": lead, "errors": list(errors)}, label)
        self.assertTrue(right("none", badge="no"))
        self.assertFalse(right("claim", badge="no"))
        self.assertTrue(right("tie", badge="yes"))  # The label does not say which kind.
        self.assertFalse(right("none", badge="yes"))
        self.assertTrue(right("tie", badge="yes", tie="yes", claim="no"))
        self.assertFalse(right("claim", badge="yes", tie="yes", claim="no"))
        self.assertFalse(right("tie", badge="yes", tie="yes", claim="yes"))  # The claim should lead.
        self.assertFalse(right("none", ["claim_context_error:QuotaError"], badge="no"))  # Broken, not silent.

    def test_cost_per_right_answer(self):
        def row(clip, lead, cost, search_cost, reused=0.01, errors=()):
            return {"clip": clip, "lead": lead, "cost": cost, "search_cost": search_cost, "reused_cost": reused, "searches": 1,
                    "errors": list(errors)}
        labels = {"a": {"badge": "yes"}, "b": {"badge": "no"}, "c": {"badge": "yes"}, "d": {"badge": "unknown"}}
        rows = [row("a", "none", 0.10, 0.02, errors=["tie_error:QuotaError"]), row("a", "tie", 0.20, 0.03), row("b", "none", 0.05, 0.0),
                row("c", "none", 0.06, 0.02), row("d", "tie", 9.0, 9.0)]  # Nobody said what d should show.
        found = e2e.summary(rows, labels)
        self.assertEqual((found["right"], found["of"]), (2, 3))
        # The failed try of a counts, but what it reused is counted once for each clip.
        self.assertAlmostEqual(found["total"], 0.41 + 0.07 + 0.03)
        self.assertAlmostEqual(found["per_right"], 0.51 / 2)
        self.assertEqual(e2e.in_words(found), "2 of 3 right. $0.51 in total ($0.41 models, $0.07 searches, $0.03 reused from earlier "
                                              "runs), 25.5 cents per right answer.")

        none_right = e2e.summary(rows[3:4], labels)
        self.assertIsNone(none_right["per_right"])
        self.assertIn("0 of 1 right", e2e.in_words(none_right))

        old = {k: v for k, v in rows[1].items() if k not in ("search_cost", "reused_cost")}  # Saved before this was recorded.
        unknown = e2e.summary([old, rows[2]], labels)
        self.assertEqual((unknown["right"], unknown["total"], unknown["per_right"]), (2, None, None))
        self.assertIn("unknown", e2e.in_words(unknown))
        self.assertEqual([s.name for s in e2e.run_scores(unknown)], ["right answers"])
        self.assertEqual(e2e.run_scores(e2e.summary([], labels)), [])

    def test_paces_calls_and_records_the_wait(self):
        pace = e2e.Pace(60)
        with mock.patch.object(e2e, "REAL_SLEEP") as sleep:
            waits = [pace.wait() for _ in range(3)]
        self.assertEqual(waits[0], 0.0)
        self.assertAlmostEqual(waits[2], 2.0, places=1)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual([e2e.Pace(None).wait() for _ in range(2)], [0.0, 0.0])

    def test_grades_against_the_owners_labels(self):
        def grades(**output):
            found = e2e._grades({"stage1": True, "shown": "claim", "lead": "claim", **output}, {"look_up": "yes", "badge": "yes"})
            return list(found.values())
        self.assertEqual(grades(), ["right", "right"])
        self.assertEqual(grades(shown="nothing", lead="none"), ["right", "wrong"])
        self.assertEqual(grades(shown="failed", lead="none"), ["right", "failed"])
        self.assertEqual(grades(stage1=None, shown="failed", lead="none"), ["wrong", "failed"])

    def _pair(self, checker, research=None, supported=True):
        """One lookup with made-up research, the app's own merging, and no network."""
        url = "https://a.gov/x"
        note = {"decision": "write_note", "lead_claim": "x cures y", "wrong_impression": "w", "badge": "No proof yet",
                "takeaway": "No trial shows it.", "receipts": [{"url": url}], "context_category": "factual_error"}
        tie = {"level": 0, "receipts": []}
        checked = []

        def verify(**asked):
            checked.append(asked["model"])
            return e2e.verifier.VerificationResult(
                supported=supported, status="approved" if supported else "rejected", reason="r",
                verified_urls=asked["cited_urls"] if supported else [])

        with mock.patch.dict("os.environ", {"OPENROUTER_API_KEY": "x"}), \
                mock.patch.object(llm, "_complete", side_effect=AssertionError("network")), \
                mock.patch.object(e2e.option_c, "_research_with_backup",
                                  return_value=(tie, {}, {}, "openrouter", [])) as ties, \
                mock.patch.object(e2e.claim_context, "_research", return_value=(note, {url: "text"})) as claims, \
                mock.patch.object(e2e.claim_context, "badge_repeats_claim", return_value=False) as small, \
                mock.patch.object(stage1_compare, "ask") as stage_1, \
                mock.patch.object(e2e.verifier, "verify_finding", side_effect=verify):
            row = e2e.look_up("A", CLIP, checker=checker, first={**YES, "cost": 9.0}, research=research)
        stage_1.assert_not_called()
        return row, checked, ties.call_count + claims.call_count, small.call_args and small.call_args.kwargs["model"]

    def test_the_researcher_alone_shows_what_it_drafted(self):
        row, checked, researched, small = self._pair("none")
        self.assertEqual((row["shown"], checked, researched, small), ("claim", [], 2, "A"))
        self.assertEqual((row["model"], row["verifier"], row["cost"], row["errors"]), ("A", "none", 0.0, []))

    def test_each_verifier_judges_the_same_saved_drafts(self):
        drafts = json.loads(json.dumps(self._pair("none")[0]))["research"]
        row, checked, researched, small = self._pair("B", drafts, supported=False)
        self.assertEqual((row["shown"], checked, researched, small), ("nothing", ["B"], 0, "B"))
        self.assertEqual(self._pair("B", drafts)[0]["shown"], "claim")

    def test_times_each_step_on_its_own(self):
        real_ties, real_claim = e2e.option_c.run_option_c, e2e.claim_context.run_claim_context
        with mock.patch.object(e2e.time, "perf_counter", side_effect=iter(range(0, 100000, 1)).__next__):
            timed = self._pair("B")[0]["step_sec"]
        self.assertEqual(set(timed), {"tie research", "tie check", "claim research", "claim check"})
        self.assertGreater(timed["claim check"], 0)
        self.assertEqual((e2e.option_c.run_option_c, e2e.claim_context.run_claim_context), (real_ties, real_claim))

    def test_saved_research_takes_no_time_of_its_own(self):
        drafts = self._pair("none")[0]["research"]
        self.assertEqual(set(self._pair("B", drafts)[0]["step_sec"]), {"tie check", "claim check"})

    def test_times_the_tie_decision(self):
        with mock.patch.object(e2e.combined, "is_direct_tie", return_value=True), \
                mock.patch.object(e2e.option_c, "run_option_c", side_effect=self._shown_tie), \
                mock.patch.object(e2e.claim_context, "run_claim_context",
                                  return_value={"outcome": "no_note_needed", "claim_context": None}):
            row = e2e.look_up("T", CLIP, first={**YES, "cost": 0.0})
        self.assertIn("tie decision", row["step_sec"])

    def test_each_step_can_have_its_own_model(self):
        with mock.patch.object(e2e.combined, "is_direct_tie", return_value=False) as rated, \
                mock.patch.object(e2e.option_c, "run_option_c", side_effect=self._shown_tie) as tie, \
                mock.patch.object(e2e.claim_context, "run_claim_context",
                                  return_value={"outcome": "no_note_needed", "claim_context": None}) as claims:
            row = e2e.look_up("T", CLIP, checker="V", claims_model="C", rater="R", first={**YES, "cost": 0.0})
        self.assertEqual((tie.call_args.kwargs["research_model"], tie.call_args.kwargs["verifier_model"]), ("T", "V"))
        self.assertEqual((claims.call_args.kwargs["research_model"], claims.call_args.kwargs["verifier_model"]), ("C", "V"))
        self.assertEqual((rated.call_args.kwargs["provider"], rated.call_args.kwargs["model"]), ("openrouter", "R"))
        self.assertEqual((row["model"], row["claims_model"], row["rater"], row["verifier"]), ("T", "C", "R", "V"))

    @staticmethod
    def _shown_tie(*_, **__):
        return {"outcome": "shown", "shown": True, "level": 3, "badge": "Owns it", "takeaway": "Owns it.", "tie_category": "ownership_equity",
                "identity_resolved": True, "verified_urls": ["https://a.gov/x"], "titles": {}, "verification_status": "approved",
                "verification_reason": "r", "fetches": [], "registries_used": [], "model_provider": "openrouter",
                "verifier_provider": "openrouter", "timing_ms": {}}

    def test_ties_and_claims_can_come_from_different_saved_runs(self):
        saved = {"A": {"x": {"model": "A", "research": {"tie": 1, "claim": 2}, "research_cost": {"tie": 0.5, "claim": 0.6}}, "y": {"model": "A", "research": {"tie": 5, "claim": 6}}},
                 "C": {"x": {"model": "Z", "claims_model": "C", "research": {"tie": 3, "claim": 4}}}}
        self.assertEqual(e2e.join_drafts(saved["A"], saved["C"], "A", "C"), {"x": {"tie": 1, "claim": 4, "cost": {"tie": 0.5, "claim": None}}})
        self.assertEqual(e2e.join_drafts(saved["A"], None, "A", "A")["y"], {"tie": 5, "claim": 6, "cost": {"tie": None, "claim": None}})
        half = {"x": {"model": "A", "research": {"tie": 1}}}
        self.assertEqual(e2e.join_drafts(half, None, "A", "A"), {"x": {"tie": 1, "cost": {"tie": None}}})  # So look_up calls it a failure.
        with self.assertRaisesRegex(ValueError, "claims"):
            e2e.join_drafts(saved["A"], None, "A", "C")

    def test_missing_research_is_a_failure_not_silence(self):
        drafts = self._pair("none")[0]["research"]
        del drafts["claim"]
        row = self._pair("B", drafts)[0]
        self.assertEqual((row["shown"], row["errors"][0]), ("failed", "claim_context_error:RuntimeError"))

    def test_freezing_stage_1_asks_once_and_never_saves_a_failure(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder, mock.patch("builtins.print"), \
                mock.patch.object(stage1_compare, "ask", side_effect=[{"said": None}, YES]) as ask:
            path = Path(folder) / "s.json"
            for _ in range(3):
                e2e.freeze_stage1([CLIP], path)
            self.assertEqual((ask.call_count, json.loads(path.read_text())), (2, {"a": YES}))

    def test_the_summary_and_the_dataset_leave_out_the_clip(self):
        sent = []

        class Step:
            def update(self, **values):
                sent.append(values)

        client = mock.MagicMock()
        client.start_as_current_observation.return_value.__enter__.return_value = Step()
        client.get_current_trace_id.return_value = "t"
        client.get_dataset.return_value.items = [mock.Mock(input={"clip": 7}, expected_output={"look_up": "yes", "badge": "yes"})]

        def experiment(*, data, task, **_):
            import asyncio
            sent.append(asyncio.run(task(item=data[0])))
            return mock.Mock(experiment_url="")

        client.run_experiment.side_effect = experiment
        verdict = Stage2Verdict(level=2, badge="private badge", takeaway="private takeaway", gate2_relevant=True)
        import tempfile
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(stage1_compare, "ask", return_value=YES), \
                mock.patch.object(combined, "run_stage2_combined", return_value=verdict):
            out = Path(folder) / "o.jsonl"
            e2e.run("m", [CLIP], {"a": {"look_up": "yes", "badge": "yes"}}, out, client=client, dataset="d", name="n",
                    budget=1.0, max_searches=9)
            self.assertIn("private badge", out.read_text())
        told = json.dumps(sent) + str(client.create_dataset_item.call_args_list)
        for word in ("private", "someone", "x cures y", "Acme"):
            self.assertNotIn(word, told)


if __name__ == "__main__":
    unittest.main()
