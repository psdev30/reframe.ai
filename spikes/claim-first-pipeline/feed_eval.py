"""PRA-55. Single-process experiment. No Instagram connection or production changes."""

import argparse
import json
import os
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import llm
import registries
import stage2
from schemas import Stage1TriageOutput

# Invented scenarios, never attributed quotations. Only the synthetic topic goes to Stage 2.
CASES = [
    dict(
        id="policy",
        handle="uschamber",
        name="U.S. Chamber of Commerce",
        domain="politics_policy",
        topic="Federal tax policy for small businesses",
        expected=True,
        text="Congress should keep the small business tax deduction to encourage hiring.",
    ),
    dict(
        id="health",
        handle="drmarkhyman",
        name="Mark Hyman",
        domain="health_pharma",
        topic="Routine preventive blood testing",
        expected=True,
        text="Regular lab work can flag metabolic problems before symptoms appear.",
    ),
    dict(
        id="finance",
        handle="daveramsey",
        name="Dave Ramsey",
        domain="finance_crypto",
        topic="Budgeting apps for reducing debt",
        expected=True,
        text="Using an app to plan every dollar helps families pay off their debt.",
    ),
    dict(
        id="comedy",
        handle="daveramsey",
        name="Dave Ramsey",
        domain="sports_entertainment",
        topic="Podcast blooper about a squeaky chair",
        expected=False,
        text="Was that my chair again? Cut! Nobody tell the producer. Ha!",
    ),
    dict(
        id="sports",
        handle="sportscenter",
        name="SportsCenter",
        domain="sports_entertainment",
        topic="Basketball buzzer beater play by play",
        expected=False,
        text="Three seconds, he spins, shoots, and it goes in at the buzzer!",
    ),
    dict(
        id="banter",
        handle="newheightshow",
        name="New Heights",
        domain="sports_entertainment",
        topic="Podcast hosts joking about haircuts",
        expected=False,
        text="You call that a haircut? Did you lose a bet with your brother?",
    ),
]
ARMS = ("automatic", "web", "optional")
TOOLS = {
    "wikidata": "fetch_wikidata",
    "senate_lda": "fetch_senate_lda",
    "fara": "fetch_fara",
    "openfec": "fetch_openfec",
    "cms_open_payments": "fetch_npi_and_cms",
}
MODEL = llm.default_model_for("gemini", "stage2")


def fixture(case):
    # Deliberately challenge Stage 2 even with negative controls.
    return Stage1TriageOutput(
        should_investigate=True,
        trigger_reason="claim_detected",
        trigger_time_sec=0,
        handle=case["handle"],
        display_name=case["name"],
        domain=case["domain"],
        claim_query=case["topic"],
    )


def choose(t):
    prompt = (
        'You have web search. Return JSON {"sources":[]} with only useful additional sources. '
        "An empty list is valid. Choose from wikidata (identity), senate_lda (US lobbying), "
        "fara (foreign agents), openfec (campaign donations), cms_open_payments (doctors). "
        "Any selection includes identity resolution. No other fields. "
        + t.model_dump_json(
            include={
                "handle",
                "display_name",
                "domain",
                "claim_query",
                "mentioned_entities",
            }
        )
    )
    payload = llm.build_gemini_stage1_payload(prompt)
    payload["generationConfig"]["responseSchema"] = {
        "type": "OBJECT",
        "properties": {
            "sources": {
                "type": "ARRAY",
                "items": {"type": "STRING", "enum": list(TOOLS)},
            }
        },
        "required": ["sources"],
    }
    raw = llm.post_json_with_retry(
        llm.gemini_endpoint(MODEL),
        payload,
        headers={"x-goog-api-key": llm.get_gemini_api_key()},
        label="Source selection",
    )
    return llm.parse_json_response(llm.extract_gemini_text(raw))["sources"]


def lookup(t, selection):
    if not isinstance(selection, list) or any(
        not isinstance(k, str) or k not in TOOLS for k in selection
    ):
        raise ValueError("Invalid source selection")
    if not selection:
        return {"sources": {}, "identity_resolved": False}
    # Keep all existing identity and eligibility gates. Patches are local to this serial CLI.
    with ExitStack() as stack:
        for name, func in TOOLS.items():
            if name != "wikidata" and name not in selection:
                stack.enter_context(
                    patch.object(registries, func, return_value={"status": "skipped"})
                )
        return registries.run_all_registries(t, use_cache=False)


