"""Run Claim Context on made-up claims from fictional accounts and count what it gets right.

    python3 claim_context_eval.py --research-provider gemini --verifier-provider gemini

Live calls use the free allowances of the model provider and Exa. OpenRouter is refused here because
it can cost money. When an allowance runs out, the case is repeated after a pause, with its searches
reused, so the times below are for one uninterrupted run. Results resume from the output file.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

import claim_context
import web_search
from schemas import Stage1TriageOutput

HERE = Path(__file__).resolve().parent
CASES = HERE / "datasets" / "claim_context_cases.json"


def to_triage(case: dict[str, Any]) -> Stage1TriageOutput:
    return Stage1TriageOutput(
        should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=3.0,
        handle=case["handle"], display_name=case["handle"], domain=case["domain"],
        claim_query=case["claim_query"], transcript_summary=case["transcript_summary"])


def run_case(case: dict[str, Any], tries: int, pause: float, **options: Any) -> dict[str, Any]:
    searched: dict[str, Any] = {}

    def search(query: str) -> Any:
        if query not in searched:
            searched[query] = web_search.search(query)
        return searched[query]

    row: dict[str, Any] = {}
    for attempt in range(tries):
        start = time.perf_counter()
        try:
            result = claim_context.run_claim_context(to_triage(case), search=search, **options)
            note = result.pop("claim_context")
            row = {**result, "note": note.model_dump() if note else None}
        except Exception as exc:  # noqa: BLE001 - a failed case is recorded and the run goes on.
            row = {"outcome": f"error:{type(exc).__name__}", "error": str(exc)[:300], "note": None}
        row.update(id=case["id"], seconds=round(time.perf_counter() - start, 2), attempts=attempt + 1)
        if not row["outcome"].startswith("error:") and row["outcome"] != "verify_error":
            break
        if attempt + 1 < tries:
            time.sleep(pause)
    return row


def summarize(cases: list[dict[str, Any]], rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    done = [(c, rows[c["id"]]) for c in cases if c["id"] in rows]
    failed = [c["id"] for c, r in done if r["outcome"].startswith("error:") or r["outcome"] == "verify_error"]
    scored = [(c, r) for c, r in done if c["id"] not in failed]
    want = [(c, r) for c, r in scored if c["expect_note"]]
    quiet = [(c, r) for c, r in scored if not c["expect_note"]]
    times = sorted(r["seconds"] for _, r in scored)
    return {
        "scored": len(scored), "failed": failed,
        "notes_shown_when_wanted": f"{sum(bool(r['note']) for _, r in want)}/{len(want)}",
        "notes_shown_when_silence_wanted": f"{sum(bool(r['note']) for _, r in quiet)}/{len(quiet)}",
        "missed": {c["id"]: r["outcome"] for c, r in want if not r["note"]},
        "false_alarms": [c["id"] for c, r in quiet if r["note"]],
        "p50_seconds": round(statistics.median(times), 1) if times else None,
        "slowest_seconds": times[-1] if times else None,
        "over_12_seconds": sum(t > 12 for t in times),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for role in ("research", "verifier"):
        parser.add_argument(f"--{role}-provider", choices=("gemini", "groq"), default="gemini")
        parser.add_argument(f"--{role}-model")
    parser.add_argument("--output", type=Path, default=HERE / ".cache" / "claim_context_eval.json")
    parser.add_argument("--tries", type=int, default=5)
    parser.add_argument("--pause", type=float, default=30.0, help="Seconds to wait after a failure")
    parser.add_argument("--only", nargs="*", help="Case IDs to run again")
    args = parser.parse_args()

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    rows = json.loads(args.output.read_text(encoding="utf-8")) if args.output.exists() else {}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for case in cases:
        if args.only and case["id"] not in args.only or not args.only and case["id"] in rows:
            continue
        rows[case["id"]] = row = run_case(
            case, args.tries, args.pause,
            research_provider=args.research_provider, research_model=args.research_model,
            verifier_provider=args.verifier_provider, verifier_model=args.verifier_model)
        args.output.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"{case['id']:22} {row['outcome']:20} {row['seconds']:6}s  {(row['note'] or {}).get('badge', '')}", flush=True)
    print(json.dumps(summarize(cases, rows), indent=2))


if __name__ == "__main__":
    main()
