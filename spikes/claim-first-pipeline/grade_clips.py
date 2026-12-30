"""Run Reframe itself over the review clips and save exactly what it would show for each one.

    python3 grade_clips.py --stage1 ANSWERS.json [ANSWERS.json ...]      # Stage 1 only, free and offline
    python3 grade_clips.py --stage1 ... --live --research-provider ...   # then the live lookups

ANSWERS.json is a list of clips (id, split, handle, name, caption, speech), each with the Stage 1 `answer`.
The first ones came from Gemma, the old phone model (D106). Lookups use the same code as the app's server. Finished
clips are kept, so a stopped run can be continued. A lookup that failed is never saved as silence.
Results are Reframe's opinion, not the correct answer. The output is private: keep it out of Git.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

import httpx2

import combined
import llm
import option_c
from schemas import Stage1TriageOutput

HERE = Path(__file__).resolve().parent
CORE = HERE.parents[1] / "mvp/android/src/com/reframe/app/core"


def replay_stage1(rows: list[dict[str, Any]]) -> list[Stage1TriageOutput]:
    """The app's own Java turns saved Stage 1 answers into what would reach a lookup."""
    lines = "\n".join(json.dumps({**{k: r[k] for k in ("handle", "name", "caption", "speech")},
                                  "answer": json.dumps(r["answer"])}) for r in rows)
    with tempfile.TemporaryDirectory() as build:
        subprocess.run(["javac", "-encoding", "UTF-8", "-d", build, *map(str, sorted(CORE.glob("*.java"))),
                        str(HERE / "Stage1Replay.java")], check=True)
        out = subprocess.run(["java", "-Dfile.encoding=UTF-8", "-cp", build, "Stage1Replay"], input=lines,
                             capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return [Stage1TriageOutput.model_validate_json(line) for line in out.splitlines()]


def outcome(verdict: dict[str, Any]) -> str:
    """What a viewer would see."""
    tie, claim = verdict["level"] > 0, verdict["claim_context"] is not None
    return "both" if tie and claim else "tie" if tie else "claim" if claim else "nothing"


def grade(rows: list[dict[str, Any]], triages: list[Stage1TriageOutput], done: dict[str, Any],
          look_up: Callable[[Stage1TriageOutput], Any] | None, save: Callable[[], None],
          may_continue: Callable[[], bool] = lambda: True, max_failures: int = 3) -> dict[str, Any]:
    """Fill `done` by clip ID. Stops after several failures in a row, such as a used-up allowance."""
    failures = 0
    for row, triage in zip(rows, triages):
        if row["id"] in done:
            continue
        entry = {"split": row["split"], "stage1": triage.model_dump(mode="json")}
        if not triage.should_investigate:
            done[row["id"]] = {**entry, "outcome": "skipped", "verdict": None}
            save()
            continue
        if look_up is None:
            continue
        if failures >= max_failures or not may_continue():
            break
        start = time.perf_counter()
        verdict = look_up(triage).model_dump(mode="json")
        if verdict["validation_errors"]:  # One half may be missing, so this is not Reframe's opinion yet.
            failures += 1
            print(f"{row['id']}: not saved, {', '.join(verdict['validation_errors'])}", flush=True)
            continue
        failures = 0
        done[row["id"]] = {**entry, "outcome": outcome(verdict), "verdict": verdict,
                           "seconds": round(time.perf_counter() - start, 1)}
        save()
        print(f"{row['id']}: {done[row['id']]['outcome']}", flush=True)
    return done


def openrouter_spend() -> float:
    """Dollars this key has spent so far."""
    response = httpx2.get(
        "https://openrouter.ai/api/v1/key",
        headers={"Authorization": f"Bearer {llm.provider_key('openrouter')}"},
        timeout=15,
    )
    return float(response.raise_for_status().json()["data"]["usage"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stage1", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, default=HERE / ".cache/reframe_run.json")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--only", nargs="+", help="Clip IDs")
    parser.add_argument("--max-dollars", type=float, help="Required with OpenRouter. Stop once this run has spent it")
    parser.add_argument("--patient", action="store_true", help="For slow free models: wait instead of giving up "
                        "when a viewer would have moved on. The answers then say nothing about speed")
    option_c.add_role_arguments(parser, default_provider="gemini")
    args = parser.parse_args()
    paid = args.live and "openrouter" in (args.research_provider, args.verifier_provider)
    if paid and args.max_dollars is None:
        parser.error("OpenRouter costs money: set --max-dollars to the approved amount.")

    if args.patient:
        llm.CHAT_TIMEOUT_SEC = 120.0
        combined.SOFT_DEADLINE_SEC = combined.HARD_DEADLINE_SEC = 900.0

    rows = [row for path in args.stage1 for row in json.loads(path.read_text(encoding="utf-8"))]
    rows = [r for r in rows if not args.only or r["id"] in args.only]
    done = json.loads(args.output.read_text(encoding="utf-8")) if args.output.exists() else {}
    options = {k: getattr(args, k) for k in ("research_provider", "research_model", "verifier_provider", "verifier_model")}

    def look_up(triage: Stage1TriageOutput) -> Any:
        return combined.run_stage2_combined(triage, claim_options=options, allow_backup=False, use_cache=False,
                                            wait_for_quota=args.patient, **options)

    def save() -> None:
        args.output.parent.mkdir(exist_ok=True)
        args.output.write_text(json.dumps(done, indent=1, ensure_ascii=False), encoding="utf-8")

    before = openrouter_spend() if paid else 0.0
    grade(rows, replay_stage1(rows), done, look_up if args.live else None, save,
          (lambda: openrouter_spend() - before < args.max_dollars) if paid else lambda: True)
    counts: dict[str, int] = {}
    for row in rows:
        result = done.get(row["id"], {}).get("outcome", "not looked up yet")
        counts[result] = counts.get(result, 0) + 1
    print(json.dumps(counts))
    if paid:
        print(f"Spent ${openrouter_spend() - before:.2f}")


if __name__ == "__main__":
    main()
