"""Compare models on the Stage 1 question, using clips the owner labelled (PRA-83).

One clip per request, as the app does. Calls OpenRouter, which costs money, so it stops at --budget.
Every call is added to a file as it finishes, so a stopped run carries on where it left off. That file
holds the model's claim summary, so keep it in .cache and never commit it.

Every run is also an experiment in Langfuse, on the dataset named by --dataset. Langfuse gets the clip's number
on the labelling page, the owner's label, the model's yes/no with its fixed reason, timings, tokens and cost.
It never gets the prompt, the clip's words, handle or link, or the model's claim summary.

    python3 stage1_compare.py --name "Finals" --labels .cache/stage1_labels.json --clips .cache/stage1_clips.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx2
from langfuse import Evaluation, Langfuse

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
                    "claim": answer.get("claim_query"), "claims": answer.get("claims"),
                    "domain": answer.get("domain"), "names": answer.get("mentioned_entities")}
        result["why"] = f"HTTP {(error or {}).get('code', reply.status_code)}"
        if reply.status_code in {400, 401, 402, 403, 404}:
            break
        time.sleep(3 * 2 ** attempt)
    return result


def _replied(call: dict[str, Any]) -> bool:
    """False if the service was busy, out of credit or unreachable. That says nothing about the model, so ask again."""
    return call["said"] is not None or call.get("why") in {None, "unusable answer"}


def _result(said: bool | None, label: bool) -> str:
    if said is None:
        return "no answer"
    return "right" if said == label else "missed claim" if label else "false alarm"


def send_grades(client: Langfuse, grades: dict[str, str]) -> None:
    """Grade the clip being run. Call it from inside an experiment's task, outside any step of our own.

    Langfuse's `evaluators` send the same grades to the same place, but add two empty records for each clip (D168).
    """
    trace, step = client.get_current_trace_id(), client.get_current_observation_id()
    for name, value in grades.items():
        client.create_score(trace_id=trace, observation_id=step, name=name, value=value)


def _grade_run(*, item_results: list[Any], **_: Any) -> list[Evaluation]:
    """The run's totals. Only sees this session's calls, so a resumed run gets a second set."""
    outputs = [i.output for i in item_results if i.output and i.output["result"]]
    if not outputs:
        return []
    row = score([{"model": "", "prompt": "", "clip": str(n), "said": o["said"], "seconds": o["seconds"], "cost": 0.0}
                 for n, o in enumerate(outputs)], {str(n): o["label"] for n, o in enumerate(outputs)})[0]
    return [Evaluation(name=name, value=round(row[key], 3)) for name, key in (
        ("matches owner", "right"), ("claims missed", "missed"), ("false alarms", "false_alarms"),
        ("typical seconds", "median_seconds"), ("slow seconds", "slow_seconds"))]


def run(clips: list[dict[str, Any]], labels: dict[str, bool], prompts: dict[str, str], models: list[str], runs: int,
        out: Path, *, budget: float, workers: int, client: Langfuse, dataset: str | None = None,
        name: str = "Stage 1") -> float:
    """Make the calls not already in `out`, as Langfuse experiments. Returns what has been spent in total."""
    done, spent = set(), 0.0
    if out.exists():
        for line in out.read_text().splitlines():
            old = json.loads(line)
            spent += old["cost"]
            if _replied(old):
                done.add((old["model"], old["prompt"], old["clip"], old["run"]))
    by_number = {clip["n"]: clip for clip in clips}
    items: list[Any] = [{"input": {"clip": n}, "expected_output": "yes" if labels[c["id"]] else "no"} for n, c in by_number.items()]
    if dataset:
        client.create_dataset(name=dataset, description="Clips the owner labelled: is it worth looking up? Clip numbers only.")
        for item in items:
            client.create_dataset_item(dataset_name=dataset, id=f"{dataset}-{item['input']['clip']}", **item)
        # Langfuse can return a clip twice, under one ID, when it was uploaded again on a later day.
        unique = {item.id: item for item in client.get_dataset(dataset).items}
        items = [item for item in unique.values() if item.input["clip"] in by_number]

    def experiment(model: str, prompt: str, number: int) -> None:
        def clip_of(item: Any) -> dict[str, Any]:
            return by_number[(item["input"] if isinstance(item, dict) else item.input)["clip"]]

        async def task(*, item: Any, **_: Any) -> dict[str, Any] | None:
            nonlocal spent
            clip = clip_of(item)
            if spent >= budget:
                return None
            maker_name, _, host = model.partition("@")
            with client.start_as_current_observation(
                as_type="generation", name="stage1-claim-check", model=maker_name.removesuffix(":off"),
                metadata={"asked_for": model, "prompt": prompt},
            ) as generation:
                try:
                    result = await asyncio.to_thread(ask, model, prompts[prompt], clip)
                except Exception as exc:  # Langfuse copies error messages, which could quote the clip.
                    result = {"said": None, "why": type(exc).__name__, "seconds": 0.0, "cost": 0.0}
                tokens = {"input": result.get("tokens_in"), "output": result.get("tokens_out")}
                generation.update(
                    output={"said": result["said"], "why": result.get("why")},
                    metadata={"host": result.get("provider")},
                    usage_details={k: v for k, v in tokens.items() if isinstance(v, int)},
                    cost_details={"total": result["cost"]},
                )
            spent += result["cost"]
            with out.open("a") as file:
                file.write(json.dumps({"model": model, "prompt": prompt, "clip": clip["id"], "run": number, **result}) + "\n")
            label = labels[clip["id"]]
            verdict = _result(result["said"], label) if _replied(result) else None
            if verdict:
                send_grades(client, {"result": verdict})
            return {"said": result["said"], "why": result.get("why"), "label": label, "seconds": result["seconds"],
                    "result": verdict}

        todo = [i for i in items if (model, prompt, clip_of(i)["id"], number) not in done]
        if todo and spent < budget:
            found = client.run_experiment(
                name=name, run_name=f"{name} · {model} · {prompt} wording · run {number + 1}", data=todo, task=task,
                run_evaluators=[_grade_run], max_concurrency=workers,
                metadata={"model": model, "prompt": prompt, "run": str(number + 1)})
            if found.experiment_url:
                print(f"{found.run_name}: {found.experiment_url}")

    for number in range(runs):
        for prompt in prompts:
            for model in models:
                experiment(model, prompt, number)
    client.flush()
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
    parser.add_argument("--clips", type=Path, required=True, help="[{id, n, handle, caption, speech}]")
    parser.add_argument("--name", required=True, help="What to call this test in Langfuse, such as \"Finals\".")
    parser.add_argument("--dataset", default="stage1-owner-labels", help="The Langfuse dataset to add the clips to.")
    parser.add_argument("--out", type=Path, default=Path(".cache/stage1_compare.jsonl"))
    parser.add_argument("--models", nargs="*", default=list(MODELS))
    parser.add_argument("--old-prompt", type=Path, help="Test this wording instead of the current one.")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--limit", type=int, help="Only the first few clips.")
    parser.add_argument("--budget", type=float, default=4.5, help="Stop once this many dollars are spent.")
    parser.add_argument("--workers", type=int, default=8, help="Calls at once. Use 1 for Safeguard.")
    args = parser.parse_args()
    client = Langfuse()
    if not client.auth_check():
        raise SystemExit("Langfuse refused the key, so nothing was run.")
    labels = json.loads(args.labels.read_text())
    clips = [c for c in json.loads(args.clips.read_text()) if c["id"] in labels][: args.limit]
    prompts = {"old": args.old_prompt.read_text()} if args.old_prompt else {"new": stage1.PROMPT}
    spent = run(clips, labels, prompts, args.models, args.runs, args.out, budget=args.budget, workers=args.workers,
                client=client, dataset=args.dataset, name=args.name)
    print(f"Spent ${spent:.2f} so far.")
    for row in score([json.loads(line) for line in args.out.read_text().splitlines()], labels):
        print(f"{row['model']:36} {row['prompt']:4} right {row['right']:.0%}  missed {row['missed']:.0%}  "
              f"false alarms {row['false_alarms']:.0%}  no answer {row['no_answer']}  changed {row['changed']}  "
              f"{row['median_seconds']:.1f}s (slow {row['slow_seconds']:.1f}s)  ${row['cost_per_1000']:.2f}/1000")


if __name__ == "__main__":
    main()