def compare(t, arm, capture_inputs=None):
    start = time.monotonic()
    selected = (
        list(TOOLS) if arm == "automatic" else choose(t) if arm == "optional" else []
    )
    bundle = lookup(t, selected)
    draft = {}
    research = stage2._research_with_backup

    def capture(*args, **kwargs):
        raw, pages, titles, provider = research(*args, **kwargs)
        if provider != "gemini":
            raise ValueError("Unexpected fallback")
        draft.update(raw)
        if capture_inputs is not None:
            capture_inputs.update(draft=raw, pages=pages, titles=titles, bundle=bundle)
        return raw, pages, titles, provider

    with (
        patch.object(stage2, "run_all_registries", return_value=bundle),
        patch.object(stage2, "_research_with_backup", capture),
        patch.object(
            stage2.web_search, "search", wraps=stage2.web_search.search
        ) as search,
        patch.dict(os.environ, {"GROQ_API_KEY": ""}),
    ):
        v, meta = stage2.run_stage2_with_meta(
            t, mode="live", use_cache=False, llm_provider="gemini"
        )
    shown = v.level > 0 and not v.validation_errors
    return dict(
        requested=selected,
        status={k: r["status"] for k, r in meta["sources"].items()},
        searches=search.call_count,
        seconds=round(time.monotonic() - start, 2),
        outcome="shown" if shown else "blocked" if draft.get("level") else "silent",
        errors=v.validation_errors,
        badge=v.badge if shown else None,
        finding=v.takeaway if shown else None,
        evidence=[dict(url=r.url, detail=r.detail) for r in v.receipts]
        if shown
        else [],
    )


def decode_gemma(case, line):
    data = json.loads(line)
    if data["trigger_reason"] in {
        "silent_model_error",
        "silent_no_model",
        "silent_bad_answer",
    }:
        raise RuntimeError("Gemma failed")
    t = Stage1TriageOutput(**data)
    if (t.handle, t.display_name) != (case["handle"], case["name"]):
        raise ValueError("Stage 1 case mismatch")
    original = case["text"].lower().split()
    summary = " ".join([t.claim_query, *t.mentioned_entities]).lower()
    if any(" ".join(original[i : i + 5]) in summary for i in range(len(original) - 4)):
        raise ValueError("Stage 1 copied input")
    return t


def gemma(model):
    here = Path(__file__).resolve().parent
    build = here.parents[1] / "mvp/mac/build"
    inputs = [json.dumps({k: c[k] for k in ("handle", "name", "text")}) for c in CASES]
    with tempfile.TemporaryDirectory() as cache:
        proc = subprocess.run(
            [
                "java",
                "-cp",
                f"{build}/classes:{build}/libs/*",
                str(here / "FeedTriage.java"),
                str(model),
                cache,
            ],
            input="\n".join(inputs),
            text=True,
            capture_output=True,
            timeout=600,
        )
    if proc.returncode:
        raise SystemExit(
            "Gemma replay failed. Check the model, JDK 21 and Mac engine build."
        )
    return [
        decode_gemma(c, line)
        for c, line in zip(CASES, proc.stdout.splitlines(), strict=True)
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--summaries", action="store_true")
    mode.add_argument("--gemma", type=Path)
    args = parser.parse_args()
    if not llm.has_key("gemini") or not os.getenv("EXA_API_KEY"):
        raise SystemExit("Gemini and Exa keys required.")
    inputs = gemma(args.gemma) if args.gemma else list(map(fixture, CASES))
    with args.out.open("x") as out:
        for i, case in enumerate(CASES):
            t = inputs[i]
            for arm in ARMS[i % 3 :] + ARMS[: i % 3]:
                row = dict(
                    case=case["id"],
                    arm=arm,
                    model=MODEL,
                    input="summary" if args.summaries else "gemma",
                    expected_claim=case["expected"],
                    gate=t.should_investigate,
                )
                try:
                    row.update(
                        compare(t, arm)
                        if t.should_investigate
                        else {"outcome": "skipped"}
                    )
                except Exception as exc:
                    row.update(outcome="error", error=type(exc).__name__)
                print(json.dumps(row), file=out, flush=True)
                print(case["id"], arm, row["outcome"], row.get("error", ""), flush=True)
                if row["outcome"] == "error":
                    raise SystemExit("Stopped on service or evaluation error.")


if __name__ == "__main__":
    main()
