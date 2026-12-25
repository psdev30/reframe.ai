"""Estimate fixed-evidence development costs with scripted tool turns, entirely offline."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

from compare_verifiers import estimate
from model_catalog import CATALOG
import paired_eval as pe
from review_clips import review_pool


def tool(name, **args):
    return {"tool_calls": [{"id": "1", "type": "function", "function": {
        "name": name, "arguments": json.dumps(args)}}]}


def plan(cases, packets, count, output_per_call=512):
    """Count simulated message histories and schemas. Use no target labels to generate replies."""
    usage = {role: dict(calls=0, input_tokens=0, output_tokens=0)
             for role in ("research", "verification")}

    def scripted(role, replies):
        turns = iter(replies)

        def ask(messages, tools):
            payload = json.dumps(dict(messages=messages, tools=tools), ensure_ascii=False)
            usage[role]["calls"] += 1
            usage[role]["input_tokens"] += count(payload)
            usage[role]["output_tokens"] += output_per_call
            return next(turns)

        return ask

    for _, triage, _ in cases:
        pages = packets[triage.handle]
        urls = list(pages)[:2]
        researcher = scripted("research", [
            tool("web_search", query="public roles and affiliations"),
            tool("submit_finding", level=3, badge="Fixture founder",
                 takeaway="The example company was founded by the speaker.",
                 receipts=[{"url": u} for u in urls])])
        judge = scripted("verification", [tool("fetch_url", url=u) for u in urls]
                         + [{"content": '{"supported":true}'}])
        result = pe.pair(triage, pages, researcher, judge)
        if result["alone"] != "show" or result["verified"] != "show":
            raise ValueError("Unexpected scripted outcome. Check tool flow before estimating.")

    models = {}
    for alias, candidate in CATALOG.items():
        prices = {role + "_usd": estimate(alias, row["input_tokens"], row["output_tokens"])
                  for role, row in usage.items()}
        models[alias] = dict(**prices, paired_usd=sum(prices.values()), weights=candidate.weights)
    open_models = [item for item in models.values() if item["weights"]]
    n = len(open_models)
    grid = dict(research_batches=n, verification_batches=n*n,
                estimated_usd=sum(m["research_usd"] + n*m["verification_usd"] for m in open_models))
    return dict(cases=len(cases), creators=len({t.handle for _, t, _ in cases}),
                domains=dict(Counter(t.domain for _, t, _ in cases)),
                **usage, models=models, open_weight_grid=grid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-dir", type=Path, required=True)
    parser.add_argument("--shofo", type=Path, required=True)
    parser.add_argument("--tokenizer", type=Path, help="Optional local Hugging Face tokenizer.json")
    parser.add_argument("--output-per-call", type=int, default=512)
    args = parser.parse_args()
    if not 1 <= args.output_per_call <= 2048:
        parser.error("Use 1 to 2048 output tokens per call")
    dev, _ = review_pool(args.shofo, args.public_dir)
    packets = json.loads((pe.CACHE / "v2/dev.json").read_text())
    batch_id = pe.snapshot_id(dev, pe.manifest(v2=True), packets)
    cases = [(r.id, r.stage1_input, r.ground_truth) for r in dev if r.stage1_input.should_investigate]
    if args.tokenizer:
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(str(args.tokenizer))
        def count(text):
            return len(tokenizer.encode(text, add_special_tokens=False).ids)
    else:
        def count(text):
            return math.ceil(len(text.encode()) / 3.5)
    result = dict(snapshot=batch_id, output_per_call=args.output_per_call,
                  tokenizer=args.tokenizer.name if args.tokenizer else "approximate 3.5 bytes/token",
                  scenario="All drafts visible, one search, one or two fetches. Estimate only.")
    for name, group in [("pilot", pe.select_pilot(cases)), ("development", cases)]:
        result[name] = plan(group, packets, count, args.output_per_call)
        result[name]["provisional_actions"] = dict(Counter(g.expected_action for _, _, g in group))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
