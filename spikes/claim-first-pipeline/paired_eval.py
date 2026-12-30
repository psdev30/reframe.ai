"""PRA-58. Compare a single research draft before and after evidence verification."""
import argparse
import hashlib
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import llm
from model_catalog import CATALOG
from review_clips import review_pool, reviewed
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
    if result["outcome"] in ("silent", "incomplete_draft", "not_relevant"):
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
        if (row["alone"] not in ("show", "silent", "invalid", "error")
                or row["verified"] not in ("show", "silent", "invalid", "error", "unverified_source")
                or (row["alone"] != "show" and row["verified"] != row["alone"])):
            raise ValueError("Impossible paired outcome")
        costs.append(row.get("research_cost"))
        if arm == "verified":
            costs.append(row.get("verifier_cost"))
        if target not in ("show", "silent"):
            raise ValueError("Invalid expected action")
        if row["alone"] == "show" and (type(judgment) is not bool or type(matters) is not bool):
            raise ValueError("Independently grade each visible draft before scoring")
        if row["alone"] == "show" and target == "silent" and judgment and matters:
            raise ValueError("Label conflict: review a supported, relevant draft on a silence case")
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


def manifest(*, v2=False):
    root = HERE / "datasets"
    urls = json.loads((root / "dev_evidence_urls.json").read_text())
    if v2:
        additions = json.loads((root / "v2_dev_evidence_urls.json").read_text())
        if urls.keys() & additions.keys():
            raise ValueError("Duplicate creator in expanded manifest")
        urls.update(additions)
    return urls


def snapshot_id(records, urls, pages, *, split="dev"):
    """Bind paid runs to an ordered set of inputs and the exact evidence they saw."""
    if split not in ("dev", "heldout") or any(r.split != split for r in records):
        raise ValueError("Evidence must match a single dataset split")
    inputs = [(r.id, r.stage1_input.model_dump()) for r in records if r.stage1_input.should_investigate]
    if {item["handle"] for _, item in inputs} != set(urls) or set(pages) != set(urls):
        raise ValueError("Creators differ from the evidence manifest")
    for handle, group in urls.items():
        packet = pages[handle]
        if not group or list(packet) != group or any(
                not isinstance(text, str) or len(text.strip()) < 200 for text in packet.values()):
            raise ValueError(f"Missing or changed sources for {handle}")
    return fingerprint([inputs, urls, pages])


def expanded_run(rows, snapshot):
    return dict(dataset="v2-dev", snapshot=snapshot, rows=rows)


def read_expanded_run(run, snapshot):
    if (run.get("dataset") != "v2-dev" or run.get("snapshot") != snapshot
            or not isinstance(run.get("rows"), dict) or not run["rows"]):
        raise ValueError("Expected an expanded development run with matching evidence and inputs")
    return run["rows"]


def passage_plan():
    return json.loads((HERE / "datasets/v2_dev_passages.json").read_text())


def select_passages(text, anchors):
    """Keep the introduction and the specified source passages, in page order."""
    positions = []
    for anchor in anchors:
        if not anchor or anchor not in text:
            raise ValueError("Public source changed. Recheck the selected passages.")
        positions.append(text.index(anchor))
    if not positions or len(text) <= 3000:
        return text[:3000]
    width = 1800 // len(positions) - 5
    parts = [text[:1200]]
    for position in sorted(positions):
        start = max(0, min(position - width // 3, len(text) - width))
        parts.append(text[start:start + width])
    return "\n...\n".join(parts)


def freeze(urls, fetch, *, passages=None):
    """Capture once per creator. Never send a claim, label or transcript to a source."""
    passages = passages or {}
    unique_urls = {u for group in urls.values() for u in group}
    if set(passages) - unique_urls:
        raise ValueError("Passage plan references sources outside the evidence manifest")

    def capture(url):
        reply = fetch(url)
        if not reply.get("ok") or len(reply.get("text", "").strip()) < 200:
            raise ValueError(f"Insufficient page text at {url}")
        return url, reply["text"]

    with ThreadPoolExecutor(4) as pool:
        texts = dict(pool.map(capture, sorted(unique_urls)))

    def excerpt(handle, url):
        if url in passages:
            return select_passages(texts[url], passages[url])
        return verifier._select_excerpt(texts[url], handle, max_chars=3000)[0]

    return {handle: {u: excerpt(handle, u) for u in group} for handle, group in urls.items()}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2))
    temp.replace(path)


