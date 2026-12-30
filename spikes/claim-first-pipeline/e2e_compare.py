"""Run whole lookups with one model doing every AI step, on clips the owner labelled (PRA-58, PRA-83).

The model decides if a clip is worth looking up, researches ties and claims, verifies the notes and rates ties.
Everything else is the app's own code. Calls OpenRouter, which costs money, so it stops at --budget, and Exa,
which has a monthly allowance, so it stops at --max-searches. One clip at a time, so run one process per model.

    python3 e2e_compare.py --model qwen/qwen4-35b-a3b:off@coreweave --labels .cache/e2e_labels.json \\
        --clips .cache/stage1_clips_finals.json --out .cache/e2e_qwen.jsonl

Model names work as in stage1_compare.py. Lookups wait for a slow model instead of giving up like the app does,
and `in_time` says whether the app would have shown the result before its deadline.

The --out file holds what would be shown and the drafts, so keep it in .cache and never commit it. Langfuse gets
clip numbers, labels, fixed outcomes, timings, tokens and cost, never what was said, searched or written (D67, D87).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import threading
import time
from pathlib import Path
from typing import Any
from unittest import mock

from langfuse import Evaluation, Langfuse

import claim_context
import combined
import grade_clips
import llm
import monitoring
import option_c
import stage1
import stage1_compare
import web_search
from schemas import Stage1TriageOutput

PATIENT_SEC = 600.0
APP_DEADLINE_SEC = combined.HARD_DEADLINE_SEC
REAL_SLEEP = time.sleep
SEARCH_TRIES = 5


class Meter:
    """What one lookup used, and what each half of it decided. Lookups run on several threads."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.cost, self.calls, self.tokens_in, self.tokens_out, self.searches, self.waited = 0.0, 0, 0, 0, 0, 0.0
        self.search_retries = 0
        self.halves: dict[str, Any] = {}
        self.tie_strength: str | None = None

    def add(self, **amounts: float) -> None:
        with self.lock:
            for name, amount in amounts.items():
                setattr(self, name, getattr(self, name) + amount)


class Pace:
    """Keeps calls under a service's limit, which is cleaner than being refused and waiting."""

    def __init__(self, per_minute: float | None) -> None:
        self.gap, self.next, self.lock = 60.0 / per_minute if per_minute else 0.0, 0.0, threading.Lock()

    def wait(self) -> float:
        """Sleep until the next call is allowed. Returns the seconds waited."""
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        if at > now:
            REAL_SLEEP(at - now)
        return at - now


def with_setup(request: dict[str, Any], model: str) -> dict[str, Any]:
    """The app's request, with this model's thinking setting and hosting company."""
    name, _, host = model.partition("@")
    name, off = name.removesuffix(":off"), name.endswith(":off")
    request = {**request, "model": name}
    request.pop("reasoning_effort", None)
    if name in stage1_compare.NO_TEMPERATURE:
        request.pop("temperature", None)
    extra = {**request.get("extra_body", {}), "reasoning": {"enabled": False} if off else {"effort": "low"}}
    if host:
        extra["provider"] = {"only": [host]}
    return {**request, "extra_body": extra}


