"""Run whole lookups with one model doing every AI step, on clips the owner labelled (PRA-58, PRA-83).

The model decides if a clip is worth looking up, researches ties and claims, verifies the notes and rates ties.
Everything else is the app's own code. For researcher and verifier pairs, see below. Calls OpenRouter, which costs money, so it stops at --budget, and Exa,
which has a monthly allowance, so it stops at --max-searches. One clip at a time, so run one process per model.

    python3 e2e_compare.py --model qwen/qwen4-35b-a3b:off@coreweave --labels .cache/e2e_labels.json \\
        --clips .cache/stage1_clips_finals.json --out .cache/e2e_qwen.jsonl

Model names work as in stage1_compare.py. Lookups wait for a slow model instead of giving up like the app does,
and `in_time` says whether the app would have shown the result before its deadline.

**Researcher and verifier pairs (PRA-58).** Every pair gets the same claims, and all verifiers of one researcher get
the same drafts, so nothing else differs. Only step 2 uses searches.

    1. --freeze-stage1 --stage1 .cache/s1.json --clips ...       # once. Lists the clips Stage 1 skipped: to test those
                                                                 # anyway, set "said" to true and write "claim" by hand
    2. --model A --verifier none --stage1 .cache/s1.json --out .cache/A_none.jsonl ...       # once per researcher
    3. --model A --verifier B --drafts .cache/A_none.jsonl --stage1 .cache/s1.json --out .cache/A_B.jsonl ...
    4. python3 stage2_pairs.py ...                               # blind grading sheet, then the comparison

"none" shows every complete draft unchecked: the researcher alone. The verifier's model also answers the two small
questions, how strong a tie is and if a badge repeats the claim. With "none", the researcher's model does.

**A different model for each step (PRA-58).** --model finds ties, --claims-model checks claims, --rater decides if a tie
matters, and --verifier checks both. Test one step at a time, on saved drafts wherever possible, so only step 1 searches:

    1. Research: --model A --verifier none. One run gives both its ties and its claim notes, to be judged apart.
    2. Tie decision: the same --drafts each time, with a different --rater.
    3. Verifier: the same --drafts each time, with a different --verifier, or "none".
    4. The winners together: --model A --claims-model B --rater C --verifier D, on clips not used above.

Each result has `step_sec`, the seconds each step took. A step that had to wait for a service's limit looks slow: see `waited`.
`stage2_pairs.py --steps` then says at which step each wrong badge went wrong.

**Cost per right answer (PRA-191).** When a run ends, it prints how many clips were right, what they cost and the two
divided, and sends the same to the run in Langfuse. It covers everything in --out: models, searches, tries that failed,
and saved Stage 1 answers and research at what they cost when they were made. Only clips with a "yes" or "no" badge label
count. Labels may also say "tie" and "claim": with "claim" yes, a claim must lead the badge, and with only "tie" yes, a tie.
Read it next to the number right: a model that never shows anything is cheap, and right about every clip that needs nothing.

The --out file holds what would be shown and the drafts, so keep it in .cache and never commit it. Langfuse gets
clip numbers, labels, outcomes, timings, tokens and cost, and everything each step was given and wrote, with the whole
prompt, which holds the clip's caption and speech (D164).
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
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
import verifier
import web_search
from schemas import Stage1TriageOutput

PATIENT_SEC = 600.0
APP_DEADLINE_SEC = combined.HARD_DEADLINE_SEC
REAL_SLEEP = time.sleep
SEARCH_TRIES = 5
NO_VERIFIER = "none"
STAGE1_MODEL = f"{stage1.MODELS[0][1]}:off@together"  # The app's own, set up the same way (D105).


def _plus(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a + b


class Meter:
    """What one lookup used, and what each half of it decided. Lookups run on several threads."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.cost, self.calls, self.tokens_in, self.tokens_out, self.searches, self.waited = 0.0, 0, 0, 0, 0, 0.0
        self.search_retries = 0
        self.halves: dict[str, Any] = {}
        self.research: dict[str, Any] = {}
        self.tie_strength: str | None = None
        self.step_sec: dict[str, float] = {}
        # Dollars. None once a part of it is unknown, which must not look like free. `cost` is for models only.
        self.search_cost: float | None = 0.0
        self.reused_cost: float | None = 0.0
        self.research_cost: dict[str, float | None] = {}
        self._half = threading.local()

    @contextmanager
    def researching(self, half: str) -> Iterator[None]:
        """What this thread spends meanwhile is for this half's research."""
        before, self._half.name = getattr(self._half, "name", None), half
        try:
            yield
        finally:
            self._half.name = before

    def pay(self, kind: str, dollars: float | None) -> None:
        """Add to `cost`, `search_cost` or `reused_cost`, and to the research that is running, if any."""
        half = getattr(self._half, "name", None)
        with self.lock:
            setattr(self, kind, _plus(getattr(self, kind), dollars))
            if half and kind != "reused_cost":
                self.research_cost[half] = _plus(self.research_cost.get(half, 0.0), dollars)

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



