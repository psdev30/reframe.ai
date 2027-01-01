"""A real Langfuse client whose records and grades stay in memory, for the benchmark tests."""

from contextlib import contextmanager
from unittest import mock
from uuid import uuid4

from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


@contextmanager
def recorded():
    """Gives (client, spans, grades). `spans()` maps each record's name to it. `grades` fills with what would be sent."""
    provider, outbox = TracerProvider(), InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(outbox))
    # Langfuse gives back an earlier client when the key is the same.
    client = Langfuse(public_key=f"pk-lf-{uuid4()}", secret_key="sk-lf-test", tracer_provider=provider,
                      base_url="http://127.0.0.1:9", span_exporter=InMemorySpanExporter())
    with mock.patch.object(client, "create_score") as grade, mock.patch.object(client, "_get_project_id", return_value=None), \
            mock.patch.object(client, "flush"):
        yield client, lambda: {span.name: span for span in outbox.get_finished_spans()}, grade.call_args_list


def is_graded_on_its_task(test, spans, grades, expected):
    """Each grade sits on Langfuse's own record of the clip, where the page that compares runs looks for it."""
    task = spans["experiment-item-task"].context
    for grade in grades:
        test.assertEqual((grade.kwargs["trace_id"], grade.kwargs["observation_id"]),
                         (format(task.trace_id, "032x"), format(task.span_id, "016x")))
    test.assertEqual({g.kwargs["name"]: g.kwargs["value"] for g in grades}, expected)
