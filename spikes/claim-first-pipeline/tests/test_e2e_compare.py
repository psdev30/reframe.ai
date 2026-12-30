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
from schemas import Stage2Verdict  # noqa: E402

CLIP = {"id": "a", "n": 7, "handle": "someone", "caption": "private caption", "speech": "private speech"}
YES = {"said": True, "why": "makes a claim", "claim": "x cures y", "claims": ["x cures y"], "domain": "health_pharma",
       "names": ["Acme"], "cost": 0.01, "seconds": 1.0}


class EndToEndTests(unittest.TestCase):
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
            llm.chat_json("openrouter", "m", [])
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
            found = e2e._grade_clip(output={"stage1": True, "shown": "claim", "lead": "claim", **output},
                                    expected_output={"look_up": "yes", "badge": "yes"})
            return [g.value for g in found]
        self.assertEqual(grades(), ["right", "right"])
        self.assertEqual(grades(shown="nothing", lead="none"), ["right", "wrong"])
        self.assertEqual(grades(shown="failed", lead="none"), ["right", "failed"])
        self.assertEqual(grades(stage1=None, shown="failed", lead="none"), ["wrong", "failed"])

    def test_langfuse_never_gets_the_clip_or_what_was_written(self):
        sent = []

        class Step:
            def update(self, **values):
                sent.append(values)

        client = mock.MagicMock()
        client.start_as_current_observation.return_value.__enter__.return_value = Step()
        client.get_current_trace_id.return_value = "t"
        client.get_dataset.return_value.items = [mock.Mock(input={"clip": 7})]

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