def look_up(model: str, clip: dict[str, Any], pace: Pace | None = None, *, checker: str | None = None,
            claims_model: str | None = None, rater: str | None = None,
            first: dict[str, Any] | None = None, research: dict[str, Any] | None = None,
            meter: Meter | None = None) -> dict[str, Any]:
    """One clip, start to finish. "failed" means a service or the model broke, which is never counted as silence.

    `model` finds ties. `claims_model`, `rater` and `checker` (the verifier) are for the other steps, if not `model`. `first` is a saved Stage 1 answer and `research` is the
    `research` of an earlier result. Both are used as they are instead of asking again. Pass a `meter` to still know
    what was spent if this raises."""
    meter, pace = meter or Meter(), pace or Pace(None)
    real_complete, real_search, real_price = llm._complete, web_search.search, monitoring.cost
    real_research = {"tie": option_c._research_with_backup, "claim": claim_context._research}
    small_model = model if checker in (None, NO_VERIFIER) else checker
    real_ties, real_claim, real_rating = option_c.run_option_c, claim_context.run_claim_context, combined.is_direct_tie

    def complete(provider: Any, request: dict[str, Any], label: str, wait_for_quota: bool = True, usage: Any = None) -> dict[str, Any]:
        meter.add(waited=pace.wait())
        tries: list[dict[str, Any]] = []  # Every attempt, because some that fail are charged for.
        try:
            reply = real_complete(provider, with_setup(request, request["model"]), label, wait_for_quota, tries)
            tries[-1:] = [reply.get("usage") or {}]
            meter.add(calls=1)
            return reply
        finally:
            for used in tries:
                meter.pay("cost", used.get("cost") or 0.0)
                meter.add(tokens_in=used.get("prompt_tokens") or 0, tokens_out=used.get("completion_tokens") or 0)
            if usage is not None:
                usage.extend(tries)

    def price(dollars: Any) -> None:
        """Exa's own estimate for one search, which web_search.py reports for Langfuse."""
        meter.pay("search_cost", float(dollars) if monitoring._is_cost(dollars) else None)
        real_price(dollars)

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
            began = time.perf_counter()
            result = function(*args, **kwargs)
            took = time.perf_counter() - began - meter.step_sec.get(f"{half} research", 0.0)
            meter.step_sec[f"{half} check"] = round(took, 2)
            meter.halves[half] = {k: result.get(k) for k in (
                "outcome", "draft", "badge", "takeaway", "verified_urls", "verification_status", "verification_reason")}
            return result
        return run

    def researched(half: str) -> Any:
        def run(*args: Any, **kwargs: Any) -> Any:
            if research is None:
                began = time.perf_counter()
                meter.research_cost[half] = 0.0
                if half == "claim":  # It searches on threads of its own.
                    ask, search_one, *rest = args

                    def search_for_claim(query: str) -> Any:
                        with meter.researching(half):
                            return search_one(query)

                    args = (ask, search_for_claim, *rest)
                with meter.researching(half):
                    found = real_research[half](*args, **kwargs)
                meter.step_sec[f"{half} research"] = round(time.perf_counter() - began, 2)
                meter.research[half] = copy.deepcopy(found)
                return found
            if half not in research:
                raise RuntimeError("This half has no saved research.")
            meter.pay("reused_cost", research.get("cost", {}).get(half))
            return copy.deepcopy(research[half])
        return run

    def rate(*args: Any, **kwargs: Any) -> bool:
        if rater:
            kwargs.update(provider="openrouter", model=rater)
        began = time.perf_counter()
        direct = real_rating(*args, **kwargs)
        meter.step_sec["tie decision"] = round(time.perf_counter() - began, 2)
        meter.tie_strength = "direct" if direct else "background"
        return direct

    started = time.time()
    read = {key: clip[key] for key in ("handle", "caption", "speech")}
    with monitoring.step("chain", "claim check") as step:  # The app's name for it. One step, to save Langfuse units.
        if first is None:
            step.show(input={**read, "instructions": stage1.PROMPT})
            meter.add(waited=pace.wait())
            first = stage1_compare.ask(model, stage1.PROMPT, clip)
            meter.pay("cost", first["cost"])
            meter.add(calls=1, tokens_in=first.get("tokens_in") or 0, tokens_out=first.get("tokens_out") or 0)
            answer_from = model
        else:
            step.show(input=read)  # Without the instructions, which may have changed since.
            meter.pay("reused_cost", first.get("cost") or 0.0)
            first = {**first, "seconds": 0.0}
            answer_from = "saved earlier"
        step.show(output={"look_up": first["said"], **{key: first.get(key) for key in ("why", "claims", "domain", "names")},
                          "answer_from": answer_from})
        step.note(outcome={True: "yes", False: "no", None: "failed"}[first["said"]], reason=first.get("why") or "other")
    result: dict[str, Any] = {"clip": clip["id"], "n": clip["n"], "model": model, "claims_model": claims_model or model, "rater": rater,
                              "verifier": checker or model, "stage1": first["said"],
                              "stage1_why": first.get("why"), "claims": first.get("claims"), "started": started,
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
            claims=first.get("claims") or [],
            mentioned_entities=[n for n in names if isinstance(n, str)][:4] if isinstance(names, list) else [],
            caption=clip["caption"], speech=clip["speech"])
        options = {"research_provider": "openrouter", "research_model": model,
                   "verifier_provider": "openrouter", "verifier_model": small_model}
        with mock.patch.object(llm, "_complete", complete), mock.patch.object(web_search, "search", search), \
                mock.patch.object(monitoring, "cost", price), \
                mock.patch.object(option_c, "_research_with_backup", researched("tie")), \
                mock.patch.object(claim_context, "_research", researched("claim")), \
                mock.patch.object(verifier, "verify_finding", verifier.no_verifier if checker == NO_VERIFIER else verifier.verify_finding), \
                mock.patch.object(option_c, "run_option_c", keep("tie", real_ties)), \
                mock.patch.object(claim_context, "run_claim_context", keep("claim", real_claim)), \
                mock.patch.object(combined, "is_direct_tie", rate), mock.patch.object(time, "sleep", sleep), \
                mock.patch.object(llm, "CHAT_TIMEOUT_SEC", 120.0), \
                mock.patch.object(combined, "SOFT_DEADLINE_SEC", PATIENT_SEC), \
                mock.patch.object(combined, "HARD_DEADLINE_SEC", PATIENT_SEC):
            verdict = combined.run_stage2_combined(
                triage, claim_options={**options, "research_model": claims_model or model}, allow_backup=False, use_cache=False, wait_for_quota=True, **options,
            ).model_dump(mode="json")
        errors = verdict["validation_errors"]
        shown = grade_clips.outcome(verdict)
        if errors and shown == "nothing":
            shown = "failed"
    return {**result, "shown": shown, "lead": lead(verdict), "verdict": verdict, "errors": errors, "halves": meter.halves,
            "research": meter.research, "step_sec": meter.step_sec,
            "tie_strength": meter.tie_strength, "seconds": round(time.time() - started, 1), "waited": round(meter.waited, 1),
            "in_time": in_time(verdict), "cost": meter.cost, "calls": meter.calls, "tokens_in": meter.tokens_in,
            "tokens_out": meter.tokens_out, "searches": meter.searches, "search_retries": meter.search_retries,
            "search_cost": meter.search_cost, "reused_cost": meter.reused_cost, "research_cost": meter.research_cost}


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


