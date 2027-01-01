"""Optional Langfuse monitoring of claim checks and lookups: each step, what it was given, what it found and how it ended.

Everything is recorded in full, on purpose (the owner's choice, D164): the Reel's caption and speech, every prompt and
answer, searches, pages, drafts, badges and reasons. Only keys and error messages are left out. An error's message could
quote a key or a request, so only its type is sent.

Off unless LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set. A problem here must never break a lookup.
"""

from __future__ import annotations

import functools
import hashlib
import inspect
import math
import os
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal, ParamSpec, TypeVar
from uuid import UUID

P = ParamSpec("P")
R = TypeVar("R")
# Langfuse's own names. A generation is a model call, and also a web search, because Langfuse keeps costs on no other kind.
Kind = Literal["chain", "agent", "tool", "generation"]

# The only facts that can be recorded, with the only words each may hold. A model or a website
# could supply some of these values, so any other word is recorded as "other".
_FACTS: dict[str, frozenset[str]] = {
    "outcome": frozenset({
        "shown", "nothing", "failed", "left", "silent", "rejected", "incomplete_draft", "not_relevant", "verify_error", "skipped",
        "no_note_needed", "not_enough_evidence", "approved", "unverified_source", "invalid", "error",
        "checks_out",  # Claim Context: every claim holds up, so nothing is shown.
        "only_opinions",  # Claim Context: there was nothing to check.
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


def start(environment: str | None = None) -> bool:
    """Turn monitoring on if there are keys. Returns whether it is on. Langfuse can filter by `environment`."""
    global _langfuse
    has_keys = all(os.environ.get(f"LANGFUSE_{kind}_KEY", "").strip() for kind in ("PUBLIC", "SECRET"))
    if not has_keys or _langfuse is not None:
        return _langfuse is not None
    try:
        from langfuse import Langfuse
        from opentelemetry.instrumentation.threading import ThreadingInstrumentor

        client = Langfuse(flush_interval=1, release=_code_version(),
                          **({"environment": environment} if environment else {}))  # Reads the keys and LANGFUSE_BASE_URL itself.
        ThreadingInstrumentor().instrument()  # Keeps the steps of one lookup together across threads.
    except Exception as exc:
        print(f"Langfuse monitoring is off: {type(exc).__name__}", flush=True)
        return False
    _langfuse = client
    return True


def _code_version() -> str:
    """The commit that is running, with "-dirty" if files were changed since."""
    try:
        return subprocess.run(["git", "describe", "--always", "--dirty"], cwd=Path(__file__).parent,
                              capture_output=True, text=True, timeout=5, check=True).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def prompt_version(messages: list[dict[str, Any]]) -> str:
    """A short code for the instructions, which changes when their wording does."""
    text = next((str(m.get("content")) for m in messages if m.get("role") == "system"), "")
    return "p" + hashlib.sha256(text.encode()).hexdigest()[:8]  # A code of digits alone would be read as a number.


def _listed(facts: dict[str, str]) -> dict[str, str]:
    return {name: value if value in _FACTS[name] else "other" for name, value in facts.items() if name in _FACTS}


def note(**facts: str) -> None:
    """Add facts to the step that is running now, for code that did not start it."""
    if _langfuse is not None:
        try:
            _langfuse.update_current_span(metadata=_listed(facts))
        except Exception:
            pass


def cost(dollars: Any) -> None:
    """Add what the step that is running now cost, for code that did not start it. It must be a generation."""
    if _langfuse is not None and _is_cost(dollars):
        try:
            _langfuse.update_current_generation(cost_details={"total": float(dollars)})
        except Exception:
            pass


def _is_cost(dollars: Any) -> bool:
    return type(dollars) in (int, float) and math.isfinite(dollars) and dollars >= 0


def _token_counts(usage: dict[str, Any]) -> dict[str, int]:
    """A provider's token counts under Langfuse's names. Langfuse adds the parts up, so no token may be in two of them."""
    counts = {}
    for ours, theirs, part, part_theirs in (("input", "prompt_tokens", "input_cached_tokens", "cached_tokens"),
                                            ("output", "completion_tokens", "output_reasoning_tokens", "reasoning_tokens")):
        count, details = usage.get(theirs), usage.get(f"{theirs}_details")
        if type(count) is not int:
            continue
        inside = details.get(part_theirs) if isinstance(details, dict) else None
        if type(inside) is int and 0 < inside <= count:
            counts[part] = inside
            count -= inside
        counts[ours] = count
    if type(usage.get("total_tokens")) is int:
        counts["total"] = usage["total_tokens"]
    return counts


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

    def show(self, **values: Any) -> None:
        """Record what the step was given (`input`) or found (`output`)."""
        self._update(**values)

    def call(self, request: dict[str, Any], reply: Any = None) -> None:
        """Record a model call's whole prompt, or its answer once there is one."""
        if self._observation is not None:
            try:
                if reply is None:
                    self.show(input={key: request[key] for key in ("messages", "tools") if request.get(key)})
                else:
                    self.show(output=reply.choices[0].message.to_dict(warnings=False))
            except Exception:
                pass

    def usage(self, usage: Any, *, free: bool = False) -> None:
        """Record the tokens and dollars from a provider's `usage`.

        `free` is for a call that is known to cost nothing. Without a cost, Langfuse guesses one from its own price list.
        """
        if not isinstance(usage, dict):
            return
        counts, dollars = _token_counts(usage), 0.0 if free else usage.get("cost")
        if counts:
            self._update(usage_details=counts)
        if _is_cost(dollars):
            self._update(cost_details={"total": float(dollars)})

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
def step(kind: Kind, name: str, *, model: str | None = None, provider: str | None = None,
         prompt: str | None = None) -> Iterator[Step]:
    """Record a step. `model`, `provider` and `prompt` are for kind "generation"."""
    recording = observation = None
    if _langfuse is not None:
        details = {"model": model, "metadata": {"provider": provider, "prompt": prompt}} if kind == "generation" else {}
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


def traced(
    kind: Kind, name: str, *, takes: Callable[[dict[str, Any]], Any] | None = None, gives: Callable[[Any], Any] | None = None,
    model: str | None = None, provider: str | None = None, **facts: Callable[[Any], str],
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Record every call of a function. Each of `facts` picks one from its result. `takes` picks what to show of its
    arguments, by name, and `gives` of its result."""

    def wrap(function: Callable[P, R]) -> Callable[P, R]:
        signature = inspect.signature(function)

        @functools.wraps(function)
        def run(*args: P.args, **kwargs: P.kwargs) -> R:
            with step(kind, name, model=model, provider=provider) as current:
                if takes and _langfuse is not None:
                    try:
                        current.show(input=takes(signature.bind(*args, **kwargs).arguments))
                    except Exception:
                        pass
                result = function(*args, **kwargs)
                if gives and _langfuse is not None:
                    try:
                        current.show(output=gives(result))
                    except Exception:
                        pass
                for fact, pick in facts.items():
                    try:
                        current.note(**{fact: pick(result)})
                    except Exception:
                        pass
                return result

        return run

    return wrap
