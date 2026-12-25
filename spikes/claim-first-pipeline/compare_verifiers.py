"""Price estimates by default. Only --live-verifier sends synthetic cases to OpenRouter."""
import argparse
import json
import math
import statistics
from pathlib import Path

import llm
import verifier
from model_catalog import CATALOG

CASES = json.loads(Path(__file__).with_name("verifier_cases.json").read_text())


def estimate(alias, inputs, outputs):
    candidate = CATALOG[alias]
    return (inputs * candidate.input_rate + outputs * candidate.output_rate) / 1_000_000


def replay(case, ask):
    def evidence(url):
        if url != case["url"]:
            return {"url": url, "ok": False, "error": "No saved page"}
        return {"url": url, "ok": True, "source": "saved", "text": case["text"]}

    return verifier.verify_finding(
        creator_name=case["creator_name"], handle=case["creator_name"].lower().replace(" ", ""),
        badge=case["badge"], takeaway=case["takeaway"], cited_urls=[case["url"]],
        provider="openrouter", ask=ask, fetcher=evidence, allow_backup=False,
    )


def summary(rows, usage):
    def count(expected, status):
        return sum(
            label == expected and actual == status for label, actual, _ in rows
        )

    tp = count(True, "approved")
    fp = count(False, "approved")
    fn = count(True, "rejected")
    times = sorted(ms for _, _, ms in rows)
    report = dict(
        cases=len(rows), true_approvals=tp, false_approvals=fp, misses=fn,
        true_rejections=count(False, "rejected"),
        errors=sum(status == "error" for _, status, _ in rows),
        invalid=sum(status in ("invalid", "unverified_source", "turn_limit") for _, status, _ in rows),
        precision=tp / (tp + fp) if tp + fp else None,
        recall=tp / (tp + fn) if tp + fn else None,
        median_ms=statistics.median(times), p95_ms=times[math.ceil(.95 * len(times)) - 1],
        attempts=len(usage),
    )
    for field in ("prompt_tokens", "completion_tokens", "cost"):
        values = [item[field] for item in usage if type(item.get(field)) in (int, float)]
        report[field] = sum(values) if values and len(values) == len(usage) else None
        report["reported_" + field] = sum(values) if values else None
        report["missing_" + field] = len(usage) - len(values)
    return report


def saved_ask(turns, usage):
    replies = iter(turns)

    def ask(messages, tools):
        turn = next(replies, {})
        usage.extend(turn.get("retries", []))
        usage.append(turn.get("usage") or {})
        if "message" not in turn:
            raise RuntimeError("No recorded reply")
        return turn["message"]

    return ask


def compare(alias, saved=None, *, live=False):
    if live == (saved is not None):
        raise ValueError("Choose exactly one reply source")
    if not live and set(saved) != {case["url"] for case in CASES}:
        raise ValueError("Saved replies must cover the exact case set")
    usage = []
    model = CATALOG[alias].model

    def ask(messages, tools):
        return llm.chat_with_tools("openrouter", model, messages, tools,
                                   wait_for_quota=False, usage=usage, isolate_route=True)

    rows = []
    for case in CASES:
        url = case["url"]
        reply = ask if live else saved_ask(saved[url]["turns"], usage)
        completed = 0

        def counted(messages, tools):
            nonlocal completed
            response = reply(messages, tools)
            completed += 1
            return response

        result = replay(case, counted)
        ms = result.verify_ms if live else saved[url]["ms"]
        status = result.status
        if status == "error" and completed == verifier.MAX_TURNS:
            status = "turn_limit"
        rows.append((case["expected"], status, ms))
    return {"model": model, "source": "live" if live else "saved",
            "rows": dict(zip((case["url"] for case in CASES), rows)), **summary(rows, usage)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--input-tokens", type=int, default=10000)
    parser.add_argument("--output-tokens", type=int, default=500)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replay", type=Path, help="Saved synthetic replies JSON (offline)")
    mode.add_argument("--live-verifier", choices=CATALOG, help="May spend credits. One model per run.")
    args = parser.parse_args()
    if min(args.input_tokens, args.output_tokens) < 0:
        parser.error("Token counts must be nonnegative")
    if args.replay:
        data = json.loads(args.replay.read_text())
        print(json.dumps(compare(data["alias"], data["cases"]), indent=2))
        return
    if args.live_verifier:
        if not llm.has_key("openrouter"):
            parser.error("Missing OpenRouter key")
        print(json.dumps(compare(args.live_verifier, live=True), indent=2))
        return
    print(f"Estimated USD per verification ({args.input_tokens} input, {args.output_tokens} output)")
    for alias, item in CATALOG.items():
        price = estimate(alias, args.input_tokens, args.output_tokens)
        print(f"{alias:12} {price:.8f}  {item.model}")


if __name__ == "__main__":
    main()
