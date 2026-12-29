"""Compare models on the Stage 1 question, using clips the owner labelled (PRA-83).

One clip per request, as the app does. Calls OpenRouter, which costs money, so it stops at --budget.
Every call is added to a file as it finishes, so a stopped run carries on where it left off. That file
holds the model's claim summary, so keep it in .cache and never commit it.

    python3 stage1_compare.py --labels .cache/stage1_labels.json --clips .cache/stage1_clips.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx2

import llm
import stage1

MODELS = (
    "z-ai/glm-5.3-flash", "deepseek/deepseek-v4.1-flash-1214", "mistralai/mistral-small-2603",
    "openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.5-flash-02-23", "openai/gpt-6-luna",
    "anthropic/claude-haiku-5.5", "qwen/qwen3.8-27b", "google/gemma-4-31b-it", "openai/gpt-oss-safeguard-20b",
)
# The app asks for low effort. These have no low setting, so they answer without thinking first. Asked for
# low effort anyway, Qwen 3.5 Flash thought until it ran out of room and never answered.
NO_LOW_EFFORT = {"mistralai/mistral-small-2603", "google/gemma-4-31b-it", "qwen/qwen3.5-flash-02-23"}
NO_TEMPERATURE = {"openai/gpt-6-luna", "anthropic/claude-haiku-5.5"}
TRIES, TIMEOUT_SEC = 4, 90


def ask(model: str, prompt: str, clip: dict[str, str]) -> dict[str, Any]:
    """One call. `said` is None when there was no usable answer, which the app would treat as a failure.

    Add ":off" to a model's name to turn thinking off, then "@host" to use only that hosting company."""
    name, _, host = model.partition("@")
    name, off = name.removesuffix(":off"), name.endswith(":off")
    body: dict[str, Any] = {
        "model": name, "max_tokens": 3000, "response_format": {"type": "json_object"},
        "reasoning": {"enabled": False} if off or name in NO_LOW_EFFORT else {"effort": "low"},
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"Handle: @{clip['handle']}\nName: \n"
                                        f"Caption: {clip['caption'][:stage1.MAX_CAPTION_CHARS]}\n"
                                        f"Speech: {clip['speech'][:stage1.MAX_SPEECH_CHARS]}"},
        ],
    }
    if name not in NO_TEMPERATURE:
        body["temperature"] = 0
    if host:
        body["provider"] = {"only": [host]}
    headers = {"Authorization": f"Bearer {llm.provider_key('openrouter')}"}
    result: dict[str, Any] = {"said": None, "why": "no reply", "cost": 0.0}
    for attempt in range(TRIES):
        started = time.time()
        try:
            reply = httpx2.post(llm.OPENROUTER_BASE + "/chat/completions", json=body, headers=headers, timeout=TIMEOUT_SEC)
            data = reply.json()
        except (httpx2.HTTPError, ValueError) as exc:
            result.update(why=type(exc).__name__, started=started, seconds=time.time() - started)
            continue
        result.update(started=started, seconds=time.time() - started)
        error = data.get("error")
        if reply.status_code == 200 and not error:
            usage = data.get("usage") or {}
            result.update(cost=usage.get("cost") or 0.0, provider=data.get("provider"),
                          tokens_in=usage.get("prompt_tokens"), tokens_out=usage.get("completion_tokens"))
            try:
                answer = stage1._read(data["choices"][0]["message"]["content"])
            except (ValueError, TypeError, KeyError, IndexError):
                return {**result, "why": "unusable answer"}
            return {**result, "said": answer["should_investigate"], "why": answer["why"],
                    "claim": answer.get("claim_query"), "summary": answer.get("transcript_summary")}
        result["why"] = f"HTTP {(error or {}).get('code', reply.status_code)}"
        if reply.status_code in {400, 401, 402, 403, 404}:
            break
        time.sleep(3 * 2 ** attempt)
    return result


def _replied(call: dict[str, Any]) -> bool:
    """False if the service was busy, out of credit or unreachable. That says nothing about the model, so ask again."""
    return call["said"] is not None or call.get("why") in {None, "unusable answer"}


