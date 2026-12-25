"""PRA-58. Compare a single research draft before and after evidence verification."""
import argparse
import hashlib
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import llm
from model_catalog import CATALOG
from real_clips_dataset import load_stage2_cases
import statistics
import time

import option_c
import research
import verifier


def pair(triage, pages, researcher, judge, *, saved=None, save_draft=None):
    """Use injected chat transports and a fixed set of public pages. No live retrieval."""
    if not triage.should_investigate or not pages or not all(pages.values()):
        raise ValueError("Expected a Stage 2 input with fixed evidence")
    if any(not url.startswith("https://") for url in pages):
        raise ValueError("Evidence must use HTTPS")
    row = dict(alone="error", verified="error", draft=None, verify_ms=0.0)
    started = time.perf_counter()
    cited = set()

    def search(_query):
        return [dict(url=url, title=url, text=text) for url, text in pages.items()]

    def fetch(url):
        if url not in pages or url not in cited:
            return dict(url=url, ok=False, error="Outside fixed evidence")
        return dict(url=url, ok=True, source="saved", text=pages[url])

    def run(system, user):
        if saved is not None:
            row["draft"] = saved["draft"]
            return saved["draft"], pages
        draft, evidence = research.run_research(
            researcher, search,
            system + "\nIn this fixed-evidence test only web_search is available. "
                     "All queries return the same saved pages. Search once.",
            user,
        )
        if type(draft.get("level")) is not int or draft["level"] not in range(4):
            raise ValueError("Invalid level")
        row["draft"] = draft
        if save_draft:
            save_draft(draft, (time.perf_counter() - started) * 1000)
        return draft, evidence

    def verify(**kwargs):
        row["alone"] = "show"
        cited.update(kwargs["cited_urls"])
        row["research_ms"] = (time.perf_counter() - started) * 1000
        return verifier.verify_finding(**kwargs, ask=judge, fetcher=fetch)

    try:
        result = option_c.run_option_c(
            triage, research_provider="openrouter", verifier_provider="openrouter",
            run_research_fn=run, verify_fn=verify, allow_backup=False,
        )
    except (ValueError, TypeError, KeyError, OSError, RuntimeError) as exc:
        row["failure"] = type(exc).__name__
        status = "invalid" if isinstance(exc, (ValueError, TypeError, KeyError)) else "error"
        elapsed = (time.perf_counter() - started) * 1000
        if row["alone"] == "show":
            row["verify_ms"] = elapsed - row["research_ms"]
        else:
            row["alone"] = status
            row["research_ms"] = elapsed
        row["verified"] = status
        return row
    row.update(research_ms=result["timing_ms"]["research_ms"],
               verify_ms=result["timing_ms"]["verify_ms"],
               verification_status=result["verification_status"],
               verified_urls=result["verified_urls"])
    if result["outcome"] in ("silent", "incomplete_draft"):
        row["alone"] = row["verified"] = "silent" if result["outcome"] == "silent" else "invalid"
    else:
        row["verified"] = {"approved": "show", "rejected": "silent", "error": "error",
                           "invalid": "invalid", "unverified_source": "unverified_source"}[
                               result["verification_status"]]
    return row


def score(rows, expected, supported, arm, *, relevant):
    """Grade the draft independently of the verifier. End-to-end recall includes outages."""
    if arm not in ("alone", "verified") or not rows:
        raise ValueError("Choose an arm and provide cases")
    correct = unsupported = irrelevant = positives = 0
    times = []
    costs = []
    for row, target, judgment, matters in zip(rows, expected, supported, relevant, strict=True):
        costs.append(row.get("research_cost"))
        if arm == "verified":
            costs.append(row.get("verifier_cost"))
        if target not in ("show", "silent"):
            raise ValueError("Invalid expected action")
        if row["alone"] == "show" and (type(judgment) is not bool or type(matters) is not bool):
            raise ValueError("Independently grade each visible draft before scoring")
        positives += target == "show"
        if row[arm] == "show":
            if not judgment:
                unsupported += 1
            elif target == "silent" or not matters:
                irrelevant += 1
            else:
                correct += 1
        times.append(row["research_ms"] + (row["verify_ms"] if arm == "verified" else 0))
    shown = correct + unsupported + irrelevant
    return dict(cases=len(rows), cost_usd=None if None in costs else sum(costs), shown=shown, correct=correct, unsupported=unsupported,
                irrelevant=irrelevant, precision=correct / shown if shown else None,
                recall=correct / positives if positives else None,
                errors=sum(r[arm] == "error" for r in rows),
                invalid=sum(r[arm] == "invalid" for r in rows),
                unverified_sources=sum(r[arm] == "unverified_source" for r in rows),
                median_ms=statistics.median(times),
                p95_ms=sorted(times)[math.ceil(len(times)*.95)-1])


HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache" / "paired"


def manifest():
    return json.loads((HERE / "datasets/dev_evidence_urls.json").read_text())


def freeze(urls, fetch):
    """Capture once per creator. Never send a claim, label or transcript to a source."""
    def capture(url):
        reply = fetch(url)
        if not reply.get("ok") or len(reply.get("text", "").strip()) < 200:
            raise ValueError(f"Insufficient page text at {url}")
        return url, reply["text"]

    with ThreadPoolExecutor(4) as pool:
        texts = dict(pool.map(capture, sorted({u for group in urls.values() for u in group})))
    return {handle: {u: verifier._select_excerpt(texts[u], handle, max_chars=3000)[0]
                     for u in group} for handle, group in urls.items()}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2))
    temp.replace(path)


def cost(usage):
    if any(type(u.get("cost")) not in (int, float) for u in usage):
        return None
    return sum(u["cost"] for u in usage)


def cached_pair(directory, triage, pages, researcher_id, judge_id, ask, judge,
                research_usage=None, judge_usage=None):
    directory.mkdir(parents=True, exist_ok=True)
    sources = [Path(m.__file__).read_text() for m in (research, option_c, verifier, llm)]
    key = fingerprint([triage.model_dump(), list(pages.items()), researcher_id,
                       Path(__file__).read_text(), *sources])
    draft_file = directory / f"research-{key}.json"
    result_file = directory / f"pair-{fingerprint([key, judge_id])}.json"
    if result_file.exists():
        return json.loads(result_file.read_text())
    saved = json.loads(draft_file.read_text()) if draft_file.exists() else None

    def save(draft, ms):
        write(draft_file, dict(draft=draft, research_ms=ms,
                               research_cost=cost(research_usage or [])))

    row = pair(triage, pages, ask, judge, saved=saved, save_draft=save)
    if draft_file.exists():
        row.update(json.loads(draft_file.read_text()))
    else:
        row["research_cost"] = cost(research_usage or [])
    row.update(input_id=fingerprint(triage.model_dump()), verifier_cost=cost(judge_usage or []), researcher=researcher_id,
               verifier=judge_id, evidence_id=fingerprint(pages), research_id=key)
    write(result_file, row)
    return row


def grade_sheet(results, records, snapshot):
    """Export just the inputs, saved evidence and drafts, without verifier decisions."""
    by_id = {r.id: r for r in records if r.stage1_input.should_investigate}
    sheet = {}
    for case_id, row in results.items():
        if case_id not in by_id:
            raise ValueError("Unknown case")
        triage = by_id[case_id].stage1_input
        pages = snapshot[triage.handle]
        if row["evidence_id"] != fingerprint(pages):
            raise ValueError("Evidence changed since research")
        if row.get("input_id") != fingerprint(triage.model_dump()):
            raise ValueError("Stage 1 input changed since research")
        if row["alone"] == "show":
            sheet[case_id] = dict(handle=triage.handle, claim=triage.claim_query, evidence=pages,
                                  draft=json.loads(json.dumps(row["draft"])),
                                  supported=None, relevant=None)
    return sheet


def report(results, records, grades, snapshot):
    blank = grade_sheet(results, records, snapshot)
    if set(grades) != set(blank):
        raise ValueError("Grade every visible draft")
    for key, item in blank.items():
        if dict(grades[key], supported=None, relevant=None) != item:
            raise ValueError("Graded draft or evidence changed")
    truth = {r.id: r.ground_truth for r in records}
    if not all(truth[k].human_reviewed for k in results):
        raise ValueError("Review clip labels before scoring")
    return {arm: score(list(results.values()), [truth[k].expected_action for k in results],
                       [grades.get(k, {}).get("supported") for k in results], arm,
                       relevant=[grades.get(k, {}).get("relevant") for k in results])
            for arm in ("alone", "verified")}


