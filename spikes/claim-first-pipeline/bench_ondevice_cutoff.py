"""Score each Reel with P(should_investigate=true) and tune the yes/no cutoff.

A small model can rank Reels well yet answer "yes" too often or too rarely. This reads the
probability of the single deciding token, picks the cutoff on `dataset.json`, and reports
`dataset_unseen.json` with that cutoff. Stage 0 cases (ads, disclosures, no text) are fixed.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import time
from pathlib import Path
from unittest.mock import patch

import stage1
from bench_ondevice import HERE, SYSTEM_PROMPT, build_user_prompt
from schemas import ReelCaptureInput


def make_scorer(model_path: str, threads: int):
    from jinja2.sandbox import ImmutableSandboxedEnvironment
    from llama_cpp import Llama

    llm = Llama(model_path=model_path, n_ctx=1024, n_threads=threads, verbose=False)
    env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
    env.globals["raise_exception"] = lambda msg: (_ for _ in ()).throw(ValueError(msg))
    env.globals["strftime_now"] = time.strftime
    chat_template = re.sub(r"\{%-?\s*(end)?generation\s*-?%\}", "", llm.metadata["tokenizer.chat_template"])
    template = env.from_string(chat_template)  # {% generation %} only marks training spans.
    bos = llm.detokenize([llm.token_bos()], special=True).decode() if llm.token_bos() >= 0 else ""
    prefix = '{"should_investigate":'

    def _next_id(word: str) -> int:
        base = llm.tokenize(prefix.encode(), add_bos=False)
        full = llm.tokenize((prefix + word).encode(), add_bos=False)
        return full[len(base)]

    yes, no = _next_id(" true"), _next_id(" false")

    def _score(handle, display_name, caption, speech) -> float:
        text = template.render(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(handle, display_name, caption, speech)},
            ],
            add_generation_prompt=True,
            enable_thinking=False,
            bos_token=bos,
            eos_token="",
        )
        llm.reset()
        llm.eval(llm.tokenize((text + prefix).encode(), add_bos=not text.startswith(bos) if bos else False, special=True))
        logits = llm._ctx.get_logits_ith(-1)  # llm.scores stays empty unless logits_all=True.
        return 1.0 / (1.0 + math.exp(float(logits[no]) - float(logits[yes])))

    return _score


def score_dataset(scorer, dataset: Path) -> list[tuple[str, bool, float | None]]:
    out = []
    for item in json.loads(dataset.read_text(encoding="utf-8")):
        if item.get("manual_tap"):
            continue
        seen: list[float] = []

        def _capture(handle, name, caption, text, provider=None, model=None):
            seen.append(scorer(handle, name, caption, text))
            return {"should_investigate": False}

        reel = ReelCaptureInput(**{k: item[k] for k in ReelCaptureInput.model_fields if k in item})
        with patch.object(stage1, "_call_llm_stage1", side_effect=_capture):
            stage1.run_stage1(reel, mode="llm")
        out.append((item["reel_id"], bool(item["expected_gate1"]), seen[0] if seen else None))
    return out


def evaluate(rows, cutoff: float) -> tuple[float, int, int, int, int]:
    tp = sum(e and p is not None and p >= cutoff for _, e, p in rows)
    fp = sum((not e) and p is not None and p >= cutoff for _, e, p in rows)
    pos = sum(e for _, e, _ in rows)
    return (2 * tp / (tp + fp + pos) if tp else 0.0), tp, pos, fp, len(rows) - pos


def best_cutoff(rows) -> float:
    """Middle of the best-F1 range, so the cutoff is not pinned to one Reel's score."""
    points = sorted({0.0, 1.0, *(p for *_, p in rows if p is not None)})
    mids = [(a + b) / 2 for a, b in zip(points, points[1:])]
    top = max(evaluate(rows, c)[0] for c in mids)
    best = [c for c in mids if evaluate(rows, c)[0] == top]
    return best[len(best) // 2]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("models", nargs="+")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    for path in args.models:
        try:
            t0 = time.perf_counter()
            scorer = make_scorer(path, args.threads)
            tune = score_dataset(scorer, HERE / "dataset.json")
            held = score_dataset(scorer, HERE / "dataset_unseen.json")
            cutoff = best_cutoff(tune)
            print(f"{Path(path).stem} ({Path(path).stat().st_size / 1e9:.1f} GB, {time.perf_counter() - t0:.0f}s)")
            for label, rows, c in (("tuning", tune, cutoff), ("held-out", held, cutoff), ("held-out @0.5", held, 0.5)):
                f1, tp, pos, fp, neg = evaluate(rows, c)
                print(f"  {label:14} cutoff={c:.3f} F1={f1:.1%} caught={tp}/{pos} false_alarms={fp}/{neg}")
            print("  held-out scores:", " ".join(f"{'+' if e else '-'}{p:.2f}" for _, e, p in held if p is not None), flush=True)
        except Exception as exc:
            print(f"{Path(path).stem}: FAILED {type(exc).__name__}: {str(exc)[:200]}", flush=True)


if __name__ == "__main__":
    main()