def _grades(output: dict[str, Any], expected_output: dict[str, str]) -> dict[str, str]:
    said = {True: "yes", False: "no", None: "failed"}[output["stage1"]]
    grades = {"stage 1": "right" if said == expected_output["look_up"] else "wrong"}
    if expected_output["badge"] in ("yes", "no"):
        got = "failed" if output["shown"] == "failed" else "no" if output["lead"] == "none" else "yes"
        grades["badge or silence"] = ("failed" if got == "failed" else
                                      "right" if got == expected_output["badge"] else "wrong")
    return grades


def is_right(output: dict[str, Any], label: dict[str, str]) -> bool:
    """Did the right kind of badge lead, or rightly none? The same rule as the 66 of 87 in D161."""
    if output["errors"]:  # If one half broke, the other may only look like the answer.
        return False
    if label["badge"] == "no":
        return output["lead"] == "none"
    wanted = next((half for half in ("claim", "tie") if label.get(half) == "yes"), None)
    return output["lead"] == wanted if wanted else output["lead"] != "none"


def summary(rows: list[dict[str, Any]], labels: dict[str, dict[str, str]]) -> dict[str, Any]:
    """How many clips were right and what that cost, over every saved try. A cost that is not fully known is None."""
    rows = [r for r in rows if labels.get(r["clip"], {}).get("badge") in ("yes", "no")]
    latest = {r["clip"]: r for r in rows}
    right = sum(is_right(r, labels[clip]) for clip, r in latest.items())
    models = searches = reused = 0.0
    for r in rows:
        models = _plus(models, r["cost"])
        searches = _plus(searches, r.get("search_cost", None if r["searches"] else 0.0))
    for r in latest.values():  # Once for each clip, however many tries it took.
        reused = _plus(reused, r.get("reused_cost"))
    total = _plus(_plus(models, searches), reused)
    return {"right": right, "of": len(latest), "models": models, "searches": searches, "reused": reused, "total": total,
            "per_right": total / right if total is not None and right else None}


