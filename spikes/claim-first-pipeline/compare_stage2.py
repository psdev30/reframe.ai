"""PRA-43. Compare live Stage 2 providers on synthetic prompts about real creators."""

import json
import os

import llm
from schemas import Stage1TriageOutput
from stage2 import run_stage2_with_meta
from web_search import SearchError

CASES = [
    Stage1TriageOutput(
        should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=0,
        handle="drmarkhyman", display_name="Mark Hyman", domain="health_pharma",
        claim_query="Routine blood testing for preventive health",
    ),
    Stage1TriageOutput(
        should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=0,
        handle="daveramsey", display_name="Dave Ramsey", domain="finance_crypto",
        claim_query="Budgeting apps for paying down household debt",
    ),
]


def lookup(case: Stage1TriageOutput, provider: llm.LLMProvider) -> dict:
    result = {"handle": case.handle, "model": llm.default_model_for(provider, "stage2")}
    # This CLI runs serially. Hide the backup only for the duration of this lookup.
    backup = ("GROQ_API_KEY",) if provider == "gemini" else ("GEMINI_API_KEY", "GEMINI_LIVE_API_KEY")
    saved = {key: os.environ.pop(key) for key in backup if key in os.environ}
    try:
        verdict, meta = run_stage2_with_meta(
            case, mode="live", llm_provider=provider, wait_for_quota=False
        )
    except (SearchError, RuntimeError, OSError, ValueError, KeyError) as exc:
        return {**result, "error": type(exc).__name__}
    finally:
        os.environ.update(saved)

    if meta["model_provider"] != provider:
        return {**result, "error": "UnexpectedProvider"}
    result["research_ms"] = verdict.timing_ms["research_ms"]
    result["pages_read"] = meta["pages_read"]
    if verdict.validation_errors:
        return {**result, "rejected": verdict.validation_errors}
    return {**result, "level": verdict.level, "badge": verdict.badge,
            "takeaway": verdict.takeaway, "sources": [r.url for r in verdict.receipts]}


def main():
    if not os.getenv("EXA_API_KEY", "").strip():
        raise SystemExit("Set EXA_API_KEY before comparing providers.")
    providers = ("gemini", "groq")
    for provider in providers:
        if not llm.has_key(provider):
            raise SystemExit(f"Missing {provider} key.")
    for case in CASES:
        for provider in providers:
            result = lookup(case, provider)
            print(json.dumps(result), flush=True)
            if "error" in result:
                raise SystemExit("Comparison incomplete. Check the error before using more allowance.")


if __name__ == "__main__":
    main()
