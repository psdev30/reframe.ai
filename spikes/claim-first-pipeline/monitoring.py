"""Optional Langfuse monitoring of claim checks and lookups: which step ran, how long it took and how it ended.

Nothing about WHAT was looked up is sent. Only the facts listed in `_FACTS`, error types, the
model and provider names, token counts, a random ID for each viewing of a Reel and the seconds since it
appeared are recorded, never a handle, claim, prompt, answer, search, page address or error message.
That is why Langfuse's OpenAI wrapper is not used: it copies prompts and answers.

Off unless LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set. A problem here must never break a lookup.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Literal, ParamSpec, TypeVar
from uuid import UUID

P = ParamSpec("P")
R = TypeVar("R")
Kind = Literal["chain", "agent", "tool", "generation"]  # Langfuse's own names. A generation is a model call.

# The only facts that can be recorded, with the only words each may hold. A model or a website
# could supply some of these values, so any other word is recorded as "other".
_FACTS: dict[str, frozenset[str]] = {
    "outcome": frozenset({
        "shown", "nothing", "failed", "left", "silent", "rejected", "incomplete_draft", "not_relevant", "verify_error", "skipped",
        "no_note_needed", "not_enough_evidence", "approved", "unverified_source", "invalid", "error",
        "defensible", "evidence_split",  # Claim Context: some real evidence, and a sound broader idea.
        "yes", "no",  # The claim check: is it worth looking up?
        "found",  # Creator ties: `tie` on the lookup says whether the viewer saw it.
        "direct", "background",  # The tie rating: a strong or a loose tie.
        "repeats", "opposes", "other",  # The badge check: does it back the claim it should correct?
    }),
    # The claim check: why it said yes or no, then the model's answers to its four questions.
    "reason": frozenset({
        "makes a claim", "trying to convince you",
        "not serious", "openly an ad", "claim doesn't matter", "common-sense advice", "just reporting news", "no claim",
    }),
    "unserious": frozenset({"yes", "no"}),
    "only_an_ad": frozenset({"yes", "no"}),
    "pushing": frozenset({"claim", "convince", "common_sense", "report", "neither"}),
    "matters": frozenset({"yes", "no"}),
    "tie": frozenset({"badge", "in_note", "held_back"}),  # Where the viewer saw a tie that was found.
    "tie_claim": frozenset({"first", "later"}),  # The tie rating: does the tie fit the strongest claim or another?
    "hit_deadline": frozenset({"yes", "no"}),
    "page_from": frozenset({"live_fetch", "exa_fallback", "blocked"}),
    "page_read": frozenset({"yes", "no"}),
    "registry": frozenset({"wikidata", "senate_lda", "fara", "openfec", "cms_open_payments"}),
    "registry_status": frozenset({"hit", "miss", "skipped", "error"}),
}

_langfuse: Any = None  # The Langfuse client once started.


def start() -> bool:
    """Turn monitoring on if there are keys. Returns whether it is on."""
    global _langfuse
    has_keys = all(os.environ.get(f"LANGFUSE_{kind}_KEY", "").strip() for kind in ("PUBLIC", "SECRET"))
    if not has_keys or _langfuse is not None:
        return _langfuse is not None
    try:
        from langfuse import Langfuse
        from opentelemetry.instrumentation.threading import ThreadingInstrumentor

        client = Langfuse(flush_interval=1)  # Reads the keys and LANGFUSE_BASE_URL itself.
        ThreadingInstrumentor().instrument()  # Keeps the steps of one lookup together across threads.
    except Exception as exc:
        print(f"Langfuse monitoring is off: {type(exc).__name__}", flush=True)
        return False
    _langfuse = client
    return True


def _listed(facts: dict[str, str]) -> dict[str, str]:
    return {name: value if value in _FACTS[name] else "other" for name, value in facts.items() if name in _FACTS}


def note(**facts: str) -> None:
    """Add facts to the step that is running now, for code that did not start it."""
    if _langfuse is not None:
        try:
            _langfuse.update_current_span(metadata=_listed(facts))
        except Exception:
            pass


@contextmanager
def visit(visit_id: UUID | None, seconds_in: int | None = None) -> Iterator[None]:
    """Put everything recorded inside under one viewing of a Reel, which Langfuse calls a session.

    The app makes the ID at random, so it says nothing about the Reel or the viewer. `seconds_in` is how long
    the Reel had been on screen when the app asked.
    """
    grouping = None
    if _langfuse is not None and visit_id is not None:
        try:
            from langfuse import propagate_attributes

            grouping = propagate_attributes(
                session_id=str(visit_id), metadata=None if seconds_in is None else {"seconds_in": seconds_in})
            grouping.__enter__()
        except Exception:
            grouping = None
    try:
        yield
    finally:
        if grouping is not None:
            try:
                grouping.__exit__(None, None, None)
            except Exception:
                pass


class Step:
    """One recorded step. Does nothing while monitoring is off."""

    def __init__(self, observation: Any = None) -> None:
        self._observation = observation

    def note(self, **facts: str) -> None:
        self._update(metadata=_listed(facts))

    def tokens(self, usage: Any) -> None:
        """Record the counts from a provider's `usage`."""
        names = {"input": "prompt_tokens", "output": "completion_tokens", "total": "total_tokens"}
        counts = {ours: getattr(usage, theirs, None) for ours, theirs in names.items()}
        self._update(usage_details={name: count for name, count in counts.items() if isinstance(count, int)})

    def failed(self, exc: BaseException) -> None:
        # The type only: the message could contain what was looked up.
        self._update(level="ERROR", status_message=type(exc).__name__)

    def _update(self, **values: Any) -> None:
        if self._observation is not None:
            try:
                self._observation.update(**values)
            except Exception:
                pass


@contextmanager
def step(kind: Kind, name: str, *, model: str | None = None, provider: str | None = None) -> Iterator[Step]:
    """Record a step. `model` and `provider` are for kind "generation"."""
    recording = observation = None
    if _langfuse is not None:
        details = {"model": model, "metadata": {"provider": provider}} if kind == "generation" else {}
        try:
            recording = _langfuse.start_as_current_observation(as_type=kind, name=name, **details)
            observation = recording.__enter__()
        except Exception:
            recording = observation = None
    current = Step(observation)
    try:
        yield current
    except BaseException as exc:
        current.failed(exc)
        raise
    finally:
        if recording is not None:
            try:
                # Never passes on the error, or Langfuse would copy its message and lines of code.
                recording.__exit__(None, None, None)
            except Exception:
                pass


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