def run(clips: list[dict[str, str]], prompts: dict[str, str], models: list[str], runs: int, out: Path,
        *, budget: float, workers: int) -> float:
    """Make the calls not already in `out`. Returns what has been spent in total."""
    done, spent, lock = set(), 0.0, threading.Lock()
    if out.exists():
        for line in out.read_text().splitlines():
            old = json.loads(line)
            spent += old["cost"]
            if _replied(old):
                done.add((old["model"], old["prompt"], old["clip"], old["run"]))
    todo = [(m, p, c, r) for r in range(runs) for c in clips for p in prompts for m in models
            if (m, p, c["id"], r) not in done]

    def one(job: tuple[str, str, dict[str, str], int]) -> None:
        nonlocal spent
        model, prompt, clip, number = job
        with lock:
            if spent >= budget:
                return
        result = ask(model, prompts[prompt], clip)
        with lock:
            spent += result["cost"]
            with out.open("a") as file:
                file.write(json.dumps({"model": model, "prompt": prompt, "clip": clip["id"], "run": number, **result}) + "\n")

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, todo))
    return spent


def score(calls: list[dict[str, Any]], labels: dict[str, bool]) -> list[dict[str, Any]]:
    """One row per model and prompt, best first. No usable answer counts as wrong."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in calls:
        if item["clip"] in labels and _replied(item):
            groups[item["model"], item["prompt"]].append(item)
    rows = []
    for (model, prompt), items in groups.items():
        yes = [i for i in items if labels[i["clip"]]]
        no = [i for i in items if not labels[i["clip"]]]
        answers = defaultdict(set)
        for i in items:
            answers[i["clip"]].add(i["said"])
        times = sorted(i["seconds"] for i in items)
        rows.append({
            "model": model, "prompt": prompt, "calls": len(items),
            "right": sum(i["said"] == labels[i["clip"]] for i in items) / len(items),
            "missed": sum(i["said"] is False for i in yes) / len(yes) if yes else 0.0,
            "false_alarms": sum(i["said"] is True for i in no) / len(no) if no else 0.0,
            "no_answer": sum(i["said"] is None for i in items),
            "changed": sum(len(said) > 1 for said in answers.values()),
            "median_seconds": statistics.median(times), "slow_seconds": times[int(len(times) * 0.95)],
            "cost_per_1000": 1000 * sum(i["cost"] for i in items) / len(items),
        })
    return sorted(rows, key=lambda row: -row["right"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--labels", type=Path, required=True, help='{"clip id": true or false}')
    parser.add_argument("--clips", type=Path, required=True, help="[{id, handle, caption, speech}]")
    parser.add_argument("--out", type=Path, default=Path(".cache/stage1_compare.jsonl"))
    parser.add_argument("--models", nargs="*", default=list(MODELS))
    parser.add_argument("--old-prompt", type=Path, help="Test this wording instead of the current one.")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--limit", type=int, help="Only the first few clips.")
    parser.add_argument("--budget", type=float, default=4.5, help="Stop once this many dollars are spent.")
    parser.add_argument("--workers", type=int, default=22)
    args = parser.parse_args()
    labels = json.loads(args.labels.read_text())
    clips = [c for c in json.loads(args.clips.read_text()) if c["id"] in labels][: args.limit]
    prompts = {"old": args.old_prompt.read_text()} if args.old_prompt else {"new": stage1.PROMPT}
    spent = run(clips, prompts, args.models, args.runs, args.out, budget=args.budget, workers=args.workers)
    print(f"Spent ${spent:.2f} so far.")
    for row in score([json.loads(line) for line in args.out.read_text().splitlines()], labels):
        print(f"{row['model']:36} {row['prompt']:4} right {row['right']:.0%}  missed {row['missed']:.0%}  "
              f"false alarms {row['false_alarms']:.0%}  no answer {row['no_answer']}  changed {row['changed']}  "
              f"{row['median_seconds']:.1f}s (slow {row['slow_seconds']:.1f}s)  ${row['cost_per_1000']:.2f}/1000")


if __name__ == "__main__":
    main()
