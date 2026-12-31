"""Full Phase 1 comparison on disjoint development and held-out inputs."""
import argparse
from collections import Counter
import json
from pathlib import Path

import paired_eval as pe
from review_clips import review_pool, reviewed

ROOT = pe.CACHE / "v2"


def heldout_manifest():
    return json.loads((pe.HERE / "datasets/v2_heldout_evidence_urls.json").read_text())


def freeze_heldout(records, fetch):
    path = ROOT / "heldout.json"
    if path.exists():
        raise ValueError("Archive existing held-out evidence before refreshing")
    urls = heldout_manifest()
    pages = pe.freeze(urls, fetch, passages={"https://drgundry.com/about/": ["I launched Gundry MD"]})
    pe.snapshot_id(records, urls, pages, split="heldout")
    ROOT.mkdir(parents=True, exist_ok=True)
    pe.write(path, pages)


def load_pools(shofo, public_dir, decisions=None):
    dev, heldout = review_pool(shofo, public_dir)
    if decisions:
        approved = reviewed(dev + heldout, json.loads(decisions.read_text()))
        dev, heldout = approved[:len(dev)], approved[len(dev):]
    pools = {}
    for split, records, urls in (("dev", dev, pe.manifest(v2=True)),
                                  ("heldout", heldout, heldout_manifest())):
        path = ROOT / f"{split}.json"
        if not path.exists():
            raise ValueError(f"Freeze {split} evidence first")
        pages = json.loads(path.read_text())
        pools[split] = records, pages, pe.snapshot_id(records, urls, pages, split=split)
    return pools


def routing(records):
    """Replay every fixed skip through the app's local no-research branch."""
    def unexpected(*args, **kwargs):
        raise ValueError("A skip attempted to enter research or verification")

    skips = Counter()
    for record in records:
        t = record.stage1_input
        if t.should_investigate:
            continue
        result = pe.option_c.run_option_c(t, run_research_fn=unexpected, verify_fn=unexpected)
        if result["outcome"] != "silent" or result["shown"]:
            raise ValueError("A fixed skip produced a finding")
        skips[t.trigger_reason] += 1
    return dict(clips=len(records), stage2=len(records)-sum(skips.values()), skips=dict(skips))


def model_pairs():
    return [(a.model, b.model) for a in pe.CATALOG.values() for b in pe.CATALOG.values()]


def require_complete(records, runs):
    eligible = {r.id for r in records if r.stage1_input.should_investigate}
    if not eligible or set(runs) != set(model_pairs()):
        raise ValueError("Full comparison requires all catalog pairs")
    for pair, rows in runs.items():
        if set(rows) != eligible or any((r["researcher"], r["verifier"]) != pair for r in rows.values()):
            raise ValueError("Missing cases or wrong models in a full comparison")


def scripted(first, second, pages, ru, vu):
    """Local replies exercise the actual tool loops without making requests."""
    from phase1_plan import tool
    urls = list(pages)[:2]
    research = iter([tool("web_search", query="fixture"),
                     tool("submit_finding", level=3, badge="Fixture founder",
                          takeaway="The example firm was founded by the speaker.",
                          receipts=[dict(url=u) for u in urls])])
    checks = iter([tool("search_page", url=u) for u in urls] + [{"content": '{"details": [{"words": "x", "page_says": "x"}], "supported":true}'}])
    return lambda *_: next(research), lambda *_: next(checks)


def live_transport(first, second, pages, ru, vu):
    def transport(model, usage):
        def chat(messages, tools):
            return pe.llm.chat_with_tools("openrouter", model, messages, tools,
                                          wait_for_quota=False, usage=usage, isolate_route=True)
        return chat
    return transport(first, ru), transport(second, vu)


