"""Reframe Option C pipeline: optional registries + web researcher + Verifier Agent.

Flow:
1. Optional registry picker chooses which public registries (if any) are worth querying.
2. Researcher runs up to 3 Exa searches and drafts a badge, takeaway, and cited URLs.
3. Accuracy-only Verifier Agent opens each cited URL (with Exa fallback on bot-block/PDF)
   and approves or rejects the draft. Failures stay silent.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
import time
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from typing import Any, get_args
from unittest.mock import patch
from urllib.parse import urlsplit

import llm
import registries
import research
import verifier
import web_search
from schemas import (
    MANUAL_TAP_EMPTY_TAKEAWAY,
    Receipt,
    Stage1TriageOutput,
    Stage2Verdict,
    TieCategory,
)

REGISTRY_TOOLS: dict[str, str] = {
    "wikidata": "fetch_wikidata",
    "senate_lda": "fetch_senate_lda",
    "fara": "fetch_fara",
    "openfec": "fetch_openfec",
    "cms_open_payments": "fetch_npi_and_cms",
}

OPTION_C_SYSTEM_PROMPT = (
    "You are Reframe's researcher. A creator is making a claim in a short video.\n"
    "Find any documented tie of theirs that genuinely matters to that claim: a company they "
    "founded, own, work for or are paid by, or a relevant political, donor, or lobbying role.\n"
    "Search the web even when registries are empty or skipped (at most 3 searches). "
    "Do not rely on memory for company names or roles.\n"
    "Check that every source is about this creator, not a namesake or co-host.\n"
    "If there is no relevant, well-documented tie, call submit_finding with level=0, badge=null, receipts=[].\n"
    "Otherwise call submit_finding with:\n"
    "- level (1=single verified event, 2=institutional/lobbying/donor/pharma tie, 3=explicit ownership/role)\n"
    "- organization (the entity tied to the creator)\n"
    "- badge (2 to 4 plain words naming the actual company, payer, or group — e.g. 'Paid by Novo Nordisk', "
    "'Function Health co-founder', 'Former Acme advisor' — avoid vague labels like 'Pharma payments'; "
    "mark former roles clearly)\n"
    "- takeaway (1 short plain sentence stating only documented facts, dates, and amounts; no motive or effect claims)\n"
    "- tie_category, gate2_relevant, identity_resolved\n"
    "- receipts (cite real HTTPS URLs from your searches or registry results)"
)

_VALID_TIE_CATEGORIES: set[str] = set(get_args(TieCategory))


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000.0, 2)


def _validate_selection(selection: Any) -> list[str]:
    if not isinstance(selection, list) or any(
        not isinstance(item, str) or item not in REGISTRY_TOOLS for item in selection
    ):
        raise ValueError("Invalid source selection")
    return list(dict.fromkeys(selection))


def choose_registries(
    triage: Stage1TriageOutput,
    *,
    provider: llm.LLMProvider = "gemini",
    model: str | None = None,
    wait_for_quota: bool = False,
) -> list[str]:
    """Ask the model which public registries (if any) are useful for this claim."""
    compact = triage.model_dump_json(
        include={"handle", "display_name", "domain", "claim_query", "mentioned_entities"}
    )
    prompt = (
        'You have web search. Return JSON {"sources":[]} with only useful additional sources. '
        "An empty list is valid. Choose from wikidata (identity), senate_lda (US lobbying), "
        "fara (foreign agents), openfec (campaign donations), cms_open_payments (doctors). "
        "Any selection includes identity resolution. No other fields. "
        + compact
    )
    chosen_model = model or llm.default_model_for(provider, "stage2")

    if provider == "gemini":
        payload = llm.build_gemini_stage1_payload(prompt)
        payload["generationConfig"]["responseSchema"] = {
            "type": "OBJECT",
            "properties": {
                "sources": {
                    "type": "ARRAY",
                    "items": {"type": "STRING", "enum": list(REGISTRY_TOOLS)},
                }
            },
            "required": ["sources"],
        }
        raw = llm.post_json_with_retry(
            llm.gemini_endpoint(chosen_model),
            payload,
            headers={"x-goog-api-key": llm.get_gemini_api_key()},
            label="Source selection",
            wait_for_quota=wait_for_quota,
        )
        parsed = llm.parse_json_response(llm.extract_gemini_text(raw))
        return _validate_selection(parsed.get("sources"))

    parsed = llm.call_llm_json(
        provider,
        chosen_model,
        'Return JSON {"sources": []} choosing only useful registries from: '
        + ", ".join(REGISTRY_TOOLS),
        prompt,
    )
    return _validate_selection(parsed.get("sources"))


def lookup_registries(
    triage: Stage1TriageOutput,
    selected: list[str],
    *,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Run only the selected registries (plus Wikidata identity when non-empty)."""
    clean = _validate_selection(selected)
    if not clean:
        return {"sources": {}, "identity_resolved": False}
    with ExitStack() as stack:
        for name, func_name in REGISTRY_TOOLS.items():
            if name != "wikidata" and name not in clean:
                stack.enter_context(
                    patch.object(registries, func_name, return_value={"status": "skipped"})
                )
        return registries.run_all_registries(triage, use_cache=use_cache)