def look_up(model: str, clip: dict[str, Any], pace: Pace | None = None) -> dict[str, Any]:
    """One clip, start to finish. "failed" means a service or the model broke, which is never counted as silence."""
    meter, pace = Meter(), pace or Pace(None)
    real_complete, real_search = llm._complete, web_search.search
    real_ties, real_claim, real_rating = option_c.run_option_c, claim_context.run_claim_context, combined.is_direct_tie

    def complete(provider: Any, request: dict[str, Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
        meter.add(waited=pace.wait())
        reply = real_complete(provider, with_setup(request, model), *args, **kwargs)
        usage = reply.get("usage") or {}
        meter.add(cost=usage.get("cost") or 0.0, calls=1, tokens_in=usage.get("prompt_tokens") or 0,
                  tokens_out=usage.get("completion_tokens") or 0)
        return reply

    def search(query: str) -> Any:
        meter.add(searches=1)
        for attempt in range(SEARCH_TRIES):
            try:
                return real_search(query)
            except web_search.SearchError:  # Usually too many at once, because several models run side by side.
                if attempt == SEARCH_TRIES - 1:
                    raise
                meter.add(waited=1.5 * (attempt + 1), search_retries=1)
                REAL_SLEEP(1.5 * (attempt + 1))
        raise AssertionError("unreachable")

    def sleep(seconds: float) -> None:
        meter.add(waited=seconds)
        REAL_SLEEP(seconds)

    def keep(half: str, function: Any) -> Any:
        def run(*args: Any, **kwargs: Any) -> Any:
            result = function(*args, **kwargs)
            meter.halves[half] = {k: result.get(k) for k in (
                "outcome", "draft", "badge", "takeaway", "verified_urls", "verification_status", "verification_reason")}
            return result
        return run

    def rate(*args: Any, **kwargs: Any) -> bool:
        direct = real_rating(*args, **kwargs)
        meter.tie_strength = "direct" if direct else "background"
        return direct

    started = time.time()
    meter.add(waited=pace.wait())
    first = stage1_compare.ask(model, stage1.PROMPT, clip)
    meter.add(cost=first["cost"], calls=1, tokens_in=first.get("tokens_in") or 0, tokens_out=first.get("tokens_out") or 0)
    result: dict[str, Any] = {"clip": clip["id"], "n": clip["n"], "model": model, "stage1": first["said"],
                              "stage1_why": first["why"], "claims": first.get("claims"), "started": started,
                              "stage1_sec": round(first["seconds"], 2)}
    verdict: dict[str, Any] | None = None
    errors: list[str] = []
    if first["said"] is None:
        shown = "failed"
        errors = ["stage1"]
    elif not first["said"]:
        shown = "skipped"
    else:
        domain, names = first.get("domain"), first.get("names")
        triage = Stage1TriageOutput(
            should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=0.0, handle=clip["handle"],
            display_name="", domain=domain if domain in stage1.DOMAINS else "general_claim", claim_query=first["claim"],
            mentioned_entities=[n for n in names if isinstance(n, str)][:4] if isinstance(names, list) else [],
            caption=clip["caption"], speech=clip["speech"])
        options = {"research_provider": "openrouter", "research_model": model,
                   "verifier_provider": "openrouter", "verifier_model": model}
        with mock.patch.object(llm, "_complete", complete), mock.patch.object(web_search, "search", search), \
                mock.patch.object(option_c, "run_option_c", keep("tie", real_ties)), \
                mock.patch.object(claim_context, "run_claim_context", keep("claim", real_claim)), \
                mock.patch.object(combined, "is_direct_tie", rate), mock.patch.object(time, "sleep", sleep), \
                mock.patch.object(llm, "CHAT_TIMEOUT_SEC", 120.0), \
                mock.patch.object(combined, "SOFT_DEADLINE_SEC", PATIENT_SEC), \
                mock.patch.object(combined, "HARD_DEADLINE_SEC", PATIENT_SEC):
            verdict = combined.run_stage2_combined(
                triage, claim_options=options, allow_backup=False, use_cache=False, wait_for_quota=True, **options,
            ).model_dump(mode="json")
        errors = verdict["validation_errors"]
        shown = grade_clips.outcome(verdict)
        if errors and shown == "nothing":
            shown = "failed"
    return {**result, "shown": shown, "lead": lead(verdict), "verdict": verdict, "errors": errors, "halves": meter.halves,
            "tie_strength": meter.tie_strength, "seconds": round(time.time() - started, 1), "waited": round(meter.waited, 1),
            "in_time": in_time(verdict), "cost": meter.cost, "calls": meter.calls, "tokens_in": meter.tokens_in,
            "tokens_out": meter.tokens_out, "searches": meter.searches, "search_retries": meter.search_retries}


def lead(verdict: dict[str, Any] | None) -> str:
    """What the badge is about, as the apps decide it."""
    if verdict is None or (not verdict["level"] and verdict["claim_context"] is None):
        return "none"
    return "tie" if verdict["level"] and (verdict["gate2_relevant"] or verdict["claim_context"] is None) else "claim"


def in_time(verdict: dict[str, Any] | None) -> bool | None:
    """Would the badge's own half have finished before the app's deadline? None if there was no badge."""
    about = lead(verdict)
    if verdict is None or about == "none":
        return None
    return verdict["timing_ms"].get("tie_ms" if about == "tie" else "claim_context_ms", 0.0) <= 1000 * APP_DEADLINE_SEC


def _grade_clip(*, output: Any, expected_output: Any, **_: Any) -> list[Evaluation]:
    if not output:
        return []
    said = {True: "yes", False: "no", None: "failed"}[output["stage1"]]
    grades = [Evaluation(name="stage 1", value="right" if said == expected_output["look_up"] else "wrong")]
    if expected_output["badge"] in ("yes", "no"):
        got = "failed" if output["shown"] == "failed" else "no" if output["lead"] == "none" else "yes"
        grades.append(Evaluation(name="badge or silence", value="failed" if got == "failed" else
                                 "right" if got == expected_output["badge"] else "wrong"))
    return grades


def run(model: str, clips: list[dict[str, Any]], labels: dict[str, dict[str, str]], out: Path, *, client: Langfuse,
        dataset: str, name: str, budget: float, max_searches: int, pace: Pace | None = None) -> tuple[float, int]:
    """Look up the clips not already in `out`. Clips where anything failed are tried again. Returns dollars and searches."""
    saved = [json.loads(line) for line in out.read_text().splitlines()] if out.exists() else []
    spent, searches = sum(r["cost"] for r in saved), sum(r["searches"] for r in saved)
    done = {r["clip"] for r in saved if not r["errors"]}  # If one half broke, the other may only look like the answer.
    by_number = {clip["n"]: clip for clip in clips}
    client.create_dataset(name=dataset, description="Clips the owner labelled, for whole lookups. Clip numbers only.")
    known = {item.input["clip"] for item in client.get_dataset(dataset).items}  # Langfuse allows 100 requests a minute.
    for number, clip in by_number.items():
        if number in known:
            continue
        client.create_dataset_item(dataset_name=dataset, id=f"{dataset}-{number}", input={"clip": number},
                                   expected_output=labels[clip["id"]])
    todo = [i for i in client.get_dataset(dataset).items if i.input["clip"] in by_number
            and by_number[i.input["clip"]]["id"] not in done]

    async def task(*, item: Any, **_: Any) -> dict[str, Any] | None:
        nonlocal spent, searches
        clip = by_number[item.input["clip"]]
        if spent >= budget or searches >= max_searches:
            return None
        with client.start_as_current_observation(as_type="chain", name="whole lookup") as step:
            try:
                result = await asyncio.to_thread(look_up, model, clip, pace)
            except Exception as exc:  # Langfuse copies error messages, which could quote the clip.
                result = {"clip": clip["id"], "n": clip["n"], "model": model, "stage1": None, "shown": "failed",
                          "lead": "none", "errors": [type(exc).__name__], "seconds": 0.0, "cost": 0.0, "searches": 0}
            facts = {k: result.get(k) for k in ("stage1", "shown", "lead", "tie_strength", "in_time", "seconds", "waited",
                                                "cost", "calls", "tokens_in", "tokens_out", "searches")}
            facts["halves"] = {k: v["outcome"] for k, v in (result.get("halves") or {}).items()}
            step.update(output=facts, metadata={"asked_for": model})
            result["trace"] = client.get_current_trace_id()
        spent, searches = spent + result["cost"], searches + result["searches"]
        with out.open("a") as file:
            file.write(json.dumps(result, ensure_ascii=False) + "\n")
        print(f"{model} clip {clip['n']}: {result['shown']} {result['errors'] or ''} {result['seconds']}s", flush=True)
        return facts

    if todo:
        found = client.run_experiment(name=name, run_name=f"{name} · {model}", data=todo, task=task, evaluators=[_grade_clip],
                                      max_concurrency=1, metadata={"model": model})
        print(found.experiment_url or "", flush=True)
    client.flush()
    return spent, searches


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", required=True)
    parser.add_argument("--labels", type=Path, required=True, help='{"clip id": {"look_up": "yes", "badge": "yes", "no" or "unknown"}}')
    parser.add_argument("--clips", type=Path, required=True, help="[{id, n, handle, caption, speech}]")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--name", default="End to end")
    parser.add_argument("--dataset", default="end-to-end-owner-labels")
    parser.add_argument("--only", type=int, nargs="+", help="Clip numbers")
    parser.add_argument("--budget", type=float, default=0.4, help="Stop once this many dollars are spent.")
    parser.add_argument("--max-searches", type=int, default=250)
    parser.add_argument("--per-minute", type=float, help="Most calls a minute, for a model with a limit. Its times then "
                        "say nothing about speed.")
    args = parser.parse_args()
    client = Langfuse()
    if not client.auth_check() or not monitoring.start():
        raise SystemExit("Langfuse refused the key, so nothing was run.")
    clips = [c for c in json.loads(args.clips.read_text()) if not args.only or c["n"] in args.only]
    spent, searches = run(args.model, clips, json.loads(args.labels.read_text()), args.out, client=client,
                          dataset=args.dataset, name=args.name, budget=args.budget, max_searches=args.max_searches,
                          pace=Pace(args.per_minute))
    print(f"Spent ${spent:.3f} and {searches} searches so far.")


if __name__ == "__main__":
    main()
