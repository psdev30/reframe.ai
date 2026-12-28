"""Generate a private review page with optional online players or validate the owner's exported decisions."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from real_clips_dataset import load_split, validate_dataset_splits

HERE = Path(__file__).parent
CACHE = HERE / ".cache"


def entries(records):
    items = []
    for record in records:
        data = record.model_dump(mode="json")
        version = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        items.append(dict(data, version=version))
    return items


def player_url(platform, post_url):
    """Build only official player URLs from public post IDs. Keep IDs as strings."""
    try:
        url = urlsplit(post_url)
    except ValueError:
        return None
    parts = url.path.strip("/").split("/")
    if url.scheme != "https" or url.query or url.fragment or len(parts) != 3:
        return None
    account, kind, code = parts
    if not account or not code or not code.isascii():
        return None
    if (platform == "instagram" and url.netloc == "www.instagram.com" and kind == "reel"
            and all(c.isalnum() or c in "-_" for c in code)):
        return f"https://www.instagram.com/reel/{code}/embed/"
    if (platform == "tiktok" and url.netloc == "www.tiktok.com" and kind == "video"
            and account.startswith("@") and code.isdecimal()):
        return (f"https://www.tiktok.com/player/v1/{code}"
                "?autoplay=0&rel=0&description=0&music_info=0")
    return None


def explanation(item, notes):
    """Use only the proposal on this record and commentary for its exact version."""
    truth = item["ground_truth"]
    if item["stage1_input"]["trigger_reason"] == "in_post_disclosure":
        return "The post already discloses a promotion. Check that the disclosure covers this recommendation."
    if not truth["expected_stage1"]:
        return "The dataset found no claim here that calls for a relationship check."
    if truth["expected_action"] == "silent":
        return "The claim warrants a check. The evidence so far establishes no relevant relationship."
    note = notes.get(item["id"])
    if note and note["version"] == item["version"]:
        return note["why"]
    return "Check whether the proposed relationship below matters to this claim."


def render(records, added=(), *, evidence=None, heldout_evidence=None, reframe=None):
    notes = json.loads((HERE / "datasets/review_relevance.json").read_text())
    data = entries(records)
    for item in data:
        item["why"] = explanation(item, notes)
        item["added"] = item["id"] in added
        answer = (reframe or {}).get(item["id"])  # Added after the version, so earlier reviews still count.
        if answer:
            digest = hashlib.sha256(json.dumps(answer, sort_keys=True).encode()).hexdigest()
            item["reframe"] = dict(answer, version=digest)
        clip = item["clip"]
        item["player_url"] = player_url(clip["platform"], clip["post_url"])
        triage = item["stage1_input"]
        packets = evidence if item["split"] == "dev" else heldout_evidence
        if packets and triage["should_investigate"]:
            item["evidence"] = packets[triage["handle"]]
    data.sort(key=lambda item: not item["added"])
    payload = json.dumps(data).replace("<", r"\u003c")
    return (HERE / "review_clips.html").read_text().replace("/*DATA*/", payload)


def drafts(records):
    """The drafted Stage 2 answer for each clip the dataset says to check. Unchecked statements about real people,
    so the hosted page, which anyone can open, never contains them. They go in its owner-only database instead."""
    notes = json.loads((HERE / "datasets/review_relevance.json").read_text())
    result = {}
    for item in entries(records):
        truth = item["ground_truth"]
        if not truth["expected_stage1"]:
            continue
        show = truth["expected_action"] == "show"
        result[item["id"]] = {
            "version": item["version"], "show": show, "why": explanation(item, notes),
            "tie": truth["relevant_tie_summary"] if show else "",
            "sources": [{"title": s["title"], "url": s["url"]} for s in truth["verified_sources"]] if show else [],
        }
    return result


def render_stage1(records, guesses, hosted=False):
    """The page that asks whether a clip is worth looking up and, if so, whether a badge should show. `guesses` holds a model's answers by clip ID.
    `hosted` makes the version for a private Claude page, which saves labels online but cannot embed videos."""
    data = [{
        "id": item["id"], "version": item["version"], "handle": item["clip"]["platform_handle"],
        "platform": item["clip"]["platform"], "date": item["clip"]["upload_date"],
        "caption": item["clip"]["caption"], "speech": item["clip"]["transcript"],
        "post_url": item["clip"]["post_url"],
        "player_url": player_url(item["clip"]["platform"], item["clip"]["post_url"]),
        # Only to read decisions from the older page.
        "drafted": item["ground_truth"]["expected_stage1"],
        "draftedBadge": item["ground_truth"]["expected_action"] == "show",
        "guess": guesses.get(item["id"]),
    } for item in entries(records)]
    payload = json.dumps(data).replace("<", r"\u003c")
    html = (HERE / "stage1_review.html").read_text(encoding="utf-8")
    if hosted:
        html = "".join(line for line in html.splitlines(True) if "Content-Security-Policy" not in line)
        html = html.replace("const HOSTED=false", "const HOSTED=true")
    saved = json.dumps({} if hosted else drafts(records)).replace("<", r"\u003c")
    return html.replace("/*DRAFTS*/{}", saved).replace("/*DATA*/", payload)


def reviewed(records, decisions):
    if not isinstance(decisions, dict) or set(decisions) != {r.id for r in records}:
        raise ValueError("Review file must cover exactly the current clips.")
    result = []
    for row, record in zip(entries(records), records):
        choice = decisions[row["id"]]
        if (not isinstance(choice, dict) or choice.get("version") != row["version"]
                or choice.get("decision") != "approve"
                or choice.get("initial") not in ("show", "silent", "skip", "unsure")):
            raise ValueError(f"Missing, flagged or outdated decision for {record.id}")
        copy = record.model_copy(deep=True)
        copy.ground_truth.human_reviewed = True
        result.append(copy)
    return result


def revise_proposals(records, split):
    """Apply source corrections only to the named proposals in the expanded pool."""
    by_id = {r.id: r for r in records}
    for change in json.loads((HERE / f"datasets/v2_{split}_revisions.json").read_text()):
        for case_id in change["ids"]:
            record = by_id.get(case_id)
            if record is None:
                continue
            truth = record.ground_truth
            if (record.stage1_input.handle != change["creator"] or record.split != split
                    or truth.expected_action != "show" or truth.human_reviewed):
                raise ValueError(f"Recheck {split} revision for {case_id}")
            record.ground_truth = type(truth).model_validate({
                **truth.model_dump(),
                "relevant_tie_summary": change["summary"],
                "rationale": change["rationale"],
                "verified_sources": change.get("sources", truth.verified_sources),
                "expected_org_aliases": change.get("aliases", truth.expected_org_aliases),
                "tie_category": change.get("category", truth.tie_category),
            })


def review_pool(shofo=None, public_dir=None):
    """Build the identical ordered splits for private review and paired evaluation."""
    dev, heldout = load_split("dev"), load_split("heldout")
    if shofo:
        from shofo_review import load_proposals
        for record in load_proposals(shofo):
            (dev if record.split == "dev" else heldout).append(record)
    if public_dir:
        from public_clips import load_public
        for record in load_public(public_dir):
            (dev if record.split == "dev" else heldout).append(record)
    if shofo and public_dir:
        revise_proposals(dev, "dev")
        revise_proposals(heldout, "heldout")
    errors = validate_dataset_splits(dev, heldout)
    if errors:
        raise ValueError(errors)
    return dev, heldout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path)
    parser.add_argument("--shofo", type=Path, help="Include provisional v2 rows from local metadata")
    parser.add_argument("--public-dir", type=Path, help="Include pinned public v2 proposals")
    parser.add_argument("--evidence", type=Path, help="Include the expanded development excerpts with each proposal")
    parser.add_argument("--heldout-evidence", type=Path, help="Include the separate held-out excerpts")
    parser.add_argument("--reframe", type=Path, help="Show Reframe's real answers, saved by grade_clips.py")
    parser.add_argument("--stage1", type=Path, help="Make the page that labels both stages: is each clip worth "
                        "looking up, and should a badge show, beside a model's answers in this file")
    parser.add_argument("--hosted", action="store_true", help="With --stage1: make the version for a Claude page, and save the "
                        "Stage 2 drafts separately for its owner-only database (document drafts/all)")
    args = parser.parse_args()
    if args.heldout_evidence and not args.evidence:
        parser.error("--heldout-evidence requires --evidence")
    if args.evidence and (args.decisions or not args.shofo or not args.public_dir):
        parser.error("--evidence is for generating the full v2 review page")
    dev, heldout = review_pool(args.shofo, args.public_dir)
    original = {r.id for split in ("dev", "heldout") for r in load_split(split)}
    CACHE.mkdir(exist_ok=True)
    if args.stage1:
        path = CACHE / ("stage1_hosted.html" if args.hosted else "stage1_review.html")
        path.write_text(render_stage1(dev + heldout, json.loads(args.stage1.read_text()), args.hosted), encoding="utf-8")
        if args.hosted:
            (CACHE / "stage2_drafts.json").write_text(json.dumps(drafts(dev + heldout)), encoding="utf-8")
        print(path.resolve())
        return
    prefix = "v2_" if args.shofo or args.public_dir else ""
    if args.decisions:
        approved = reviewed(dev + heldout, json.loads(args.decisions.read_text()))
        for split in ("dev", "heldout"):
            rows = [r.model_dump(mode="json") for r in approved if r.split == split]
            (CACHE / f"{prefix}reviewed_{split}.json").write_text(json.dumps(rows, indent=2))
        print(f"Validated {len(approved)} approvals. Reviewed copies saved in {CACHE}")
    else:
        path = CACHE / f"{prefix}review.html"
        evidence = None
        if args.evidence:
            from paired_eval import manifest, snapshot_id
            evidence = json.loads(args.evidence.read_text())
            print("Development fingerprint", snapshot_id(dev, manifest(v2=True), evidence))
        final_pages = None
        if args.heldout_evidence:
            from full_eval import heldout_manifest
            final_pages = json.loads(args.heldout_evidence.read_text())
            print("Held-out fingerprint", snapshot_id(heldout, heldout_manifest(), final_pages, split="heldout"))
        path.write_text(render(dev + heldout, {r.id for r in dev + heldout} - original,
                               evidence=evidence, heldout_evidence=final_pages,
                               reframe=json.loads(args.reframe.read_text()) if args.reframe else None))
        print(path.resolve())


if __name__ == "__main__":
    main()