def cost(usage):
    if any(type(u.get("cost")) not in (int, float) or not math.isfinite(u["cost"])
           or u["cost"] < 0 for u in usage):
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

    if saved and "no_draft" in saved:
        row = saved["no_draft"]
    else:
        row = pair(triage, pages, ask, judge, saved=saved, save_draft=save)
        if draft_file.exists():
            row.update(json.loads(draft_file.read_text()))
        else:
            # A failed attempt must stay identical across judges, including its cost.
            row["research_cost"] = cost(research_usage or [])
            write(draft_file, {"no_draft": row})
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


def render_grades(sheet, *, named_export=False):
    """Generate a standalone page with no verifier outputs or reference labels."""
    template = (HERE / "draft_review.html").read_text()
    payload = json.dumps(sheet).replace("<", r"\u003c")
    key = fingerprint(sheet)
    filename = key if named_export else "draft-grades"
    return (template.replace("/*KEY*/", key).replace("/*FILENAME*/", filename)
            .replace("/*SHEET*/", payload))


def verifier_effect(results, grades):
    """Count only drafts that passed research. Keep outages separate from rejections."""
    names = {"show": "approved", "silent": "rejected", "error": "error",
             "invalid": "invalid", "unverified_source": "unverified_source"}
    counts = {kind: dict.fromkeys(names.values(), 0) for kind in ("unsupported", "irrelevant", "useful")}
    for key, row in results.items():
        if row["alone"] != "show":
            continue
        grade = grades[key]
        kind = ("unsupported" if not grade["supported"] else
                "irrelevant" if not grade["relevant"] else "useful")
        counts[kind][names[row["verified"]]] += 1
    return counts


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
    conflicts = [k for k, g in grades.items() if truth[k].expected_action == "silent"
                 and g.get("supported") is True and g.get("relevant") is True]
    if conflicts:
        raise ValueError(f"Label conflict: review these silence cases before scoring: {conflicts}")
    metrics = {}
    for arm in ("alone", "verified"):
        metrics[arm] = score(list(results.values()), [truth[k].expected_action for k in results],
                             [grades.get(k, {}).get("supported") for k in results], arm,
                             relevant=[grades.get(k, {}).get("relevant") for k in results])
    metrics["verifier_effect"] = verifier_effect(results, grades)
    return metrics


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


def pilot_ids():
    return json.loads((HERE / "datasets/v2_dev_pilot.json").read_text())


