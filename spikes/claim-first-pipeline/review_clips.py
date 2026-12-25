"""Generate a private offline review page or validate the owner's exported decisions."""
import argparse
import hashlib
import json
from pathlib import Path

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


def render(records, added=()):
    data = entries(records)
    for item in data:
        item["added"] = item["id"] in added
    data.sort(key=lambda item: not item["added"])
    payload = json.dumps(data).replace("<", r"\u003c")
    return (HERE / "review_clips.html").read_text().replace("/*DATA*/", payload)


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
    errors = validate_dataset_splits(dev, heldout)
    if errors:
        raise ValueError(errors)
    return dev, heldout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path)
    parser.add_argument("--shofo", type=Path, help="Include provisional v2 rows from local metadata")
    parser.add_argument("--public-dir", type=Path, help="Include pinned public v2 proposals")
    args = parser.parse_args()
    dev, heldout = review_pool(args.shofo, args.public_dir)
    original = {r.id for split in ("dev", "heldout") for r in load_split(split)}
    CACHE.mkdir(exist_ok=True)
    prefix = "v2_" if args.shofo or args.public_dir else ""
    if args.decisions:
        approved = reviewed(dev + heldout, json.loads(args.decisions.read_text()))
        for split in ("dev", "heldout"):
            rows = [r.model_dump(mode="json") for r in approved if r.split == split]
            (CACHE / f"{prefix}reviewed_{split}.json").write_text(json.dumps(rows, indent=2))
        print(f"Validated {len(approved)} approvals. Reviewed copies saved in {CACHE}")
    else:
        path = CACHE / f"{prefix}review.html"
        path.write_text(render(dev + heldout, {r.id for r in dev + heldout} - original))
        print(path.resolve())


if __name__ == "__main__":
    main()
