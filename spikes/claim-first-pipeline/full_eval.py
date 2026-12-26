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


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--public-dir", type=Path, required=True)
    parser.add_argument("--shofo", type=Path, required=True)
    parser.add_argument("--decisions", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--freeze-heldout", action="store_true", help="Fetch held-out public pages once")
    args = parser.parse_args()
    if args.freeze_heldout:
        _, heldout = review_pool(args.shofo, args.public_dir)
        freeze_heldout(heldout, lambda u: pe.verifier.fetch_url(u, timeout=20, max_chars=None))
        return
    pools = load_pools(args.shofo, args.public_dir, args.decisions)
    summary = {s:dict(**routing(records), snapshot=key, creators=len(pages))
               for s, (records, pages, key) in pools.items()}
    summary.update(models=list(pe.CATALOG), baselines=len(pe.CATALOG), pairs=len(pe.CATALOG)**2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
