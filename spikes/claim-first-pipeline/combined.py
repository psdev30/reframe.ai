"""Look for creator ties and check the claim at the same time, then merge the two in plain code.

No third model blends them: it would add delay and could invent a motive that links the two.

The claim comes first. A tie that is only in the same general field shows as part of a claim note,
never on its own.
"""

from __future__ import annotations

import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any

import claim_context
import llm
import option_c
from schemas import Stage1TriageOutput, Stage2Verdict

# The apps give up after 20 seconds. Once the first deadline passes, any finding is returned at once.
SOFT_DEADLINE_SEC = 12.0
HARD_DEADLINE_SEC = 18.0


def run_stage2_combined(
    triage: Stage1TriageOutput,
    *,
    claim_options: dict[str, Any] | None = None,
    allow_backup: bool = True,
    wait_for_quota: bool = False,
    llm_provider: llm.LLMProvider = "gemini",
    **tie_options: Any,
) -> Stage2Verdict:
    """Run both lookups. A failure in one never hides what the other found."""
    start = time.perf_counter()

    def find_ties() -> tuple[Stage2Verdict, str, float]:
        outcomes: list[str] = []

        def run(*args: Any, **kwargs: Any) -> dict[str, Any]:
            result = option_c.run_option_c(*args, **kwargs)
            loose = result.get("outcome") == "shown" and result.get("tie_strength") == "background"
            # On a tap without a claim there is no note to support, and they asked about the creator.
            outcomes.append("background" if loose and claim_context.has_claim(triage) else str(result.get("outcome")))
            return result

        verdict = option_c.run_stage2_verdict(
            triage, llm_provider=llm_provider, allow_backup=allow_backup, wait_for_quota=wait_for_quota,
            run_option_c_fn=run, **tie_options)
        return verdict, outcomes[-1] if outcomes else "silent", option_c._elapsed_ms(start)

    def check_claim() -> tuple[Any, str, float]:
        result = claim_context.run_claim_context(
            triage, allow_backup=allow_backup, wait_for_quota=wait_for_quota, **(claim_options or {}))
        return result["claim_context"], result["outcome"], option_c._elapsed_ms(start)

    pool = ThreadPoolExecutor(max_workers=2)
    tracks: dict[str, Future[tuple[Any, str, float]]] = {"tie": pool.submit(find_ties)}
    if claim_context.has_claim(triage):
        tracks["claim_context"] = pool.submit(check_claim)
    pool.shutdown(wait=False)  # A slow track may finish in the background, which still fills the tie cache.

    def found(future: Future[tuple[Any, str, float]]) -> bool:
        return future.done() and future.exception() is None and future.result()[1] == "shown"

    pending = wait(tracks.values(), timeout=SOFT_DEADLINE_SEC).not_done
    while pending and not any(found(f) for f in tracks.values()):
        left = HARD_DEADLINE_SEC - (time.perf_counter() - start)
        if left <= 0:
            break
        pending = wait(pending, timeout=left, return_when=FIRST_COMPLETED).not_done

    values: dict[str, Any] = {}
    timing: dict[str, float] = {}
    errors: list[str] = []
    any_found = background = False
    for name, future in tracks.items():
        # Look once: a track can still finish while this runs.
        if not future.done():
            errors.append(f"{name}_error:TimeoutError")
        elif (exc := future.exception()) is not None:
            # The type only: the message could contain what was looked up.
            errors.append(f"{name}_error:{type(exc).__name__}")
        else:
            values[name], outcome, timing[f"{name}_ms"] = future.result()
            any_found = any_found or outcome == "shown"
            background = background or outcome == "background"
            if outcome == "verify_error":
                errors.append(f"{name}_error:verify_error")
    if errors and not any_found:
        # Apps from before Claim Context only recognize this prefix as a failed lookup.
        errors.append("stage2_error:" + errors[0].split(":", 1)[1])

    verdict: Stage2Verdict = values.get("tie") or Stage2Verdict(level=0)
    if background and values.get("claim_context") is None:
        verdict = Stage2Verdict(level=0, identity_resolved=verdict.identity_resolved, timing_ms=verdict.timing_ms)
    return verdict.model_copy(update={
        "claim_context": values.get("claim_context"),
        "timing_ms": {**verdict.timing_ms, **timing, "total_ms": option_c._elapsed_ms(start)},
        "validation_errors": [*verdict.validation_errors, *errors],
    })
