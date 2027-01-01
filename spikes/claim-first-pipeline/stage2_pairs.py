"""Compare researcher and verifier pairs, and each researcher on its own (PRA-58). Offline and free.

    python3 stage2_pairs.py --labels .cache/labels.json --runs .cache/*_*.jsonl --sheet .cache/sheet.json
    python3 stage2_pairs.py --labels .cache/labels.json --runs .cache/*_*.jsonl --grades .cache/grades.json

    python3 stage2_pairs.py --labels .cache/labels.json --runs .cache/*_*.jsonl --steps .cache/steps.json

--steps says at which step each badge was lost or wrongly let through. It needs no grades, so it does not see a badge
that shows but says something wrong. Labels may also have "tie" and "claim", "yes" or "no", for what should show.
Without those it goes by "badge" alone, and lists both halves when nothing showed.

The runs come from e2e_compare.py with --verifier. The sheet lists every different note once, without saying which models
wrote or approved it, or that any was rejected. Grades are {"note key": "good", "partly" or "off"}.
Everything here is private: keep it in .cache.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

from e2e_compare import NO_VERIFIER, good_rows

GRADES = ("good", "partly", "off")
Runs = dict[tuple[str, str], dict[str, dict[str, Any]]]


def note(row: dict[str, Any]) -> dict[str, Any] | None:
    """What the viewer would see, or None for silence."""
    if row["lead"] == "none":
        return None
    verdict = row["verdict"]
    claim = verdict["claim_context"]
    shown: dict[str, Any] = {"clip": row["n"], "leads": row["lead"]}
    if claim:
        shown["claim"] = {k: claim[k] for k in ("badge", "takeaway", "finding")}
        shown["claim"]["sources"] = sorted(r["url"] for r in claim["receipts"])
    if verdict["level"]:
        shown["tie"] = {"badge": verdict["badge"], "takeaway": verdict["takeaway"], "strong": verdict["tie_is_strong"],
                        "sources": sorted(r["url"] for r in verdict["receipts"])}
    return shown


def key(shown: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:12]


def _researcher(row: dict[str, Any]) -> str:
    """The researcher, with the models of other steps where they differ."""
    name = row["model"]
    if row.get("claims_model") not in (None, name):
        name += f", claims: {row['claims_model']}"
    return name + (f", tie decision: {row['rater']}" if row.get("rater") else "")


# Which step to blame when a half that should show did not. "search or research" needs a look at the saved pages:
# if they hold the fact, the model missed it.
LOST_AT = {
    "silent": "search or research", "no_note_needed": "search or research", "checks_out": "search or research", "only_opinions": "search or research", "not_enough_evidence": "search or research",
    "skipped": "search or research", "not_relevant": "research", "incomplete_draft": "writing",
    "rejected": "verifier", "verify_error": "service",
}


def failures(row: dict[str, Any], label: dict[str, str]) -> list[dict[str, Any]]:
    """The first step that went wrong for the tie and for the claims, if any."""
    common = {"n": row["n"], "trace": row.get("trace")}
    if row.get("stage1", True) is not True:
        if label.get("look_up") != "yes":
            return []
        return [{**common, "about": "both", "step": "service" if row["stage1"] is None else "stage 1", "why": row.get("stage1_why")}]
    found = []
    for half in ("tie", "claim"):
        saved = (row.get("halves") or {}).get(half) or {}
        outcome = saved.get("outcome")
        hidden = half == "tie" and outcome == "shown" and row.get("tie_strength") == "background"
        showed = not hidden and outcome in ("shown", "defensible", "evidence_split")
        wanted = label.get(half)
        if wanted not in ("yes", "no"):
            # Only a badge label. With one half shown, nobody has said that the other should have been.
            wanted = "no" if label.get("badge") == "no" else "yes" if label.get("badge") == "yes" and row["lead"] == "none" else None
        if wanted == "yes" and not showed:
            step = "tie decision" if hidden else LOST_AT.get(outcome, "service")
        elif wanted == "no" and showed:
            step = "tie decision" if half == "tie" else "research"
        else:
            continue
        found.append({**common, "about": half, "step": step, "why": outcome, "wanted": wanted,
                      "draft": saved.get("draft"), "reason": saved.get("verification_reason")})
    return found


def steps(runs: Runs, labels: dict[str, dict[str, str]]) -> dict[str, Any]:
    """How many badges each setup got wrong at each step, and every case with its draft and Langfuse trace."""
    setups, every = [], []
    for (researcher, checker), rows in runs.items():
        mine = [{"clip": clip, "researcher": researcher, "verifier": checker, **f}
                for clip, r in rows.items() if clip in labels for f in failures(r, labels[clip])]
        counts = collections.Counter(f"{f['about']}: {f['step']}" for f in mine)
        setups.append({"researcher": researcher, "verifier": checker, **counts})
        every += mine
    return {"setups": setups, "failures": every}


def load(paths: list[Path]) -> Runs:
    runs: Runs = {}
    for path in paths:
        rows = good_rows(path)
        pairs = {(_researcher(r), r["verifier"]) for r in rows.values()}
        if len(pairs) != 1 or pairs & set(runs):
            raise ValueError(f"{path.name} must hold one pair that no other file has")
        runs[pairs.pop()] = rows
    return runs


def sheet(runs: Runs) -> list[dict[str, Any]]:
    """Every different note once, in an order that gives nothing away."""
    notes = {key(shown): shown for rows in runs.values() for r in rows.values() if (shown := note(r))}
    return [{"key": k, **notes[k]} for k in sorted(notes)]


def compare(runs: Runs, labels: dict[str, dict[str, str]], grades: dict[str, str]) -> dict[str, Any]:
    """One line per pair, over the clips that every pair finished and that have a badge label."""
    if bad := set(grades.values()) - set(GRADES):
        raise ValueError(f"Unknown grades: {sorted(bad)}")
    labelled = {clip for clip, label in labels.items() if label.get("badge") in ("yes", "no")}
    everywhere = set.intersection(*(set(rows) for rows in runs.values()))
    clips = sorted(everywhere & labelled)

    def judged(pair: tuple[str, str], clip: str) -> str:
        """Silence, a grade, or "unwanted" for any note on a clip that should have none."""
        shown = note(runs[pair][clip])
        if shown is None:
            return "silent"
        if labels[clip]["badge"] == "no":
            return "unwanted"
        if key(shown) not in grades:
            raise ValueError(f"Note {key(shown)} has no grade")
        return grades[key(shown)]

    wanted = sum(labels[c]["badge"] == "yes" for c in clips)
    lines = []
    for researcher, checker in runs:
        pair, alone = (researcher, checker), (researcher, NO_VERIFIER)
        got = {c: judged(pair, c) for c in clips}
        line: dict[str, Any] = {
            "researcher": researcher, "verifier": checker,
            **{g: list(got.values()).count(g) for g in (*GRADES, "unwanted")},
            "missed": sum(got[c] == "silent" for c in clips if labels[c]["badge"] == "yes")}
        rows = [runs[pair][c] for c in clips]
        cost, seconds = [r["cost"] for r in rows], [r["seconds"] - r["waited"] for r in rows]
        if checker != NO_VERIFIER and alone in runs:
            before = {c: judged(alone, c) for c in clips}
            line["bad_stopped"] = sum(before[c] in ("off", "unwanted") and got[c] in ("silent", "good") for c in clips)
            line["good_lost"] = sum(before[c] == "good" and got[c] != "good" for c in clips)
            # Its drafts were made in the other run, so that time and money count here too.
            cost = [a + runs[alone][c]["cost"] for a, c in zip(cost, clips)]
            seconds = [a + runs[alone][c]["seconds"] - runs[alone][c]["waited"] for a, c in zip(seconds, clips)]
        line["dollars_per_clip"] = round(statistics.mean(cost), 5) if clips else None
        line["typical_seconds"] = round(statistics.median(seconds), 1) if clips else None
        timed: dict[str, list[float]] = collections.defaultdict(list)
        for clip in clips:
            # Saved drafts were timed in the run that made them. This run's own times win.
            for step, took in {**runs.get(alone, {}).get(clip, {}).get("step_sec", {}), **runs[pair][clip].get("step_sec", {})}.items():
                timed[step].append(took)
        line["step_seconds"] = {step: round(statistics.median(took), 1) for step, took in timed.items()}
        lines.append(line)
    lines.sort(key=lambda x: (-x["good"], x["off"] + x["unwanted"], x["missed"]))
    seen = set().union(*(set(rows) for rows in runs.values()))
    return {"clips": len(clips), "badge_wanted": wanted, "not_finished_by_every_pair": len((seen & labelled) - everywhere),
            "pairs": lines}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--labels", type=Path, required=True, help='{"clip id": {"look_up": "yes", "badge": "yes" or "no"}}')
    parser.add_argument("--runs", type=Path, nargs="+", required=True)
    to_do = parser.add_mutually_exclusive_group(required=True)
    to_do.add_argument("--sheet", type=Path, help="Write the notes to grade")
    to_do.add_argument("--grades", type=Path, help="Compare the pairs")
    to_do.add_argument("--steps", type=Path, help="Say at which step each badge went wrong")
    args = parser.parse_args()
    runs = load(args.runs)
    if args.sheet:
        args.sheet.write_text(json.dumps(sheet(runs), ensure_ascii=False, indent=1))
    elif args.steps:
        report = steps(runs, json.loads(args.labels.read_text()))
        args.steps.write_text(json.dumps(report, ensure_ascii=False, indent=1))
        print(json.dumps(report["setups"], indent=1))
    else:
        print(json.dumps(compare(runs, json.loads(args.labels.read_text()), json.loads(args.grades.read_text())), indent=1))


if __name__ == "__main__":
    main()