def select_pilot(cases):
    ids = pilot_ids()
    by_id = {case[0]: case for case in cases}
    if len(ids) != len(set(ids)) or not set(ids) <= by_id.keys():
        raise ValueError("Review the pilot IDs against the current development data")
    return [by_id[key] for key in ids]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--grade-run", type=Path, help="Export blinded drafts or score completed grades")
    parser.add_argument("--grades", type=Path, help="Completed draft grade sheet")
    parser.add_argument("--decisions", type=Path, help="Current owner clip decisions")
    modes.add_argument("--freeze", action="store_true", help="Fetch the public development pages")
    modes.add_argument("--live", action="store_true", help="Paid OpenRouter run. Requires prior approval")
    parser.add_argument("--pilot", action="store_true", help="Use the pinned v2 development pilot")
    parser.add_argument("--v2", action="store_true", help="Use the full review pool for development")
    parser.add_argument("--shofo", type=Path, help="Pinned Shofo metadata for v2")
    parser.add_argument("--public-dir", type=Path, help="Private public clip directory for v2")
    parser.add_argument("--relationships", action="store_true", help="Use fictional relationship pairs only")
    parser.add_argument("--researcher", choices=CATALOG)
    parser.add_argument("--verifier", choices=CATALOG)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.pilot and (not args.v2 or args.freeze or args.grade_run):
        parser.error("--pilot selects v2 cases for preflight or live runs only")
    if args.relationships and (args.v2 or args.freeze or args.grade_run or args.grades or args.decisions):
        parser.error("Fictional cases are separate from real clip snapshots and scoring")
    if args.v2 and not (args.public_dir and args.shofo):
        parser.error("--v2 requires both --public-dir and --shofo")
    if not args.v2 and (args.public_dir or args.shofo):
        parser.error("Use --v2 for the expanded dataset")
    if args.grades and not args.grade_run:
        parser.error("--grades requires --grade-run")
    if (args.grades or (args.v2 and args.live)) and not args.decisions:
        parser.error("Provide current owner approvals via --decisions")
    directory = CACHE / "v2" if args.v2 else CACHE
    directory.mkdir(parents=True, exist_ok=True)
    snapshot = directory / "dev.json"
    if args.relationships:
        cases, data = relationship_cases()
    else:
        dev, heldout = review_pool(args.shofo, args.public_dir)
        if args.decisions:
            approved = reviewed(dev + heldout, json.loads(args.decisions.read_text()))
            dev = approved[:len(dev)]
        cases = [(r.id, r.stage1_input, r.ground_truth) for r in dev if r.stage1_input.should_investigate]
        urls = manifest(v2=args.v2)
        if args.freeze:
            if snapshot.exists():
                parser.error("Archive the existing snapshot before refreshing")
            data = freeze(urls, lambda u: verifier.fetch_url(u, timeout=20, max_chars=None),
                          passages=passage_plan() if args.v2 else None)
            if args.v2:
                snapshot_id(dev, urls, data)
            write(snapshot, data)
            print(f"Saved {len(data)} creator packets to {snapshot}")
            return
        if not snapshot.exists():
            parser.error("Run --freeze first")
        data = json.loads(snapshot.read_text())
    batch_id = snapshot_id(dev, urls, data) if args.v2 else fingerprint(data)
    if args.grade_run:
        run = json.loads(args.grade_run.read_text())
        if not args.v2 and run.get("dataset") == "v2-dev":
            parser.error("Expanded runs require --v2 and the full review pool")
        rows = read_expanded_run(run, batch_id) if args.v2 else run
        if args.grades:
            metrics = report(rows, dev, json.loads(args.grades.read_text()), data)
            if args.v2:
                metrics.update(eligible=len(cases), complete=len(rows) == len(cases))
            print(json.dumps(metrics, indent=2))
        else:
            path = directory / f"grades-{fingerprint(run)}.json"
            sheet = grade_sheet(rows, dev, data)
            if not path.exists():
                with path.open("x") as f:
                    json.dump(sheet, f, indent=2)
            page = path.with_suffix(".html")
            page.write_text(render_grades(sheet))
            print(page)
            print(path)
        return
    if args.pilot:
        cases = select_pilot(cases)
    if args.limit is not None and not 1 <= args.limit <= len(cases):
        parser.error("Invalid case limit")
    for _, triage, _ in cases:
        if not data.get(triage.handle):
            parser.error("Missing development evidence")
    if not args.live:
        selected = cases[:args.limit]
        handles = {t.handle for _, t, _ in selected}
        print(f"Offline preflight: {len(selected)} cases, {len(handles)} creators, snapshot {batch_id}")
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
        result = cached_pair(directory, triage, data[triage.handle], first, second,
                             transport(first, ru), transport(second, vu), ru, vu)
        results[case_id] = result
        print(case_id, result["alone"], result["verified"], flush=True)
        if "error" in (result["alone"], result["verified"]):
            break
    prefix = "fictional" if args.relationships else "run"
    run = expanded_run(results, batch_id) if args.v2 else results
    output = directory / f"{prefix}-{fingerprint(run)}.json"
    write(output, run)
    print(output)


if __name__ == "__main__":
    main()