def relationship_cases():
    """Fictional pairs. Keep expected actions out of both models' inputs."""
    from schemas import Stage1TriageOutput
    path = Path(__file__).parent / "datasets" / "relationship_cases.json"
    cases, packets = [], {}
    for group in json.loads(path.read_text()):
        handle = group["name"].lower().replace(" ", "")
        packets[handle] = {f"https://{handle}.example/source/{i}": page
                           for i, page in enumerate(group["pages"])}
        for i, (query, expected) in enumerate(group["claims"]):
            triage = Stage1TriageOutput(
                should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=0,
                handle=handle, display_name=group["name"], domain=group["domain"],
                claim_query=query,
            )
            cases.append((f"fictional-{handle}-{i}", triage, expected))
    return cases, packets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--grade-run", type=Path, help="Export blinded drafts or score completed grades")
    parser.add_argument("--grades", type=Path, help="Completed draft grade sheet")
    parser.add_argument("--decisions", type=Path, help="Owner clip decisions for v1")
    modes.add_argument("--freeze", action="store_true", help="Fetch the public development pages")
    modes.add_argument("--live", action="store_true", help="Paid OpenRouter run. Requires prior approval")
    parser.add_argument("--relationships", action="store_true", help="Use fictional relationship pairs only")
    parser.add_argument("--researcher", choices=CATALOG)
    parser.add_argument("--verifier", choices=CATALOG)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    snapshot = CACHE / "dev.json"
    if args.relationships and (args.freeze or args.grade_run or args.grades or args.decisions):
        parser.error("Fictional cases are separate from real clip snapshots and scoring")
    if args.freeze:
        if snapshot.exists():
            parser.error("Archive the existing snapshot before refreshing")
        data = freeze(manifest(), lambda u: verifier.fetch_url(u, timeout=20, max_chars=None))
        write(snapshot, data)
        print(f"Saved {len(data)} creator packets to {snapshot}")
        return
    if args.relationships:
        cases, data = relationship_cases()
    elif not snapshot.exists():
        parser.error("Run --freeze first")
    else:
        data = json.loads(snapshot.read_text())
    if args.grade_run:
        from review_clips import load_split, reviewed
        rows = json.loads(args.grade_run.read_text())
        dev = load_split("dev")
        if args.grades:
            if not args.decisions:
                parser.error("Scoring needs current owner decisions")
            approved = reviewed(dev + load_split("heldout"), json.loads(args.decisions.read_text()))
            print(json.dumps(report(rows, approved[:len(dev)], json.loads(args.grades.read_text()), data), indent=2))
        else:
            path = CACHE / f"grades-{fingerprint(rows)}.json"
            with path.open("x") as f:
                json.dump(grade_sheet(rows, dev, data), f, indent=2)
            print(path)
        return
    if not args.relationships:
        cases = load_stage2_cases("dev", include_non_claims=False)
    if args.limit is not None and not 1 <= args.limit <= len(cases):
        parser.error("Invalid case limit")
    for _, triage, _ in cases:
        if not data.get(triage.handle):
            parser.error("Missing development evidence")
    if not args.live:
        print(f"Offline preflight: {len(cases)} cases, {len(data)} creators, snapshot {fingerprint(data)}")
        return
    if not args.researcher or not args.verifier or not args.limit or not llm.has_key("openrouter"):
        parser.error("Live runs require two model aliases, an explicit limit and OpenRouter credentials")

    def transport(model, usage):
        def chat(messages, tools):
            return llm.chat_with_tools("openrouter", model, messages, tools,
                                       wait_for_quota=False, usage=usage, isolate_route=True)
        return chat

    first, second = CATALOG[args.researcher].model, CATALOG[args.verifier].model
    results = {}
    for case_id, triage, _ in cases[:args.limit]:
        ru, vu = [], []
        result = cached_pair(CACHE, triage, data[triage.handle], first, second,
                             transport(first, ru), transport(second, vu), ru, vu)
        results[case_id] = result
        print(case_id, result["alone"], result["verified"], flush=True)
        if "error" in (result["alone"], result["verified"]):
            break
    prefix = "fictional" if args.relationships else "run"
    output = CACHE / f"{prefix}-{fingerprint(results)}.json"
    write(output, results)
    print(output)


if __name__ == "__main__":
    main()