def _collect_registry_urls(reg_bundle: dict[str, Any]) -> list[str]:
    urls: set[str] = set()
    sources = reg_bundle.get("sources") or {}
    wd = (sources.get("wikidata") or {}).get("data") or {}
    for key in ("wikidata_url", "wikipedia_url"):
        if wd.get(key):
            urls.add(str(wd[key]))
    cms = (sources.get("cms_open_payments") or {}).get("data") or {}
    for key in ("npi_url", "cms_url"):
        if cms.get(key):
            urls.add(str(cms[key]))
    for match in (sources.get("senate_lda") or {}).get("data") or []:
        if match.get("filing_document_url"):
            urls.add(str(match["filing_document_url"]))
    fec = (sources.get("openfec") or {}).get("data") or {}
    if fec.get("url"):
        urls.add(str(fec["url"]))
    for match in (sources.get("fara") or {}).get("data") or []:
        if match.get("url"):
            urls.add(str(match["url"]))
    return sorted(urls)


def _compact_registries(reg_bundle: dict[str, Any]) -> str:
    """Registry results as short JSON, with the URLs the model may cite."""
    sources = reg_bundle.get("sources") or {}
    compact_regs: dict[str, Any] = {}
    for name, payload in sources.items():
        status = (payload or {}).get("status", "skipped")
        if status == "skipped":
            continue
        if status != "hit":
            compact_regs[name] = {"status": status}
            continue
        data = (payload or {}).get("data")
        if name == "wikidata" and isinstance(data, dict):
            compact_regs[name] = {
                "status": "hit",
                "label": data.get("label"),
                "description": data.get("description"),
                "employers": (data.get("employers") or [])[:4],
                "parties": (data.get("parties") or [])[:3],
                "owners": (data.get("owners") or [])[:3],
                "founded_orgs": (data.get("founded_orgs") or [])[:4],
                "affiliations": (data.get("affiliations") or [])[:4],
                "wikipedia_extract": str(data.get("wikipedia_extract") or "")[:300],
                "url": data.get("wikipedia_url") or data.get("wikidata_url"),
            }
        elif name in {"senate_lda", "fara"} and isinstance(data, list):
            compact_regs[name] = {"status": "hit", "data": data[:3]}
        else:
            compact_regs[name] = {"status": "hit", "data": data}
    return json.dumps(
        {"registries": compact_regs, "urls": _collect_registry_urls(reg_bundle)},
        ensure_ascii=False,
    )


def _build_user_prompt(triage: Stage1TriageOutput, reg_bundle: dict[str, Any]) -> str:
    claim = triage.claim_query if triage.domain != "none" else "none in particular; the user asked who this is"
    return (
        f"manual_tap={triage.trigger_reason == 'manual_tap'}\n"
        f"Creator: @{triage.handle} ({triage.display_name})\n"
        f"Domain: {triage.domain}\n"
        f"Claim summary: {claim}\n"
        f"Entities: {triage.mentioned_entities}\n\n"
        f"Optional registry results:\n{_compact_registries(reg_bundle)}\n\n"
        "When your research is done, call submit_finding."
    )


