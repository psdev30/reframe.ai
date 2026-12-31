"""Estimate full fixed-evidence costs with scripted tool turns, entirely offline."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

from compare_verifiers import estimate
from model_catalog import CATALOG
import paired_eval as pe


def tool(name, **args):
    return {"tool_calls": [{"id": "1", "type": "function", "function": {
        "name": name, "arguments": json.dumps(args)}}]}


def price_grid(models):
    n = len(models)
    return dict(research_batches=n, verification_batches=n*n,
                estimated_usd=sum(m["research_usd"] + n*m["verification_usd"] for m in models.values()))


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
        judge = scripted("verification", [tool("search_page", url=u) for u in urls]
                         + [{"content": '{"details": [{"words": "x", "page_says": "x"}], "supported":true}'}])
        result = pe.pair(triage, pages, researcher, judge)
        if result["alone"] != "show" or result["verified"] != "show":
            raise ValueError("Unexpected scripted outcome. Check tool flow before estimating.")

    models = {}
    for alias, candidate in CATALOG.items():
        prices = {role + "_usd": estimate(alias, row["input_tokens"], row["output_tokens"])
                  for role, row in usage.items()}
        models[alias] = dict(**prices, paired_usd=sum(prices.values()), weights=candidate.weights)
    open_models = {k:v for k,v in models.items() if v["weights"]}
    return dict(cases=len(cases), creators=len({t.handle for _, t, _ in cases}),
                domains=dict(Counter(t.domain for _, t, _ in cases)),
                **usage, models=models, all_models=price_grid(models), open_weight_grid=price_grid(open_models))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-dir", type=Path, required=True)
    parser.add_argument("--shofo", type=Path, required=True)
    parser.add_argument("--tokenizer", type=Path, help="Optional local Hugging Face tokenizer.json")
    parser.add_argument("--output-per-call", type=int, default=512)
    args = parser.parse_args()
    if not 1 <= args.output_per_call <= 2048:
        parser.error("Use 1 to 2048 output tokens per call")
    from full_eval import load_pools, routing
    pools = load_pools(args.shofo, args.public_dir)
    if args.tokenizer:
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(str(args.tokenizer))
        def count(text):
            return len(tokenizer.encode(text, add_special_tokens=False).ids)
    else:
        def count(text):
            return math.ceil(len(text.encode()) / 3.5)
    result = dict(output_per_call=args.output_per_call,
                  tokenizer=args.tokenizer.name if args.tokenizer else "approximate 3.5 bytes/token",
                  scenario="All eligible drafts visible, one search, one or two fetches. Estimate only.")
    for split, (records, pages, snapshot) in pools.items():
        cases = [(r.id, r.stage1_input, r.ground_truth) for r in records if r.stage1_input.should_investigate]
        result[split] = plan(cases, pages, count, args.output_per_call)
        result[split].update(snapshot=snapshot, routing=routing(records))
    result["full"] = dict(clips=sum(len(r) for r, _, _ in pools.values()),
                          stage2=sum(result[s]["cases"] for s in pools),
                          estimated_usd=sum(result[s]["all_models"]["estimated_usd"] for s in pools))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
