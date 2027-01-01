import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from langfuse import Langfuse
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.trace import TracerProvider

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stage1_compare as compare  # noqa: E402
from recorded_benchmark import is_graded_on_its_task, recorded  # noqa: E402

OFFLINE = Langfuse(public_key="pk-lf-test", secret_key="sk-lf-test", tracing_enabled=False)


def call(clip, said, *, model="m", seconds=1.0, cost=0.001):
    return {"model": model, "prompt": "new", "clip": clip, "run": 0, "said": said, "seconds": seconds, "cost": cost}


class Stage1CompareTests(unittest.TestCase):
    def test_scores_misses_false_alarms_and_failures_separately(self):
        labels = {"1": True, "2": True, "3": False, "4": False}
        calls = [call("1", True), call("2", False), call("3", True), call("4", None)]
        row = compare.score(calls, labels)[0]
        self.assertEqual((row["right"], row["missed"], row["false_alarms"], row["no_answer"]), (0.25, 0.5, 0.5, 1))
        self.assertAlmostEqual(row["cost_per_1000"], 1.0)

    def test_counts_clips_whose_answer_changed_between_runs(self):
        row = compare.score([call("1", True), call("1", False), call("2", True), call("2", True)], {"1": True, "2": True})[0]
        self.assertEqual(row["changed"], 1)

    def test_stops_before_the_budget_is_spent_and_resumes_where_it_stopped(self):
        clips = [{"id": str(n), "n": n, "handle": "a", "caption": "c", "speech": "s"} for n in range(5)]
        labels = {clip["id"]: True for clip in clips}
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "calls.jsonl"
            reply = {"said": True, "seconds": 1.0, "cost": 1.0}
            with mock.patch.object(compare, "ask", return_value=reply) as ask:
                compare.run(clips, labels, {"new": "p"}, ["m"], 1, out, budget=2.0, workers=1, client=OFFLINE)
                self.assertEqual(ask.call_count, 2)
                compare.run(clips, labels, {"new": "p"}, ["m"], 1, out, budget=99.0, workers=1, client=OFFLINE)
                self.assertEqual(ask.call_count, 5)
            self.assertEqual(len({json.loads(line)["clip"] for line in out.read_text().splitlines()}), 5)

    def test_each_clip_has_only_the_records_that_say_something(self):
        clip = {"id": "1", "n": 1, "handle": "a", "caption": "c", "speech": "s"}
        reply = {"said": True, "why": "makes a claim", "seconds": 1.0, "cost": 0.0}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(compare, "ask", return_value=reply), \
                recorded() as (client, spans, grades):
            compare.run([clip], {"1": True}, {"new": "p"}, ["m"], 1, Path(folder) / "calls.jsonl", budget=1.0, workers=1, client=client)
        self.assertEqual(set(spans()), {"experiment-item-run", "experiment-item-task", "stage1-claim-check"})
        of_the_clip = [g for g in grades if "trace_id" in g.kwargs]
        self.assertGreater(len(grades), len(of_the_clip))  # The run's totals are still sent.
        is_graded_on_its_task(self, spans(), of_the_clip, {"result": compare._result(True, True)})

    def test_a_clip_that_langfuse_holds_twice_is_asked_once(self):
        clip = {"id": "a", "n": 2, "handle": "a", "caption": "c", "speech": "s"}
        copies = [mock.Mock(id="labels-2", input={"clip": 2}) for _ in range(2)]  # Uploaded on two different days.
        client = mock.MagicMock()
        client.get_dataset.return_value.items = copies
        with tempfile.TemporaryDirectory() as folder:
            compare.run([clip], {"a": True}, {"new": "p"}, ["m"], 1, Path(folder) / "calls.jsonl", budget=1.0, workers=1,
                        client=client, dataset="labels")
        self.assertEqual(len(client.run_experiment.call_args.kwargs["data"]), 1)

    def test_asks_again_when_the_service_was_busy_and_never_scores_it(self):
        clips = [{"id": "1", "n": 1, "handle": "a", "caption": "c", "speech": "s"}]
        busy = {"said": None, "why": "HTTP 429", "seconds": 1.0, "cost": 0.0}
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "calls.jsonl"
            for reply in (busy, {**busy, "said": True, "why": "makes a claim"}):
                with mock.patch.object(compare, "ask", return_value=reply) as ask:
                    compare.run(clips, {"1": True}, {"new": "p"}, ["m"], 1, out, budget=9.0, workers=1, client=OFFLINE)
                    self.assertEqual(ask.call_count, 1)
            row = compare.score([json.loads(line) for line in out.read_text().splitlines()], {"1": True})[0]
        self.assertEqual((row["calls"], row["right"], row["no_answer"]), (1, 1.0, 0))

    def test_langfuse_gets_the_answer_cost_and_score_but_nothing_from_the_clip(self):
        clip = {"id": "ig:SECRETID", "n": 162, "handle": "SECRETHANDLE", "caption": "SECRETCAPTION", "speech": "SECRETSPEECH"}
        reply = {"said": True, "why": "makes a claim", "seconds": 0.6, "cost": 0.002, "provider": "Together",
                 "tokens_in": 900, "tokens_out": 40, "claim": "SECRETCLAIM", "summary": "SECRETSUMMARY"}
        sent, scores = InMemorySpanExporter(), []
        provider = TracerProvider()
        client = Langfuse(public_key="pk-lf-sent", secret_key="sk-lf-sent", tracer_provider=provider,
                          span_exporter=InMemorySpanExporter())
        provider.add_span_processor(SimpleSpanProcessor(sent))
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(client, "create_score", side_effect=lambda **score: scores.append(score)), \
                mock.patch.object(client, "_get_project_id", return_value="p"):
            for number, side_effect in enumerate(([reply], TypeError("SECRETSPEECH"))):
                with mock.patch.object(compare, "ask", side_effect=side_effect):
                    compare.run([clip], {clip["id"]: False}, {"new": "SECRETPROMPT"}, ["maker/m:off@together"], 1,
                                Path(folder) / f"{number}.jsonl", budget=9.0, workers=1, client=client)
        everything = " ".join(span.to_json() for span in sent.get_finished_spans()) + repr(scores)
        self.assertNotIn("SECRET", everything)
        for expected in ("maker/m", "Together", "makes a claim", "0.002", "162"):
            self.assertIn(expected, everything)
        self.assertIn("false alarm", [score["value"] for score in scores])


if __name__ == "__main__":
    unittest.main()