def _research_with_backup(
    first: llm.LLMProvider,
    model: str | None,
    system_prompt: str,
    user_prompt: str,
    *,
    wait_for_quota: bool = False,
    allow_backup: bool = True,
) -> tuple[dict[str, Any], dict[str, str], dict[str, str], str]:
    """Run research with `first`, retrying on the backup provider if enabled and reusing Exa results."""
    done: dict[str, list[dict[str, str]]] = {}

    def search(query: str) -> list[dict[str, str]]:
        key = query.strip().lower()
        if key not in done:
            done[key] = web_search.search(query)
        return done[key]

    providers: list[llm.LLMProvider] = (
        [first, *(p for p in llm.DEFAULT_MODELS if p != first)] if allow_backup else [first]
    )
    error: Exception = RuntimeError("Set GEMINI_API_KEY or GROQ_API_KEY for live lookups.")
    for provider in providers:
        if not llm.has_key(provider):
            continue
        chosen = model if provider == first else None

        def ask(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            return llm.chat_with_tools(provider, chosen, messages, tools, wait_for_quota=wait_for_quota)

        try:
            raw, pages = research.run_research(ask, search, system_prompt, user_prompt)
            titles = {r["url"]: r["title"] for results in done.values() for r in results}
            return raw, pages, titles, provider
        except (RuntimeError, OSError, ValueError, KeyError) as exc:
            error = exc
    raise error


def _normalize_tie_category(raw: Any) -> TieCategory:
    text = str(raw or "none")
    if text in _VALID_TIE_CATEGORIES:
        return text  # type: ignore[return-value]
    return "none"


def _empty_result(
    *,
    outcome: str,
    selected_registries: list[str],
    timing_ms: dict[str, float],
    identity_resolved: bool = False,
    draft: dict[str, Any] | None = None,
    verification_status: str | None = None,
    verification_reason: str = "",
    fetches: list[dict[str, Any]] | None = None,
    model_provider: str = "",
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "outcome": outcome,
        "shown": False,
        "level": 0,
        "badge": None,
        "takeaway": "",
        "tie_category": "none",
        "identity_resolved": identity_resolved,
        "verified_urls": [],
        "titles": {},
        "selected_registries": selected_registries,
        "verification_status": verification_status,
        "verification_reason": verification_reason,
        "fetches": fetches or [],
        "model_provider": model_provider,
        "timing_ms": timing_ms,
    }
    if draft is not None:
        out["draft"] = draft
    return out


def run_option_c(
    triage: Stage1TriageOutput,
    *,
    research_provider: llm.LLMProvider = "gemini",
    research_model: str | None = None,
    verifier_provider: llm.LLMProvider = "gemini",
    verifier_model: str | None = None,
    wait_for_quota: bool = False,
    use_cache: bool = False,
    allow_backup: bool = False,
    choose_sources: Callable[[Stage1TriageOutput], list[str]] | None = None,
    lookup_registries_fn: Callable[[Stage1TriageOutput, list[str]], dict[str, Any]] | None = None,
    lookup_registries: Callable[[Stage1TriageOutput, list[str]], dict[str, Any]] | None = None,
    run_research_fn: Callable[[str, str], Any] | None = None,
    verify_fn: Callable[..., verifier.VerificationResult] | None = None,
) -> dict[str, Any]:
    """Run Option C end-to-end for one Stage 1 payload."""
    t_total = time.perf_counter()
    timing_ms: dict[str, float] = {
        "select_ms": 0.0,
        "registries_ms": 0.0,
        "research_ms": 0.0,
        "verify_ms": 0.0,
        "total_ms": 0.0,
    }

    if not triage.should_investigate:
        timing_ms["total_ms"] = _elapsed_ms(t_total)
        return _empty_result(outcome="silent", selected_registries=[], timing_ms=timing_ms)

    chooser = choose_sources or (
        lambda t: choose_registries(
            t, provider=research_provider, model=research_model, wait_for_quota=wait_for_quota
        )
    )
    t_select = time.perf_counter()
    selected = _validate_selection(list(chooser(triage)))
    timing_ms["select_ms"] = _elapsed_ms(t_select)

    reg_hook = lookup_registries_fn or lookup_registries
    t_reg = time.perf_counter()
    if reg_hook is not None:
        bundle = reg_hook(triage, selected)
    elif not selected:
        bundle = {"sources": {}, "identity_resolved": False}
    else:
        bundle = globals()["lookup_registries"](triage, selected, use_cache=use_cache)
    timing_ms["registries_ms"] = _elapsed_ms(t_reg)

    identity_resolved = bool(bundle.get("identity_resolved", False))
    user_prompt = _build_user_prompt(triage, bundle)
    t_research = time.perf_counter()
    if run_research_fn is not None:
        research_out = run_research_fn(OPTION_C_SYSTEM_PROMPT, user_prompt)
    else:
        research_out = _research_with_backup(
            research_provider,
            research_model,
            OPTION_C_SYSTEM_PROMPT,
            user_prompt,
            wait_for_quota=wait_for_quota,
            allow_backup=allow_backup,
        )
    timing_ms["research_ms"] = _elapsed_ms(t_research)

    titles: dict[str, str] = {}
    model_provider = research_provider
    if len(research_out) == 4:
        draft, pages, titles, model_provider = research_out
    else:
        draft, pages = research_out

    identity_resolved = bool(draft.get("identity_resolved", identity_resolved))
    level = int(draft.get("level") or 0)
    if level <= 0:
        timing_ms["total_ms"] = _elapsed_ms(t_total)
        return _empty_result(
            outcome="silent",
            selected_registries=selected,
            timing_ms=timing_ms,
            identity_resolved=identity_resolved,
            draft=draft,
            model_provider=model_provider,
        )

    badge = research.clean_badge(draft.get("badge"))
    takeaway = str(draft.get("takeaway") or "").strip()
    cited_urls = list(
        dict.fromkeys(
            str(r.get("url") or "").strip()
            for r in (draft.get("receipts") or [])
            if isinstance(r, dict) and str(r.get("url") or "").strip()
        )
    )
    if not badge or not takeaway or not cited_urls:
        timing_ms["total_ms"] = _elapsed_ms(t_total)
        return _empty_result(
            outcome="incomplete_draft",
            selected_registries=selected,
            timing_ms=timing_ms,
            identity_resolved=identity_resolved,
            draft=draft,
            model_provider=model_provider,
        )

    verifier_runner = verify_fn or verifier.verify_finding
    t_verify = time.perf_counter()
    verification = verifier_runner(
        creator_name=triage.display_name or triage.handle,
        handle=triage.handle,
        badge=badge,
        takeaway=takeaway,
        cited_urls=cited_urls,
        cached_pages=pages,
        provider=verifier_provider,
        model=verifier_model,
        wait_for_quota=wait_for_quota,
    )
    timing_ms["verify_ms"] = verification.verify_ms or _elapsed_ms(t_verify)
    timing_ms["total_ms"] = _elapsed_ms(t_total)

    if verification.supported:
        return {
            "outcome": "shown",
            "shown": True,
            "level": max(1, min(3, level)),
            "badge": badge,
            "takeaway": takeaway,
            "tie_category": _normalize_tie_category(draft.get("tie_category")),
            "identity_resolved": identity_resolved,
            "verified_urls": verification.verified_urls,
            "titles": titles,
            "selected_registries": selected,
            "verification_status": verification.status,
            "verification_reason": verification.reason,
            "fetches": verification.fetches,
            "model_provider": model_provider,
            "timing_ms": timing_ms,
        }

    outcome = "verify_error" if verification.status in {"error", "invalid"} else "rejected"
    return _empty_result(
        outcome=outcome,
        selected_registries=selected,
        timing_ms=timing_ms,
        identity_resolved=identity_resolved,
        draft=draft,
        verification_status=verification.status,
        verification_reason=verification.reason,
        fetches=verification.fetches,
        model_provider=model_provider,
    )


def run_stage2_verdict(
    triage: Stage1TriageOutput,
    *,
    llm_provider: llm.LLMProvider = "gemini",
    use_cache: bool = True,
    wait_for_quota: bool = False,
    allow_backup: bool = True,
    run_option_c_fn: Callable[..., dict[str, Any]] | None = None,
) -> Stage2Verdict:
    """Run Option C and return a Stage2Verdict matching the Android/Mac contract."""
    manual_tap = triage.trigger_reason == "manual_tap"
    if not triage.should_investigate:
        return Stage2Verdict(
            level=0,
            badge=None,
            takeaway="",
            receipts=[],
            tie_category="none",
            gate2_relevant=False,
            identity_resolved=False,
            timing_ms={"first_signal_ms": 0.0, "registries_ms": 0.0, "research_ms": 0.0, "total_ms": 0.0},
            validation_errors=[],
        )

    runner = run_option_c_fn or run_option_c
    result = runner(
        triage,
        research_provider=llm_provider,
        verifier_provider=llm_provider,
        use_cache=use_cache,
        wait_for_quota=wait_for_quota,
        allow_backup=allow_backup,
    )
    timing = dict(result.get("timing_ms") or {})
    identity_resolved = bool(result.get("identity_resolved", False))

    if not result.get("shown"):
        return Stage2Verdict(
            level=0,
            badge=None,
            takeaway=MANUAL_TAP_EMPTY_TAKEAWAY if manual_tap else "",
            receipts=[],
            tie_category="none",
            gate2_relevant=False,
            identity_resolved=identity_resolved,
            timing_ms=timing,
            validation_errors=[],
        )

    year = str(datetime.date.today().year)
    titles = result.get("titles") or {}
    detail = str(result.get("verification_reason") or "").strip()
    receipts = [
        Receipt(
            title=str(titles.get(url) or "").strip() or (urlsplit(url).hostname or "Source"),
            source_type="web",
            url=url,
            date=year,
            detail=detail,
        )
        for url in (result.get("verified_urls") or [])
    ]
    return Stage2Verdict(
        level=max(1, min(3, int(result.get("level") or 1))),
        badge=result.get("badge"),
        takeaway=str(result.get("takeaway") or ""),
        receipts=receipts,
        tie_category=_normalize_tie_category(result.get("tie_category")),
        gate2_relevant=True,
        identity_resolved=identity_resolved,
        timing_ms=timing,
        validation_errors=[],
    )


def _main() -> int:
    parser = argparse.ArgumentParser(description="Run Option C + Verifier Agent.")
    parser.add_argument("--handle", help="Instagram handle (without @)")
    parser.add_argument("--name", help="Creator display name")
    parser.add_argument("--domain", default="general_claim")
    parser.add_argument("--claim", help="Short claim summary")
    parser.add_argument("--input", type=Path, help="JSONL file of Stage1TriageOutput records")
    parser.add_argument("--research-provider", choices=("gemini", "groq"), default="gemini")
    parser.add_argument("--verifier-provider", choices=("gemini", "groq"), default="gemini")
    args = parser.parse_args()

    items: list[Stage1TriageOutput] = []
    if args.input:
        for line in args.input.read_text(encoding="utf-8").splitlines():
            if line.strip():
                items.append(Stage1TriageOutput(**json.loads(line)))
    elif args.handle and args.claim:
        items.append(
            Stage1TriageOutput(
                should_investigate=True,
                trigger_reason="claim_detected",
                trigger_time_sec=0.0,
                handle=args.handle,
                display_name=args.name or args.handle,
                domain=args.domain,
                claim_query=args.claim,
            )
        )
    else:
        parser.error("Provide either --input or both --handle and --claim.")

    for triage in items:
        result = run_option_c(
            triage,
            research_provider=args.research_provider,
            verifier_provider=args.verifier_provider,
        )
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(_main())
