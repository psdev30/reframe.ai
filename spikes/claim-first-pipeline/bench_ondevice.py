"""Benchmark phone-sized local models as the Stage 1 claim classifier ($0, no API).

Runs quantized GGUF models through llama.cpp with the compact on-device prompt from
docs/on-device-stage1-llm.md. Tune prompts on `dataset.json` only; `dataset_unseen.json`
is the held-out set used for the reported numbers.

Requires `pip install llama-cpp-python pydantic`.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import stage1
from benchmark_stage1 import _score_predictions
from schemas import ReelCaptureInput

HERE = Path(__file__).resolve().parent

SYSTEM_PROMPT = """You classify Instagram Reels for Reframe. Return JSON only.
Rules:
- should_investigate=true ONLY if the creator makes a factual, health, finance, policy or corporate claim, takes a stance, frames news, or recommends a product or brand without disclosing a sponsor.
- should_investigate=false for comedy, skits, memes, sports play-by-play, music, personal vlogs, and posts that already disclose a sponsor, partner or discount code.
- claim_query: at most 10 words, an abstract topic summary (no copied sentences).
- mentioned_entities: up to 4 proper nouns (people, companies, agencies, brands)."""

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "should_investigate": {"type": "boolean"},
        "domain": {
            "type": "string",
            "enum": [
                "health_pharma", "politics_policy", "finance_crypto", "product_promo",
                "corporate_tech", "sports_entertainment", "general_claim", "none",
            ],
        },
        "claim_query": {"type": "string"},
        "mentioned_entities": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
    },
    "required": ["should_investigate", "domain", "claim_query", "mentioned_entities"],
}


_SILENT_RE = re.compile(r'\s*\{\s*"should_investigate"\s*:\s*false')


def build_user_prompt(handle: str, display_name: str, caption: str, speech: str) -> str:
    return f"Handle: @{handle}\nName: {display_name}\nCaption: {caption}\nSpeech: {speech}"


def make_classifier(model_path: str, threads: int):
    from llama_cpp import Llama

    llm = Llama(model_path=model_path, n_ctx=1024, n_threads=threads, verbose=False, seed=0)

    def _classify(handle, display_name, caption_line_1, early_text, provider=None, model=None) -> dict:
        text = ""
        for part in llm.create_chat_completion(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(handle, display_name, caption_line_1, early_text)},
            ],
            response_format={"type": "json_object", "schema": RESPONSE_SCHEMA},
            temperature=0.0,
            max_tokens=128,
            stream=True,
        ):
            text += part["choices"][0]["delta"].get("content") or ""
            if _SILENT_RE.match(text):
                return {"should_investigate": False}  # Most Reels end here; skip the other fields.
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"should_investigate": False}  # Fail closed, as the app must.

    return _classify


def run(model_path: str, dataset: Path, threads: int, cc_window: float = 5.0) -> dict[str, Any]:
    classify = make_classifier(model_path, threads)
    rows = []
    with patch.object(stage1, "_call_llm_stage1", side_effect=classify):
        for item in json.loads(dataset.read_text(encoding="utf-8")):
            reel = ReelCaptureInput(**{k: item[k] for k in ReelCaptureInput.model_fields if k in item})
            rows.append(
                {
                    **item,
                    "bucket": item.get("bucket") or item.get("category", ""),
                    "expected_domain": item.get("expected_domain", ""),
                    "raw_cc_text": " ".join(c.text for c in reel.cc_chunks),
                    "pred": stage1.run_stage1(reel, mode="llm", cc_window_sec=cc_window),
                }
            )
    stats = _score_predictions(rows, "pred")
    lat = [r["pred"].latency_ms for r in rows if r["pred"].trigger_reason in {"claim_detected", "silent_banter"}]
    stats["median_ms"] = round(statistics.median(lat)) if lat else 0
    stats["errors"] = [
        f"{'missed' if r['expected_gate1'] else 'false alarm'}: {r['reel_id']}"
        for r in rows
        if bool(r["expected_gate1"]) != r["pred"].should_investigate
    ]
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("models", nargs="+", help="Paths to GGUF files")
    parser.add_argument("--dataset", type=Path, default=HERE / "dataset_unseen.json")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    for path in args.models:
        t0 = time.perf_counter()
        s = run(path, args.dataset, args.threads)
        print(
            f"{Path(path).stem}: F1={s['f1']:.1%} recall={s['tp']}/{s['tp'] + s['fn']} "
            f"false_alarms={s['fp']}/{s['fp'] + s['tn']} leaks={s['privacy_leaks']} "
            f"median={s['median_ms']}ms total={time.perf_counter() - t0:.0f}s",
            flush=True,
        )
        for err in s["errors"]:
            print(f"    {err}", flush=True)


if __name__ == "__main__":
    main()
