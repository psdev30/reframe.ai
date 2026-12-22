"""CLI evaluation harness for Reframe's Claim-First Two-Stage Pipeline."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from llm import default_model_for
from schemas import ReelCaptureInput
from stage1 import run_stage1
from stage2 import run_stage2_with_meta


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 1)


def _format_markdown_report(
    mode: str,
    search_provider: str,
    cc_window: float,
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
    llm_label: str = "",
    use_cache: bool = True,
) -> str:
    lines = [
        f"# Claim-First Pipeline Eval Results (`--mode {mode}`, `--search-provider {search_provider}`, `cc_window={cc_window:.1f}s`)",
        "",
        f"**Run date:** {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}  ",
        f"**LLM:** {llm_label or ('offline (deterministic)' if mode == 'offline' else 'live')}  ",
        f"**Cache:** {'enabled' if use_cache else 'disabled (cold)'}  ",
        f"**Cases evaluated:** {summary['total_cases']}",
        "",
        "## Headline Metrics",
        "",
        "| Metric | Result |",
        "|---|---|",
        f"| Gate 1 Accuracy | {summary['g1_acc']:.1f}% ({summary['g1_correct']}/{summary['total_cases']}) |",
        f"| Gate 1 Precision | {summary['g1_prec']:.1f}% (TP={summary['tp']}, FP={summary['fp']}) |",
        f"| Gate 1 Recall | {summary['g1_rec']:.1f}% (TP={summary['tp']}, FN={summary['fn']}) |",
        f"| Gate 2 / Silence Accuracy (expected L0) | {summary['silence_acc']:.1f}% ({summary['silence_ok']}/{summary['silence_total']}) |",
        f"| Known Ties Surfaced (expected ≥L1) | {summary['tie_acc']:.1f}% ({summary['tie_ok']}/{summary['tie_total']}; {summary['tie_missed_source_error']} missed with a source error) |",
        f"| Expected Level Match (cases with a known answer) | {summary['level_acc']:.1f}% ({summary['level_ok']}/{summary['level_total']}) |",
        f"| Not Scored on Level (no known answer) | {summary['level_unscored']} |",
        f"| Wording Validator Pass Rate | {summary['validator_pass']:.1f}% ({summary['validator_ok']}/{summary['total_cases']}, violations={summary['total_violations']}) |",
        f"| Privacy Boundary (no raw CC leak) | {summary['privacy_ok']}/{summary['total_cases']} |",
        f"| Gossip Items Filtered Pre-LLM | {summary['filtered_gossip_total']} |",
        f"| Estimated Stage 2 Network Call Rate (non-Stage-0 per 100 Reels) | {summary['stage2_call_rate_per_100']:.1f} / 100 |",
        f"| `stage1_ms` (p50 / p95) | {summary['stage1_p50']} ms / {summary['stage1_p95']} ms |",
        f"| `registries_ms` (Stage 2 network cases, p50 / p95) | {summary['reg_p50']} ms / {summary['reg_p95']} ms |",
        f"| `web_search_ms` (Stage 2 network cases, p50 / p95) | {summary['search_p50']} ms / {summary['search_p95']} ms |",
        f"| `synth_ms` (Stage 2 network cases, p50 / p95) | {summary['synth_p50']} ms / {summary['synth_p95']} ms |",
        f"| `first_signal_ms` (Stage 2 network cases, p50 / p95) | {summary['first_p50']} ms / {summary['first_p95']} ms |",
        f"| `total_ms` (all cases, p50 / p95) | {summary['total_p50']} ms / {summary['total_p95']} ms |",
        "",
        "## Per-Source Status Counts",
        "",
        "| Source | hit | miss | skipped | ambiguous_skipped | rate_limited | error |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for src, counts in summary["source_counts"].items():
        lines.append(
            f"| `{src}` | {counts.get('hit', 0)} | {counts.get('miss', 0)} | "
            f"{counts.get('skipped', 0)} | {counts.get('ambiguous_skipped', 0)} | "
            f"{counts.get('rate_limited', 0)} | {counts.get('error', 0)} |"
        )

    lines.extend(
        [
            "",
            "## Per-Reel Results",
            "",
            "| Reel ID | Handle | G1 (exp/got) | Trigger | Level (exp/got) | Badge | Sources | Total ms | Validator |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
    )
    for r in rows:
        reg_compact = ", ".join(f"{k}:{v}" for k, v in r["source_statuses"].items() if v != "skipped") or "—"
        badge = f"`{r['badge']}`" if r["badge"] else "*(silent)*"
        val_str = "OK" if not r["validation_errors"] else "; ".join(r["validation_errors"])
        exp_band = f"L{r['exp_min']}–L{r['exp_max']}" if r["exp_min"] != r["exp_max"] else f"L{r['exp_min']}"
        if not _has_known_level(r["exp_min"], r["exp_max"]):
            exp_band = "unscored"
        lines.append(
            f"| `{r['reel_id']}` | `@{r['handle']}` | {'T' if r['exp_g1'] else 'F'}/{'T' if r['got_g1'] else 'F'} | "
            f"`{r['trigger_reason']}` | {exp_band}/L{r['level']} | {badge} | {reg_compact} | {r['total_ms']:.0f} | {val_str} |"
        )

    notable = [r for r in rows if r["level"] > 0 or r["exp_g1"] != r["got_g1"] or r["validation_errors"]]
    if notable:
        lines.extend(["", "## Findings & Receipts", ""])
        for r in notable:
            badge_str = f"`{r['badge']}`" if r["badge"] else "*(silent)*"
            lines.append(f"- **`{r['reel_id']}` (`@{r['handle']}` · L{r['level']} · {badge_str} · `stage1={r['stage1_ms']:.0f}ms` / `total={r['total_ms']:.0f}ms`):**")
            if r["claim_query"]:
                lines.append(f"  - *Claim query:* `{r['claim_query']}`")
            if r["takeaway"]:
                lines.append(f"  - *Takeaway:* {r['takeaway']}")
            if r["validation_errors"]:
                lines.append(f"  - *Validator errors:* `{'; '.join(r['validation_errors'])}`")
            for rcpt in r["receipts"]:
                lines.append(f"  - *Receipt:* [{rcpt['title']}]({rcpt['url']}) ({rcpt['date']})")

    return "\n".join(lines) + "\n"


def _has_known_level(exp_min: int, exp_max: int) -> bool:
    """A band from silence up to a finding accepts any plausible result, so it proves nothing."""
    return exp_max == 0 or exp_min > 0


def _has_cc_leak(cc_texts: list[str], serialized_triage: str) -> bool:
    low_triage = serialized_triage.lower()
    for text in cc_texts:
        words = [w.lower().strip(".,!?;:\"'()") for w in text.split() if len(w) > 1]
        for i in range(max(0, len(words) - 4)):
            phrase = " ".join(words[i : i + 5])
            if phrase and phrase in low_triage:
                return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Reframe Claim-First Two-Stage Pipeline.")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--llm-provider", choices=["groq", "gemini"], default="groq")
    parser.add_argument("--stage1-mode", choices=["heuristic", "llm", "groq", "gemini"], default=None)
    parser.add_argument("--stage1-model", type=str, default=None)
    parser.add_argument("--stage2-model", type=str, default=None)
    parser.add_argument(
        "--search-provider",
        choices=["free", "serper", "perplexity", "exa", "none"],
        default="free",
    )
    parser.add_argument("--cc-window", type=float, default=5.0)
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--dataset", type=str, default=str(HERE / "dataset.json"))
    parser.add_argument("--out", type=str, default=None)
    args = parser.parse_args()

    stage1_mode = args.stage1_mode or ("llm" if args.mode == "live" else "heuristic")
    stage1_model = args.stage1_model or default_model_for(args.llm_provider, "stage1")
    stage2_model = args.stage2_model or default_model_for(args.llm_provider, "stage2")
    raw_items = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    if args.limit > 0:
        raw_items = raw_items[: args.limit]

    rows: list[dict[str, Any]] = []
    tp = fp = tn = fn = 0
    silence_ok = silence_total = 0
    level_ok = level_total = 0
    tie_ok = tie_total = tie_missed_source_error = 0
    validator_ok = total_violations = 0
    privacy_ok = 0
    filtered_gossip_total = 0
    stage2_network_calls = 0

    stage1_latencies: list[float] = []
    reg_latencies: list[float] = []
    search_latencies: list[float] = []
    synth_latencies: list[float] = []
    first_latencies: list[float] = []
    total_latencies: list[float] = []

    source_names = ["wikidata", "cms_open_payments", "senate_lda", "openfec", "fara", "web_search"]
    source_counts: dict[str, dict[str, int]] = {s: {} for s in source_names}

    print(
        f"Running {len(raw_items)} Reels | mode={args.mode} | llm={args.llm_provider} "
        f"| stage1={stage1_mode} ({stage1_model}) | stage2={stage2_model} "
        f"| search={args.search_provider} | cc_window={args.cc_window:.1f}s | cache={not args.no_cache}"
    )
    for item in raw_items:
        reel = ReelCaptureInput(**{k: item[k] for k in ReelCaptureInput.model_fields if k in item})
        triage = run_stage1(
            reel,
            mode=stage1_mode,
            cc_window_sec=args.cc_window,
            llm_provider=args.llm_provider,
            model=stage1_model,
        )
        verdict, meta = run_stage2_with_meta(
            triage,
            mode=args.mode,
            use_cache=not args.no_cache,
            search_provider=args.search_provider,
            llm_provider=args.llm_provider,
            stage2_model=stage2_model,
        )

        exp_g1 = bool(item["expected_gate1"])
        got_g1 = bool(triage.should_investigate)
        if exp_g1 and got_g1:
            tp += 1
        elif (not exp_g1) and got_g1:
            fp += 1
        elif (not exp_g1) and (not got_g1):
            tn += 1
        else:
            fn += 1

        # The server downgrades any verdict that fails validation to L0, so score what users see.
        shown_level = 0 if verdict.validation_errors else verdict.level
        exp_min = int(item["expected_level_min"])
        exp_max = int(item["expected_level_max"])
        if exp_max == 0:
            silence_total += 1
            if shown_level == 0:
                silence_ok += 1
        if _has_known_level(exp_min, exp_max):
            level_total += 1
            if exp_min <= shown_level <= exp_max:
                level_ok += 1

        if not verdict.validation_errors:
            validator_ok += 1
        total_violations += len(verdict.validation_errors)

        leaked = _has_cc_leak([c.text for c in reel.cc_chunks], triage.model_dump_json())
        if not leaked:
            privacy_ok += 1

        filtered_gossip_total += int(meta.get("filtered_gossip_count", 0))

        stage1_latencies.append(triage.latency_ms)
        total_latencies.append(verdict.timing_ms.get("total_ms", 0.0))
        if got_g1 and triage.trigger_reason not in {"ig_ad", "in_post_disclosure"}:
            stage2_network_calls += 1
            reg_latencies.append(verdict.timing_ms.get("registries_ms", 0.0))
            search_latencies.append(verdict.timing_ms.get("web_search_ms", 0.0))
            synth_latencies.append(verdict.timing_ms.get("synth_ms", 0.0))
            first_latencies.append(verdict.timing_ms.get("first_signal_ms", 0.0))

        src_statuses: dict[str, str] = {}
        for s_name in ["wikidata", "cms_open_payments", "senate_lda", "openfec", "fara"]:
            st = (meta.get("sources", {}).get(s_name) or {}).get("status", "skipped")
            src_statuses[s_name] = st
            source_counts[s_name][st] = source_counts[s_name].get(st, 0) + 1
        wst = str(meta.get("web_search_status", "skipped"))
        src_statuses["web_search"] = wst
        source_counts["web_search"][wst] = source_counts["web_search"].get(wst, 0) + 1

        if exp_min > 0:
            tie_total += 1
            if shown_level > 0:
                tie_ok += 1
            elif "error" in src_statuses.values():
                tie_missed_source_error += 1

        rows.append(
            {
                "reel_id": reel.reel_id,
                "handle": triage.handle,
                "exp_g1": exp_g1,
                "got_g1": got_g1,
                "trigger_reason": triage.trigger_reason,
                "claim_query": triage.claim_query,
                "exp_min": exp_min,
                "exp_max": exp_max,
                "level": verdict.level,
                "badge": verdict.badge,
                "takeaway": verdict.takeaway,
                "receipts": [rc.model_dump() for rc in verdict.receipts],
                "source_statuses": src_statuses,
                "stage1_ms": triage.latency_ms,
                "total_ms": verdict.timing_ms.get("total_ms", 0.0),
                "validation_errors": verdict.validation_errors,
            }
        )
        print(
            f"  [{reel.reel_id:<30}] G1={int(exp_g1)}/{int(got_g1)} ({triage.trigger_reason:<18}) "
            f"L{verdict.level} {verdict.badge or '-':<18} ws={wst:<4}({meta.get('web_search_results_count', 0)}) "
            f"s1={triage.latency_ms:5.0f}ms tot={verdict.timing_ms.get('total_ms', 0.0):6.0f}ms "
            f"val={'OK' if not verdict.validation_errors else verdict.validation_errors}"
        )

    n = len(rows)
    summary = {
        "total_cases": n,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "g1_correct": tp + tn,
        "g1_acc": (100.0 * (tp + tn) / n) if n else 0.0,
        "g1_prec": (100.0 * tp / (tp + fp)) if (tp + fp) else 0.0,
        "g1_rec": (100.0 * tp / (tp + fn)) if (tp + fn) else 0.0,
        "silence_ok": silence_ok,
        "silence_total": silence_total,
        "silence_acc": (100.0 * silence_ok / silence_total) if silence_total else 0.0,
        "level_ok": level_ok,
        "level_total": level_total,
        "level_unscored": n - level_total,
        "level_acc": (100.0 * level_ok / level_total) if level_total else 0.0,
        "tie_ok": tie_ok,
        "tie_total": tie_total,
        "tie_missed_source_error": tie_missed_source_error,
        "tie_acc": (100.0 * tie_ok / tie_total) if tie_total else 0.0,
        "validator_ok": validator_ok,
        "validator_pass": (100.0 * validator_ok / n) if n else 0.0,
        "total_violations": total_violations,
        "privacy_ok": privacy_ok,
        "filtered_gossip_total": filtered_gossip_total,
        "stage2_call_rate_per_100": (100.0 * stage2_network_calls / n) if n else 0.0,
        "stage1_p50": round(statistics.median(stage1_latencies), 2) if stage1_latencies else 0.0,
        "stage1_p95": _percentile(stage1_latencies, 95),
        "reg_p50": _percentile(reg_latencies, 50),
        "reg_p95": _percentile(reg_latencies, 95),
        "search_p50": _percentile(search_latencies, 50),
        "search_p95": _percentile(search_latencies, 95),
        "synth_p50": _percentile(synth_latencies, 50),
        "synth_p95": _percentile(synth_latencies, 95),
        "first_p50": _percentile(first_latencies, 50),
        "first_p95": _percentile(first_latencies, 95),
        "total_p50": _percentile(total_latencies, 50),
        "total_p95": _percentile(total_latencies, 95),
        "source_counts": source_counts,
    }

    llm_label = (
        f"{args.llm_provider} (stage1={stage1_model}, stage2={stage2_model})"
        if args.mode == "live"
        else "offline (deterministic)"
    )
    report = _format_markdown_report(
        args.mode,
        args.search_provider,
        args.cc_window,
        rows,
        summary,
        llm_label=llm_label,
        use_cache=not args.no_cache,
    )
    out_path = Path(args.out) if args.out else (HERE / f"results-{args.mode}.md")
    out_path.write_text(report, encoding="utf-8")

    print("\n=== SCOREBOARD ===")
    print(f"Gate 1:     {summary['g1_acc']:.1f}% acc | {summary['g1_prec']:.1f}% prec | {summary['g1_rec']:.1f}% rec")
    print(f"Silence:    {summary['silence_ok']}/{summary['silence_total']} ({summary['silence_acc']:.1f}%)")
    print(f"Known ties: {tie_ok}/{tie_total} ({summary['tie_acc']:.1f}%, {tie_missed_source_error} missed with a source error)")
    print(f"Level:      {level_ok}/{level_total} ({summary['level_acc']:.1f}%, {n - level_total} cases unscored)")
    print(f"Validator:  {summary['validator_ok']}/{n} ({summary['validator_pass']:.1f}%, {total_violations} violations)")
    print(f"Privacy:    {privacy_ok}/{n} clean | Gossip stripped pre-LLM: {filtered_gossip_total}")
    print(
        f"Latency:    stage1 p50={summary['stage1_p50']}ms | reg p50/p95={summary['reg_p50']}/{summary['reg_p95']}ms "
        f"| search p50/p95={summary['search_p50']}/{summary['search_p95']}ms | synth p50/p95={summary['synth_p50']}/{summary['synth_p95']}ms "
        f"| total p50/p95={summary['total_p50']}/{summary['total_p95']}ms"
    )
    print(f"Stage 2 network call rate: {summary['stage2_call_rate_per_100']:.1f} / 100 Reels")
    print(f"Report written to: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
