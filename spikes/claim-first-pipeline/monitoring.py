"""Optional Langfuse monitoring of claim checks and lookups: each step, what it was given, what it found and how it ended.

The Reel's caption and speech are never sent. Prompts hold them, so prompts are not sent either, and neither are error
messages. That is why Langfuse's OpenAI wrapper is not used: it copies prompts and answers. A model may still repeat
the Reel's words in a claim or a draft, so `show` takes out any five of them in a row. The rest is recorded on purpose
(the owner's choice, D127): the creator, claims, searches, pages, drafts, badges and reasons.

Off unless LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set. A problem here must never break a lookup.
"""

from __future__ import annotations

import functools
import hashlib
import inspect
import os
import re
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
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

LEFT_OUT = "[the video's words]"
_COPIED_WORDS = 5  # The same limit as for web searches.
_MAX_TEXT = 2000
_SAID = "reframe-reel-words"
# Languages written without spaces count one character as a word.
_WORD = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]|(?:(?![\u3040-\u30ff\u3400-\u9fff])\w)+(?:['’]\w+)*")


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


@contextmanager
def reel(caption: str, speech: str) -> Iterator[None]:
    """Allow text to be recorded inside, because the Reel's own words are known and can be taken out of it."""
    token = context = None
    if _langfuse is not None:
        try:
            from opentelemetry import context  # Follows the work into other threads.

            token = context.attach(context.set_value(_SAID, (caption, speech)))
        except Exception:
            token = None
    try:
        yield
    finally:
        if token is not None:
            context.detach(token)


def _runs(text: str) -> set[tuple[str, ...]]:
    words = [w.lower() for w in _WORD.findall(text)]
    return {tuple(words[i:i + _COPIED_WORDS]) for i in range(len(words) - _COPIED_WORDS + 1)}


def _without(value: Any, said: set[tuple[str, ...]]) -> Any:
    """The same data with the Reel's words taken out of every text in it."""
    if isinstance(value, dict):
        return {str(k): _without(v, said) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_without(v, said) for v in value]
    if not isinstance(value, str):
        return value
    words = list(_WORD.finditer(value))
    copied: list[list[int]] = []
    for i in range(len(words) - _COPIED_WORDS + 1):
        if tuple(w.group().lower() for w in words[i:i + _COPIED_WORDS]) in said:
            start, end = words[i].start(), words[i + _COPIED_WORDS - 1].end()
            if copied and start <= copied[-1][1]:
                copied[-1][1] = end
            else:
                copied.append([start, end])
    for start, end in reversed(copied):
        value = value[:start] + LEFT_OUT + value[end:]
    return value[:_MAX_TEXT]


def _showable(values: dict[str, Any]) -> dict[str, Any]:
    """`input` and `output` as they may be sent. Nothing outside `reel`."""
    from opentelemetry import context

    said = context.get_value(_SAID)
    if said is None:
        return {}
    runs = _runs(said[0]) | _runs(said[1])
    return {name: _without(value, runs) for name, value in values.items()}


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

    def show(self, **values: Any) -> None:
        """Record what the step was given (`input`) or found (`output`)."""
        if self._observation is not None:
            try:
                if safe := _showable(values):
                    self._update(**safe)
            except Exception:
                pass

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
    **facts: Callable[[Any], str],
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Record every call of a function. Each of `facts` picks one from its result. `takes` picks what to show of its
    arguments, by name, and `gives` of its result."""

    def wrap(function: Callable[P, R]) -> Callable[P, R]:
        signature = inspect.signature(function)

        @functools.wraps(function)
        def run(*args: P.args, **kwargs: P.kwargs) -> R:
            with step(kind, name) as current:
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