def in_words(found: dict[str, Any]) -> str:
    text = f"{found['right']} of {found['of']} right. "
    if found["total"] is None:
        return text + "Cost per right answer unknown: some results were saved without all their costs."
    parts = f"${found['models']:.2f} models, ${found['searches']:.2f} searches"
    parts += f", ${found['reused']:.2f} reused from earlier runs" if found["reused"] else ""
    each = "no right answers to divide it by" if found["per_right"] is None else f"{100 * found['per_right']:.1f} cents per right answer"
    return text + f"${found['total']:.2f} in total ({parts}), {each}."


def run_scores(found: dict[str, Any]) -> list[Evaluation]:
    """The same totals, for the run's row on Langfuse's Experiments page."""
    if not found["of"]:
        return []
    scores = [Evaluation(name="right answers", value=f"{found['right']} of {found['of']}", data_type="CATEGORICAL")]
    for name, key in (("total cost ($)", "total"), ("cost per right answer ($)", "per_right")):
        if found[key] is not None:
            scores.append(Evaluation(name=name, value=round(found[key], 4), comment=in_words(found)))
    return scores


def read_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def join_drafts(ties: dict[str, Any], claims: dict[str, Any] | None, model: str, claims_model: str) -> dict[str, Any]:
    """Saved research by clip, and what it cost: ties from one run and claims from the same or another one."""
    claims = ties if claims is None else claims
    if {r["model"] for r in ties.values()} != {model}:
        raise ValueError("--drafts must come from the tie researcher in --model")
    if {r.get("claims_model") or r["model"] for r in claims.values()} != {claims_model}:
        raise ValueError("The claims drafts must come from the model in --claims-model")
    joined: dict[str, Any] = {}
    for clip in ties:
        if clip in claims:
            halves = {half: saved[clip] for half, saved in (("tie", ties), ("claim", claims)) if half in saved[clip]["research"]}
            joined[clip] = {half: row["research"][half] for half, row in halves.items()}
            joined[clip]["cost"] = {half: row.get("research_cost", {}).get(half) for half, row in halves.items()}
    return joined