def run_matrix(records, pages, directory, transport):
    if transport is not scripted and not all(r.ground_truth.human_reviewed for r in records):
        raise ValueError("Review all records before inference")
    runs = {}
    for first, second in model_pairs():
        rows = {}
        for record in records:
            triage = record.stage1_input
            if not triage.should_investigate:
                continue
            packet = pages[triage.handle]
            ru, vu = [], []
            ask, judge = transport(first, second, packet, ru, vu)
            row = pe.cached_pair(directory, triage, packet, first, second, ask, judge, ru, vu)
            if transport is scripted and (row["alone"], row["verified"]) != ("show", "show"):
                raise ValueError("Scripted comparison failed")
            if transport is not scripted and (ru or vu) and (
                    "error" in (row["alone"], row["verified"]) or pe.cost(ru + vu) is None):
                raise RuntimeError("New service error or missing usage. Inspect cached attempt before resuming.")
            rows[record.id] = row
        runs[first, second] = rows
    require_complete(records, runs)
    return runs


def save_run(directory, split, snapshot, records, pages, runs):
    """Save model outputs privately and export a single blind sheet per distinct draft set."""
    require_complete(records, runs)
    directory.mkdir(parents=True, exist_ok=True)
    sheets = {}
    for rows in runs.values():
        sheet = pe.grade_sheet(rows, records, pages)
        sheets[pe.fingerprint(sheet)] = sheet
    for key, sheet in sheets.items():
        page = pe.render_grades(sheet, named_export=True)
        (directory / f"{key}.html").write_text(page)
    pe.write(directory / "run.json", dict(split=split, snapshot=snapshot, runs=list(runs.values())))


def score_run(directory, split, snapshot, records, pages, grade_dir):
    from comparison_grid import compare
    data = json.loads((directory / "run.json").read_text())
    if data["split"] != split or data["snapshot"] != snapshot:
        raise ValueError("Split, inputs or evidence changed")
    runs = {}
    for rows in data["runs"]:
        if not rows:
            raise ValueError("Empty model run")
        row = next(iter(rows.values()))
        key = row["researcher"], row["verifier"]
        if key in runs:
            raise ValueError("Duplicate model pair")
        runs[key] = rows
    require_complete(records, runs)
    entries = []
    for rows in runs.values():
        sheet = pe.grade_sheet(rows, records, pages)
        grades = json.loads((grade_dir / f"{pe.fingerprint(sheet)}.json").read_text()) if sheet else {}
        entries.append((rows, grades))
    return compare(entries, records, pages)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--public-dir", type=Path, required=True)
    parser.add_argument("--shofo", type=Path, required=True)
    parser.add_argument("--decisions", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--freeze-heldout", action="store_true", help="Fetch held-out public pages once")
    mode.add_argument("--rehearse", action="store_true", help="Exercise every pair locally with scripted replies")
    mode.add_argument("--live-all", action="store_true", help="Paid full run. Requires separate cost approval")
    mode.add_argument("--score", type=Path, help="Directory containing completed blind grade exports")
    args = parser.parse_args()
    if (args.live_all or args.score) and not args.decisions:
        parser.error("Full inference and scoring require current approvals for every clip")
    if args.freeze_heldout:
        _, heldout = review_pool(args.shofo, args.public_dir)
        freeze_heldout(heldout, lambda u: pe.verifier.fetch_url(u, timeout=20, max_chars=None))
        return
    pools = load_pools(args.shofo, args.public_dir, args.decisions)
    summary = {s:dict(**routing(records), snapshot=key, creators=len(pages))
               for s, (records, pages, key) in pools.items()}
    summary.update(models=list(pe.CATALOG), baselines=len(pe.CATALOG), pairs=len(pe.CATALOG)**2)
    if args.live_all and not pe.llm.has_key("openrouter"):
        parser.error("OpenRouter credentials required")
    batch = pe.fingerprint([summary, model_pairs()])
    base = ROOT / "full" / batch
    summary["batch"] = batch
    for split, (records, pages, snapshot) in pools.items():
        if args.rehearse:
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as tmp:
                runs = run_matrix(records, pages, Path(tmp), scripted)
                summary[split]["scripted_pairs"] = sum(len(rows) for rows in runs.values())
                summary[split]["scripted_drafts"] = len({r["research_id"] for rows in runs.values()
                                                          for r in rows.values()})
        if args.live_all:
            runs = run_matrix(records, pages, ROOT, live_transport)
            save_run(base / split, split, snapshot, records, pages, runs)
            summary[split]["private_grading_directory"] = str(base / split)
        if args.score:
            summary[split]["comparison"] = score_run(base / split, split, snapshot, records, pages, args.score)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
