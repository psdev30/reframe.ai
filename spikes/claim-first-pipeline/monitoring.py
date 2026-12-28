"""Optional Datadog monitoring of lookups: which step ran, how long it took and how it ended.

Nothing about WHAT was looked up is sent. Only the facts listed in `_FACTS`, error types, the
model's name and token counts are recorded, never a handle, claim, prompt, answer, search, page
address or error message. That is why Datadog's automatic tracing stays off: it copies prompts.

Off unless DD_API_KEY is set. A problem here must never break a lookup.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Literal, ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")
Kind = Literal["workflow", "agent", "task", "tool", "llm"]

STUDENT_SITE = "us5.datadoghq.com"  # Datadog keeps every student account here.

# The only facts that can be recorded, with the only words each may hold. A model or a website
# could supply some of these values, so any other word is recorded as "other".
_FACTS: dict[str, frozenset[str]] = {
    "outcome": frozenset({
        "shown", "nothing", "failed", "silent", "rejected", "incomplete_draft", "verify_error", "skipped",
        "no_note_needed", "not_enough_evidence", "approved", "unverified_source", "invalid", "error",
    }),
    "hit_deadline": frozenset({"yes", "no"}),
    "page_from": frozenset({"live_fetch", "exa_fallback", "blocked"}),
    "page_read": frozenset({"yes", "no"}),
    "registry": frozenset({"wikidata", "senate_lda", "fara", "openfec", "cms_open_payments"}),
    "registry_status": frozenset({"hit", "miss", "skipped", "error"}),
}

_llmobs: Any = None  # Datadog's LLMObs class once started.


def start() -> bool:
    """Turn monitoring on if there is a key. Returns whether it is on."""
    global _llmobs
    api_key = os.environ.get("DD_API_KEY", "").strip()
    if not api_key or _llmobs is not None:
        return _llmobs is not None
    # Datadog reads these when it is imported. They stop it from reporting on this computer and
    # repository, and from being reconfigured from its website.
    for setting in ("INSTRUMENTATION_TELEMETRY_ENABLED", "REMOTE_CONFIGURATION_ENABLED",
                    "TRACE_GIT_METADATA_ENABLED", "TRACE_REPORT_HOSTNAME"):
        os.environ[f"DD_{setting}"] = "false"
    try:
        import ddtrace
        from ddtrace.llmobs import LLMObs

        LLMObs.enable(
            agent_service="reframe",
            service="reframe-server",
            site=os.environ.get("DD_SITE", "").strip() or STUDENT_SITE,
            api_key=api_key,
            agentless_enabled=True,  # Send straight to Datadog, with no extra program to install.
            integrations_enabled=False,
            span_processor=_drop_text,
        )
        ddtrace.patch(futures=True)  # Keeps the steps of one lookup together across threads.
    except Exception as exc:
        print(f"Datadog monitoring is off: {type(exc).__name__}", flush=True)
        return False
    _llmobs = LLMObs if LLMObs.enabled else None
    return _llmobs is not None


def _drop_text(span: Any) -> Any:
    """A second guard. Nothing here records text, but Datadog's own tracing would."""
    span.input = []
    span.output = []
    return span


class Step:
    """One recorded step. Does nothing while monitoring is off."""

    def __init__(self, span: Any = None) -> None:
        self._span = span

    def note(self, **facts: str) -> None:
        self._annotate(tags={
            name: value if value in _FACTS[name] else "other" for name, value in facts.items() if name in _FACTS
        })

    def tokens(self, usage: Any) -> None:
        """Record the counts from a provider's `usage`."""
        names = {"input_tokens": "prompt_tokens", "output_tokens": "completion_tokens", "total_tokens": "total_tokens"}
        counts = {ours: getattr(usage, theirs, None) for ours, theirs in names.items()}
        self._annotate(metrics={name: count for name, count in counts.items() if isinstance(count, int)})

    def failed(self, exc: BaseException) -> None:
        # The type only: the message could contain what was looked up.
        self._annotate(tags={"error_type": type(exc).__name__})
        if self._span is not None:
            self._span.error = 1

    def finish(self) -> None:
        if self._span is not None:
            try:
                self._span.finish()
            except Exception:
                pass

    def _annotate(self, **values: Any) -> None:
        if self._span is not None:
            try:
                _llmobs.annotate(self._span, **values)
            except Exception:
                pass


@contextmanager
def step(kind: Kind, name: str, **model: str) -> Iterator[Step]:
    """Record a step. `model` is model_name and model_provider, for kind "llm"."""
    span = None
    if _llmobs is not None:
        try:
            span = getattr(_llmobs, kind)(name=name, **model)
        except Exception:
            pass
    current = Step(span)
    try:
        yield current
    except BaseException as exc:
        current.failed(exc)
        raise
    finally:
        current.finish()  # Not `with span`, which would copy the error message and lines of code.


def traced(kind: Kind, name: str, **facts: Callable[[Any], str]) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Record every call of a function. Each of `facts` picks one from its result."""

    def wrap(function: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(function)
        def run(*args: P.args, **kwargs: P.kwargs) -> R:
            with step(kind, name) as current:
                result = function(*args, **kwargs)
                for fact, pick in facts.items():
                    try:
                        current.note(**{fact: pick(result)})
                    except Exception:
                        pass
                return result

        return run

    return wrap