def run(model: str, clips: list[dict[str, Any]], labels: dict[str, dict[str, str]], out: Path, *, client: Langfuse,
        dataset: str, name: str, budget: float, max_searches: int, pace: Pace | None = None, checker: str | None = None,
        claims_model: str | None = None, rater: str | None = None, firsts: dict[str, Any] | None = None, drafts: dict[str, Any] | None = None) -> tuple[float, int]:
    """Look up the clips not already in `out`. Clips where anything failed are tried again. Returns dollars and searches.

    `firsts` and `drafts` hold saved Stage 1 answers and research by clip ID. A clip missing from either is left out."""
    for what, saved_for in (("Stage 1 answer", firsts), ("research", drafts)):
        if saved_for is not None:
            if left_out := [c["n"] for c in clips if c["id"] not in saved_for]:
                print(f"Left out, no saved {what}: {left_out}", flush=True)
            clips = [c for c in clips if c["id"] in saved_for]
    label = f"{model} + {checker}" if checker else model
    label += f", claims: {claims_model}" if claims_model else ""
    label += f", tie decision: {rater}" if rater else ""
    saved = read_rows(out)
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
        meter = Meter()
        try:
            result = await asyncio.to_thread(
                look_up, model, clip, pace, checker=checker, claims_model=claims_model, rater=rater, first=firsts and firsts[clip["id"]],
                research=drafts and drafts[clip["id"]], meter=meter)
        except Exception as exc:  # Langfuse copies error messages, which could quote the clip.
            result = {"clip": clip["id"], "n": clip["n"], "model": model, "verifier": checker or model, "stage1": None, "shown": "failed",
                      "lead": "none", "errors": [type(exc).__name__], "seconds": 0.0, "cost": meter.cost,
                      "searches": meter.searches, "search_cost": meter.search_cost, "reused_cost": meter.reused_cost}
        facts = {k: result.get(k) for k in ("stage1", "shown", "lead", "tie_strength", "in_time", "seconds", "waited",
                                            "cost", "calls", "tokens_in", "tokens_out", "searches", "search_cost", "step_sec")}
        facts["halves"] = {k: v["outcome"] for k, v in (result.get("halves") or {}).items()}
        result["trace"] = client.get_current_trace_id()
        spent, searches = spent + result["cost"], searches + result["searches"]
        with out.open("a") as file:
            file.write(json.dumps(result, ensure_ascii=False) + "\n")
        print(f"{label} clip {clip['n']}: {result['shown']} {result['errors'] or ''} {result['seconds']}s", flush=True)
        stage1_compare.send_grades(client, _grades(facts, item.expected_output))
        return facts

    if todo:
        found = client.run_experiment(name=name, run_name=f"{name} · {label}", data=todo, task=task,
                                      run_evaluators=[lambda **_: run_scores(summary(read_rows(out), labels))],
                                      max_concurrency=1, metadata={"model": label})
        print(found.experiment_url or "", flush=True)
    client.flush()
    return spent, searches


def good_rows(path: Path) -> dict[str, dict[str, Any]]:
    """The latest result for each clip where nothing failed."""
    return {r["clip"]: r for r in read_rows(path) if not r["errors"]}


