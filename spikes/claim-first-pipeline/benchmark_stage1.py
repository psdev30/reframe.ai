"""Head-to-head Stage 1 benchmark: regex heuristic vs. LLM (Groq gpt-oss-20b).

Runs both classifiers on the held-out `dataset_unseen.json` (zero overlap with
`dataset.json` and regex keyword lists) and writes a Markdown report comparing
Gate 1 Accuracy, Precision, Recall, F1, per-bucket rates, privacy overlap, and
unthrottled latency.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

PIPELINE_DIR = Path(__file__).resolve().parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from llm import LLMProvider, default_model_for
from schemas import ReelCaptureInput, Stage1TriageOutput
from stage1 import run_stage1


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def _has_verbatim_overlap(query: str, source_text: str, n: int = 5) -> bool:
    q_words = [w.lower().strip(".,!?;:\"'()") for w in query.split() if w.strip()]
    s_words = [w.lower().strip(".,!?;:\"'()") for w in source_text.split() if w.strip()]
    if len(q_words) < n or len(s_words) < n:
        return False
    s_ngrams = {tuple(s_words[i : i + n]) for i in range(len(s_words) - n + 1)}
    return any(tuple(q_words[i : i + n]) in s_ngrams for i in range(len(q_words) - n + 1))


def _score_predictions(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    tp = fp = tn = fn = 0
    privacy_leaks = 0
    domain_matches = 0
    domain_total = 0
    query_len_ok = 0
    latencies: list[float] = []
    buckets: dict[str, dict[str, int]] = {}

    for row in rows:
        exp = bool(row["expected_gate1"])
        pred: Stage1TriageOutput = row[key]
        got = bool(pred.should_investigate)
        bucket = row["bucket"]
        b = buckets.setdefault(bucket, {"total": 0, "correct": 0, "fp": 0, "fn": 0})
        b["total"] += 1
        if got == exp:
            b["correct"] += 1
        if exp and got:
            tp += 1
            domain_total += 1
            if pred.domain == row["expected_domain"]:
                domain_matches += 1
        elif (not exp) and got:
            fp += 1
            b["fp"] += 1
        elif (not exp) and (not got):
            tn += 1
        else:
            fn += 1
            b["fn"] += 1

        if _has_verbatim_overlap(pred.claim_query, row["raw_cc_text"], n=5):
            privacy_leaks += 1
        if len(pred.claim_query.split()) <= 15:
            query_len_ok += 1
        if pred.trigger_reason in {"claim_detected", "silent_banter"}:
            latencies.append(pred.latency_ms)

    total = len(rows)
    acc = (tp + tn) / total if total else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    neg_total = fp + tn
    fpr = fp / neg_total if neg_total else 0.0
    # Unthrottled latencies exclude extreme rate-limit retry sleeps (>3s).
    clean_lat = [ms for ms in latencies if ms <= 3000.0] or latencies
    return {
        "total": total,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "accuracy": acc,
        "precision": prec,
        "recall": rec,
        "f1": f1,
        "fpr": fpr,
        "domain_match_rate": (domain_matches / domain_total) if domain_total else 0.0,
        "domain_matches": domain_matches,
        "domain_total": domain_total,
        "privacy_leaks": privacy_leaks,
        "query_len_ok": query_len_ok,
        "lat_p50": _percentile(clean_lat, 50),
        "lat_p95": _percentile(clean_lat, 95),
        "raw_lat_p95": _percentile(latencies, 95),
        "lat_mean": round(statistics.mean(clean_lat), 2) if clean_lat else 0.0,
        "llm_calls": len(latencies),
        "rate_limited_count": sum(1 for ms in latencies if ms > 3000.0),
        "buckets": buckets,
    }


def _render_report(
    rows: list[dict[str, Any]],
    heur_stats: dict[str, Any],
    llm_stats: dict[str, Any],
    llm_provider: str,
    llm_model: str,
    cc_window: float,
) -> str:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines: list[str] = [
        f"# Subthread #8 — Stage 1 Unseen-Reel Benchmark (Regex vs. `{llm_model}`)",
        "",
        f"**Run date:** {now}  ",
        f"**Dataset:** `dataset_unseen.json` ({len(rows)} held-out Reels, zero overlap with `dataset.json` or regex word lists)  ",
        f"**LLM provider:** `{llm_provider}` (`{llm_model}`, `cc_window={cc_window:.1f}s`)",
        "",
        "## Headline Comparison",
        "",
        "| Metric | Regex Heuristic | LLM (`" + llm_model + "`) |",
        "|---|---:|---:|",
        f"| Gate 1 Accuracy | {heur_stats['accuracy']:.1%} ({heur_stats['tp']+heur_stats['tn']}/{heur_stats['total']}) | {llm_stats['accuracy']:.1%} ({llm_stats['tp']+llm_stats['tn']}/{llm_stats['total']}) |",
        f"| Precision | {heur_stats['precision']:.1%} (TP={heur_stats['tp']}, FP={heur_stats['fp']}) | {llm_stats['precision']:.1%} (TP={llm_stats['tp']}, FP={llm_stats['fp']}) |",
        f"| Recall | {heur_stats['recall']:.1%} (TP={heur_stats['tp']}, FN={heur_stats['fn']}) | {llm_stats['recall']:.1%} (TP={llm_stats['tp']}, FN={llm_stats['fn']}) |",
        f"| **F1 Score** | **{heur_stats['f1']:.1%}** | **{llm_stats['f1']:.1%}** |",
        f"| Negative FPR (Disclosed + Adversarial) | {heur_stats['fpr']:.1%} ({heur_stats['fp']}/{heur_stats['fp']+heur_stats['tn']}) | {llm_stats['fpr']:.1%} ({llm_stats['fp']}/{llm_stats['fp']+llm_stats['tn']}) |",
        f"| Domain Exact Match (on TPs) | {heur_stats['domain_match_rate']:.1%} ({heur_stats['domain_matches']}/{heur_stats['domain_total']}) | {llm_stats['domain_match_rate']:.1%} ({llm_stats['domain_matches']}/{llm_stats['domain_total']}) |",
        f"| Privacy Leaks (≥5-word raw CC overlap) | {heur_stats['privacy_leaks']} | {llm_stats['privacy_leaks']} |",
        f"| `claim_query` ≤ 15 words | {heur_stats['query_len_ok']}/{heur_stats['total']} | {llm_stats['query_len_ok']}/{llm_stats['total']} |",
        f"| Unthrottled Latency (p50 / p95 ms) | {heur_stats['lat_p50']} / {heur_stats['lat_p95']} ms | {llm_stats['lat_p50']} / {llm_stats['lat_p95']} ms |",
        f"| Rate-limit (>3s) Sleeps / LLM Calls | 0 / 0 | {llm_stats['rate_limited_count']} / {llm_stats['llm_calls']} |",
        "",
        "## Per-Bucket Accuracy",
        "",
        "| Bucket | Regex Correct | LLM Correct | Regex FP/FN | LLM FP/FN |",
        "|---|---:|---:|---:|---:|",
    ]
    for bucket in heur_stats["buckets"]:
        hb = heur_stats["buckets"][bucket]
        lb = llm_stats["buckets"][bucket]
        lines.append(
            f"| `{bucket}` | {hb['correct']}/{hb['total']} | {lb['correct']}/{lb['total']} "
            f"| {hb['fp']}/{hb['fn']} | {lb['fp']}/{lb['fn']} |"
        )

    lines.extend([
        "",
        "## Disagreements & Errors",
        "",
        "| Reel ID | Bucket | Exp | Regex | LLM | LLM Domain / Query |",
        "|---|---|---|---|---|---|",
    ])
    for row in rows:
        exp = bool(row["expected_gate1"])
        h: Stage1TriageOutput = row["heuristic"]
        l: Stage1TriageOutput = row["llm"]
        if h.should_investigate != exp or l.should_investigate != exp or h.should_investigate != l.should_investigate:
            h_lbl = f"{'T' if h.should_investigate else 'F'} (`{h.trigger_reason}`)"
            l_lbl = f"{'T' if l.should_investigate else 'F'} (`{l.trigger_reason}`)"
            q = f"`{l.domain}` — {l.claim_query}" if l.should_investigate else "*(silent)*"
            lines.append(f"| `{row['reel_id']}` | `{row['bucket']}` | {'T' if exp else 'F'} | {h_lbl} | {l_lbl} | {q} |")

    lines.extend([
        "",
        "## Full Results Table",
        "",
        "| Reel ID | Handle | Bucket | Exp | Regex | LLM | LLM ms | LLM Query |",
        "|---|---|---|---|---|---|---:|---|",
    ])
    for row in rows:
        h = row["heuristic"]
        l = row["llm"]
        exp = "T" if row["expected_gate1"] else "F"
        hs = "T" if h.should_investigate else "F"
        ls = "T" if l.should_investigate else "F"
        q = l.claim_query.replace("|", "/") if l.should_investigate else "*(silent)*"
        lines.append(
            f"| `{row['reel_id']}` | `@{row['handle']}` | `{row['bucket']}` | {exp} | {hs} | {ls} | {l.latency_ms:.0f} | {q} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark Stage 1 regex heuristic vs LLM on unseen Reels.")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=PIPELINE_DIR / "dataset_unseen.json",
    )
    parser.add_argument(
        "--llm-provider",
        choices=("groq", "gemini"),
        default="groq",
    )
    parser.add_argument("--model", default=None)
    parser.add_argument("--cc-window", type=float, default=5.0)
    parser.add_argument(
        "--sleep-sec",
        type=float,
        default=0.8,
        help="Small pause between live LLM calls to stay inside free-tier TPM.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=PIPELINE_DIR / "results-stage1-unseen.md",
    )
    args = parser.parse_args()

    provider: LLMProvider = args.llm_provider
    model = args.model or default_model_for(provider, "stage1")
    raw_items = json.loads(args.dataset.read_text(encoding="utf-8"))

    rows: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_items):
        reel = ReelCaptureInput.model_validate(item)
        raw_cc_text = " ".join(c.text for c in reel.cc_chunks if c.t_sec <= args.cc_window)
        heur = run_stage1(reel, mode="heuristic", cc_window_sec=args.cc_window)
        llm_res = run_stage1(
            reel,
            mode="llm",
            cc_window_sec=args.cc_window,
            llm_provider=provider,
            model=model,
        )
        rows.append(
            {
                "reel_id": reel.reel_id,
                "handle": reel.handle,
                "bucket": item["bucket"],
                "expected_gate1": bool(item["expected_gate1"]),
                "expected_domain": item["expected_domain"],
                "raw_cc_text": raw_cc_text,
                "heuristic": heur,
                "llm": llm_res,
            }
        )
        h_tag = "T" if heur.should_investigate else "F"
        l_tag = "T" if llm_res.should_investigate else "F"
        e_tag = "T" if item["expected_gate1"] else "F"
        print(
            f"[{idx+1:02d}/{len(raw_items)}] {reel.reel_id}: exp={e_tag} heur={h_tag} llm={l_tag} ({llm_res.latency_ms:.0f}ms)",
            flush=True,
        )
        if llm_res.trigger_reason in {"claim_detected", "silent_banter"} and idx < len(raw_items) - 1:
            time.sleep(args.sleep_sec)

    heur_stats = _score_predictions(rows, "heuristic")
    llm_stats = _score_predictions(rows, "llm")
    report = _render_report(rows, heur_stats, llm_stats, provider, model, args.cc_window)
    args.out.write_text(report, encoding="utf-8")

    print(
        f"Regex F1={heur_stats['f1']:.1%} (Acc={heur_stats['accuracy']:.1%}, P={heur_stats['precision']:.1%}, R={heur_stats['recall']:.1%}, FPR={heur_stats['fpr']:.1%})"
    )
    print(
        f"LLM   F1={llm_stats['f1']:.1%} (Acc={llm_stats['accuracy']:.1%}, P={llm_stats['precision']:.1%}, R={llm_stats['recall']:.1%}, FPR={llm_stats['fpr']:.1%}, leaks={llm_stats['privacy_leaks']}, p50={llm_stats['lat_p50']}ms)"
    )
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
