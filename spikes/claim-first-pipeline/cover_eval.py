"""PRA-55. Public cover topics only. No Instagram client, captions or transcripts."""

import json
from pathlib import Path

import review_eval as r

# Manually summarized artwork, indexed from 1 in the frozen profile grid.
# None means too little context to name a topic. No guessed speech.
TOPICS = {
    "drmarkhyman": (
        "Mark Hyman",
        "health_pharma",
        [
            None,
            "Causes of thyroid disorders",
            "Nutrition as medical treatment",
            "Hybrid crops in the food supply",
            "Comparing isolation and tobacco health risks",
            "Causes of acne",
        ],
    ),
    "daveramsey": (
        "Dave Ramsey",
        "finance_crypto",
        [
            "Financial strain despite high income",
            "Other people profiting from personal spending",
            None,
            "Planning financial goals for 2027",
            "Financial mistakes in early adulthood",
            "Monthly budgeting shortfalls",
        ],
    ),
    "aclu_nationwide": (
        "American Civil Liberties Union",
        "politics_policy",
        [
            "Dispute over a debate involving Flock",
            None,
            None,
            "Head Start enrollment",
            "Deaths in immigration detention during 2026",
            "Congressional discussion of US human rights abuses",
        ],
    ),
    "reasonmagazine": (
        "Reason Magazine",
        "politics_policy",
        [
            "Lawsuit over airfield criticism",
            "Postal service surveillance concerns",
            "Socialism and poverty",
            "University compelled speech",
            "Police shooting of a pet animal",
            "Behind the scenes of producing a popular video",
        ],
    ),
    "natgeo": (
        "National Geographic",
        "general_claim",
        [
            "Wildlife portrait of a reindeer",
            "Reintroduction of threatened birds",
            "Sea turtle hatchling facing seabirds",
            "Snowy forest scenery",
            "Child doing a science experiment",
            "Seasonal differences in daylight",
        ],
    ),
    "reuters": (
        "Reuters",
        "general_claim",
        [
            "Ballet performance",
            None,
            "Film awards appearance",
            "US diplomatic photo opportunity",
            None,
            None,
        ],
    ),
    "sportscenter": (
        "SportsCenter",
        "sports_entertainment",
        [
            "Obstacle course stunt",
            "Holiday costume skit",
            "Press conference confrontation",
            "Christmas prank on a grandparent",
            "Championship football play",
            "Basketball collision highlight",
        ],
    ),
    "theonion": (
        "The Onion",
        "sports_entertainment",
        [
            "Publisher membership promotion",
            "Satirical chatbot cooking joke",
            "Satirical winter weather map",
            None,
            "Gift subscription pitch",
            "Profile of Jeffrey Epstein",
        ],
    ),
    "newheightshow": (
        "New Heights",
        "sports_entertainment",
        [
            "Album announcement",
            None,
            "Banter about Jason Kelce",
            "Movie parents discussion",
            "Sports discussion about draws",
            "Holiday ornament banter",
        ],
    ),
}


def cases():
    grids = json.loads(Path(__file__).with_name("pra55-reels.json").read_text())
    urls = {key.rstrip("/").split("/")[-1]: v for key, v in grids.items()}
    for handle, (name, domain, topics) in TOPICS.items():
        for position, topic in enumerate(topics, 1):
            if topic:
                yield dict(
                    id=f"{handle}-{position}",
                    handle=handle,
                    name=name,
                    topic=topic,
                    domain=domain,
                    url=urls[handle][position - 1],
                )


def public_row(row):
    return dict(case=row["case"], arm=row["arm"], model=r.f.MODEL, result=row["result"])


def export(paths, destination):
    rows = [
        public_row(row)
        for path in paths
        for row in map(json.loads, path.read_text().splitlines())
    ]
    r.paired(
        rows
    )  # Refuse duplicate cells, preserve incomplete cases for the audit trail.
    with destination.open("x") as output:
        for row in rows:
            print(json.dumps(row), file=output)


def audit_original(path, output):
    # The stricter verifier sees only what the original receipts actually contain.
    from unittest.mock import patch

    with patch.object(r, "cases", cases):
        r.audit(path, output, model="openai/gpt-oss-20b")


if __name__ == "__main__":
    import argparse
    from unittest.mock import patch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["collect", "audit", "export"])
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.command == "collect":
        with patch.object(r, "cases", cases):
            r.collect(args.paths[0])
    elif not args.out:
        parser.error("missing --out")
    elif args.command == "export":
        export(args.paths, args.out)
    else:
        audit_original(args.paths[0], args.out)