def freeze_stage1(clips: list[dict[str, Any]], path: Path) -> None:
    """Ask the app's Stage 1 about each clip once and keep the answers, so that every pair starts from the same claims."""
    saved = json.loads(path.read_text()) if path.exists() else {}
    for clip in clips:
        if clip["id"] not in saved:
            answer = stage1_compare.ask(STAGE1_MODEL, stage1.PROMPT, clip)
            if answer["said"] is not None:
                saved[clip["id"]] = answer
                path.write_text(json.dumps(saved, ensure_ascii=False, indent=1))
    print("No answer, run it again:", [c["n"] for c in clips if c["id"] not in saved])
    print("Skipped by Stage 1:", [c["n"] for c in clips if c["id"] in saved and not saved[c["id"]]["said"]])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="The researcher, and the verifier too without --verifier")
    parser.add_argument("--verifier", help=f'The verifier, or "{NO_VERIFIER}" to show every draft')
    parser.add_argument("--claims-model", help="Checks the claims, if not --model")
    parser.add_argument("--rater", help="Decides if a tie matters, if not the verifier")
    parser.add_argument("--claim-drafts", type=Path, help="With --drafts, where to take the claims research from instead")
    parser.add_argument("--stage1", type=Path, help="Saved Stage 1 answers. Without it, --model does Stage 1 as well")
    parser.add_argument("--freeze-stage1", action="store_true", help="Only fill the --stage1 file, with the app's model")
    parser.add_argument("--drafts", type=Path, help="An earlier --out file of the same researcher, to check its drafts again")
    parser.add_argument("--labels", type=Path, help='{"clip id": {"look_up": "yes", "badge": "yes", "no" or "unknown"}}')
    parser.add_argument("--clips", type=Path, required=True, help="[{id, n, handle, caption, speech}]")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--name", default="End to end")
    parser.add_argument("--dataset", default="end-to-end-owner-labels")
    parser.add_argument("--only", type=int, nargs="+", help="Clip numbers")
    parser.add_argument("--budget", type=float, default=0.4, help="Stop once this many dollars are spent.")
    parser.add_argument("--max-searches", type=int, default=250)
    parser.add_argument("--per-minute", type=float, help="Most calls a minute, for a model with a limit. Its times then "
                        "say nothing about speed.")
    args = parser.parse_args()
    clips = [c for c in json.loads(args.clips.read_text()) if not args.only or c["n"] in args.only]
    if args.freeze_stage1:
        if not args.stage1:
            parser.error("--freeze-stage1 needs --stage1")
        return freeze_stage1(clips, args.stage1)
    if not (args.model and args.labels and args.out):
        parser.error("--model, --labels and --out are required")
    if args.verifier and not args.stage1:
        parser.error("--verifier needs --stage1, or each pair would check different claims")
    if args.claim_drafts and not args.drafts:
        parser.error("--claim-drafts needs --drafts")
    drafts = None
    if args.drafts:
        try:
            drafts = join_drafts(good_rows(args.drafts), args.claim_drafts and good_rows(args.claim_drafts),
                                 args.model, args.claims_model or args.model)
        except ValueError as exc:
            parser.error(str(exc))
    client = Langfuse()
    if not client.auth_check() or not monitoring.start():
        raise SystemExit("Langfuse refused the key, so nothing was run.")
    labels = json.loads(args.labels.read_text())
    spent, searches = run(args.model, clips, labels, args.out, client=client,
                          dataset=args.dataset, name=args.name, budget=args.budget, max_searches=args.max_searches,
                          pace=Pace(args.per_minute), checker=args.verifier, claims_model=args.claims_model, rater=args.rater,
                          firsts=json.loads(args.stage1.read_text()) if args.stage1 else None, drafts=drafts)
    print(f"Spent ${spent:.3f} on models and {searches} searches so far.")
    print(in_words(summary(read_rows(args.out), labels)))


if __name__ == "__main__":
    main()
