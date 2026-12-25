"""Compare graded v2 runs offline, counting cached research and verification once."""
import argparse
import json
from pathlib import Path

import paired_eval as pe
from review_clips import review_pool, reviewed


def same_creator(rows, records, grades):
    """How often does each arm get every case right for creators with both labels?"""
    grouped = {}
    for record in records:
        if record.id in rows:
            grouped.setdefault(record.stage1_input.handle, []).append(
                (record.id, record.ground_truth.expected_action))
    mixed = [group for group in grouped.values() if len({target for _, target in group}) == 2]

    def correct(key, target, arm):
        if rows[key][arm] != target:
            return False
        return target == "silent" or (grades[key]["supported"] and grades[key]["relevant"])

    counts = {"creators": len(mixed)}
    for arm in ("alone", "verified"):
        counts[arm + "_all_correct"] = sum(
            all(correct(key, target, arm) for key, target in group) for group in mixed)
    return counts


def compare(entries, records, pages):
    """All pairs need the same cases. Verifiers of one researcher share drafts and grades."""
    eligible = {r.id for r in records if r.stage1_input.should_investigate}
    if not entries or not entries[0][0]:
        raise ValueError("Supply nonempty graded runs")
    cases = set(entries[0][0])
    researchers, pairs, references, charges, attempts = {}, [], {}, {}, {}
    seen = set()
    for rows, grades in entries:
        if set(rows) != cases:
            raise ValueError("Use identical cases for every pair")
        models = {(r["researcher"], r["verifier"]) for r in rows.values()}
        if len(models) != 1 or seen & models:
            raise ValueError("Expected one distinct model pair per run")
        seen.update(models)
        researcher, verifier = next(iter(models))
        metrics = pe.report(rows, records, grades, pages)
        for key, row in rows.items():
            research_id = row["research_id"]
            shared = pe.fingerprint([research_id, row["alone"], row["draft"], row["research_cost"],
                                     row["research_ms"], grades.get(key)])
            if references.setdefault((researcher, key), shared) != shared:
                raise ValueError(f"Research or grades differ for case {key}")
            attempt = (researcher, row["input_id"], row["evidence_id"], shared)
            if attempts.setdefault(research_id, attempt) != attempt:
                raise ValueError("One research ID refers to inconsistent attempts")
            charges[(research_id, None)] = row["research_cost"]
            price = row["verifier_cost"]
            if charges.setdefault((research_id, verifier), price) != price:
                raise ValueError("Conflicting costs for a cached verification")
        researchers[researcher] = metrics["alone"]
        pairs.append(dict(researcher=researcher, verifier=verifier, **metrics["verified"],
                          verifier_effect=metrics["verifier_effect"],
                          same_creator=same_creator(rows, records, grades)))
    return dict(cases=len(cases), eligible=len(eligible), complete=cases == eligible,
                case_fingerprint=pe.fingerprint(sorted(cases)),
                cost_usd=pe.cost([{"cost": v} for v in charges.values()]),
                researchers=researchers, pairs=pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--public-dir", type=Path, required=True)
    parser.add_argument("--shofo", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--entry", nargs=2, type=Path, action="append", required=True,
                        metavar=("RUN", "GRADES"))
    args = parser.parse_args()
    dev, heldout = review_pool(args.shofo, args.public_dir)
    approved = reviewed(dev + heldout, json.loads(args.decisions.read_text()))
    packets = json.loads((pe.CACHE / "v2/dev.json").read_text())
    snapshot = pe.snapshot_id(dev, pe.manifest(v2=True), packets)
    entries = [(pe.read_expanded_run(json.loads(run.read_text()), snapshot),
                json.loads(grades.read_text())) for run, grades in args.entry]
    report = compare(entries, approved[:len(dev)], packets)
    print(json.dumps(dict(snapshot=snapshot, **report), indent=2))


if __name__ == "__main__":
    main()
