"""Reframe Option C pipeline: Researcher (web + optional registry tools) + Verifier Agent.

Flow:
1. Researcher calls `web_search` (up to 3) and optional `lookup_registry` (up to 3)
   in any order, then drafts a specific badge, 1-sentence takeaway, and cited URLs.
2. Accuracy-only Verifier Agent opens cited URLs (at most 2, Exa fallback only on
   bot-block/5xx/timeout/PDF, never 404/410) and approves or rejects. Failures stay silent.
"""

from __future__ import annotations

import argparse
from collections import OrderedDict
import copy
import hashlib
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args
from urllib.parse import urlsplit

import llm
from model_catalog import CATALOG
import monitoring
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
    normalize_handle,
)

VALID_REGISTRY_SOURCES: frozenset[str] = frozenset(
    {"wikidata", "senate_lda", "fara", "openfec", "cms_open_payments"}
)

CLAIM_ROLES = ("claim-research", "claim-verifier")

STAGE2_CACHE_TTL_SECONDS = 7 * 24 * 3600
STAGE2_CACHE_MAX_ENTRIES = 256
CREATOR_CACHE_MAX_ENTRIES = 200
_CACHE_LOCK = threading.Lock()
_VERDICT_CACHE: OrderedDict[tuple[Any, ...], tuple[float, dict[str, Any]]] = OrderedDict()
_CREATOR_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()


def clear_stage2_cache() -> None:
    """Clear both in-memory Stage 2 verdict and creator caches."""
    with _CACHE_LOCK:
        _VERDICT_CACHE.clear()
        _CREATOR_CACHE.clear()


def _is_cacheable_rejection(verification: verifier.VerificationResult) -> bool:
    """Cache only genuine rejections backed by loaded, dead, or policy-blocked sources."""
    if verification.status != "rejected" or not verification.fetches:
        return False
    for fetch in verification.fetches:
        if fetch.get("ok"):
            continue
        if fetch.get("http_status") in verifier.DEAD_LINK_STATUSES or fetch.get("source") == "blocked":
            continue
        return False
    return True


def _verdict_cache_key(
    triage: Stage1TriageOutput,
    research_provider: str,
    research_model: str | None,
    verifier_provider: str,
    verifier_model: str | None,
) -> tuple[Any, ...]:
    return (
        normalize_handle(triage.handle).lower(),
        triage.domain,
        tuple(" ".join(claim.lower().split()) for claim in triage.numbered_claims.values()),
        tuple(sorted(e.strip().lower() for e in triage.mentioned_entities if e.strip())),
        # A fingerprint only: what was said is never kept.
        hashlib.sha256((triage.said or triage.transcript_summary or "").encode()).hexdigest(),
        research_provider,
        research_model or "",
        verifier_provider,
        verifier_model or "",
        triage.trigger_reason == "manual_tap",
    )


def _get_cached_verdict(key: tuple[Any, ...]) -> dict[str, Any] | None:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _VERDICT_CACHE.get(key)
        if entry is None:
            return None
        stored_at, payload = entry
        if now - stored_at > STAGE2_CACHE_TTL_SECONDS:
            _VERDICT_CACHE.pop(key, None)
            return None
        _VERDICT_CACHE.move_to_end(key)
        return copy.deepcopy(payload)


def _store_cached_verdict(key: tuple[Any, ...], result: dict[str, Any]) -> None:
    now = time.monotonic()
    with _CACHE_LOCK:
        _VERDICT_CACHE[key] = (now, copy.deepcopy(result))
        _VERDICT_CACHE.move_to_end(key)
        while len(_VERDICT_CACHE) > STAGE2_CACHE_MAX_ENTRIES:
            _VERDICT_CACHE.popitem(last=False)


def _prune_creator_entry(entry: dict[str, Any], now: float) -> dict[str, Any]:
    live_ties = [
        t for t in (entry.get("ties") or [])
        if now - float(t.get("stored_at", -1.0)) <= STAGE2_CACHE_TTL_SECONDS
    ]
    referenced_urls = {
        url
        for tie in live_ties
        for url in (tie.get("verified_urls") or [])
        if isinstance(url, str)
    }
    live_pages = {
        url: item
        for url, item in (entry.get("pages") or {}).items()
        if url in referenced_urls and now - float(item[0]) <= STAGE2_CACHE_TTL_SECONDS
    }
    return {"ties": live_ties, "pages": live_pages}


def _get_cached_creator(handle: str) -> dict[str, Any] | None:
    key = normalize_handle(handle).lower()
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _CREATOR_CACHE.get(key)
        if entry is None:
            return None
        pruned = _prune_creator_entry(entry, now)
        if not pruned["ties"] and not pruned["pages"]:
            _CREATOR_CACHE.pop(key, None)
            return None
        _CREATOR_CACHE[key] = pruned
        _CREATOR_CACHE.move_to_end(key)
        return {
            "ties": [
                {k: copy.deepcopy(v) for k, v in tie.items() if k != "stored_at"}
                for tie in pruned["ties"]
            ],
            "pages": {url: text for url, (_, text) in pruned["pages"].items()},
        }


def _store_cached_creator(handle: str, result: dict[str, Any], fresh_pages: dict[str, str]) -> None:
    key = normalize_handle(handle).lower()
    now = time.monotonic()
    tie = {
        "badge": result.get("badge"),
        "takeaway": result.get("takeaway"),
        "tie_category": result.get("tie_category"),
        "verified_urls": list(result.get("verified_urls") or []),
        "stored_at": now,
    }
    verified_fresh_pages = {
        url: (now, text)
        for url, text in (fresh_pages or {}).items()
        if isinstance(url, str) and isinstance(text, str) and url in tie["verified_urls"]
    }
    with _CACHE_LOCK:
        existing = _CREATOR_CACHE.get(key)
        pruned = _prune_creator_entry(existing, now) if existing else {"ties": [], "pages": {}}
        ties = [t for t in pruned["ties"] if t.get("badge") != tie["badge"]]
        ties.append(tie)
        ties = ties[-8:]
        referenced_urls = {
            url
            for t in ties
            for url in (t.get("verified_urls") or [])
            if isinstance(url, str)
        }
        pages = {
            url: item
            for url, item in pruned["pages"].items()
            if url in referenced_urls
        }
        for url, item in verified_fresh_pages.items():
            if url in referenced_urls:
                pages[url] = item
        _CREATOR_CACHE[key] = {"ties": ties, "pages": pages}
        _CREATOR_CACHE.move_to_end(key)
        while len(_CREATOR_CACHE) > CREATOR_CACHE_MAX_ENTRIES:
            _CREATOR_CACHE.popitem(last=False)

OPTION_C_SYSTEM_PROMPT = (
    "You are Reframe's researcher. A creator makes one or more claims in a short video.\n"
    "Find any documented tie of theirs that genuinely matters to any of the claims: a company they "
    "founded, own, work for or are paid by, or a relevant political, donor, or lobbying role.\n"
    "A tie matters when they gain if viewers agree. Ask what a viewer who believed this would want or do next, "
    "and whether that leads fairly directly to something they own, sell, invest in, are paid by or campaign for. "
    "They do not have to mention or sell anything in the video: describing a problem that their product solves, "
    "or pushing an opinion that helps their side, employer or investment, counts. "
    "It does not count if a convinced viewer can act on it without them and they gain little, "
    "or if the two only share a topic.\n"
    "Payment is not required. Investigate publicly documented personal_relationship ties "
    "(spouse, partner, family or close personal connection), professional_network ties "
    "(shared representation, joint ventures, recurring collaborators or advisory roles), and "
    "institutional_affiliation ties (employer, research institution, advocacy group or campaign). "
    "Consider who is behind the specific product, person or proposal being recommended. "
    "Look for the creator's connection to them and their role in the subject of this claim. "
    "Use a precise existing category for direct ownership, payment, representation or lobbying. "
    "For an indirect tie cite only the one or two public sources necessary to prove the full chain, "
    "including the relationship and the other person's role. A single source can establish both. "
    "Do not infer a relationship from a surname, photo, follows, one appearance or rumor. "
    "Avoid private details. Never infer payment, intent, bias or shared ownership. "
    "A connection they gain little from when viewers agree, or an incomplete chain, requires level 0.\n"
    "You have web_search (up to 3 searches) and optional lookup_registry (up to 3 lookups). "
    "Skip registries when web search is enough. Do not rely on memory for company names or roles.\n"
    + "Research ties to every claim you are given, not only the first. A tie to any one of them counts.\n"
    + research.READ_IT
    + "What they say about themselves is a lead, not proof: verify every tie with independent public sources.\n"
    "Check that every source is about this creator, not a namesake or co-host.\n"
    "If there is no relevant, well-documented tie — or if they gain little from viewers agreeing with any of the claims — "
    "call submit_finding with level=0, badge=null, receipts=[].\n"
    "Otherwise call submit_finding with:\n"
    "- level (1=single verified event, 2=personal/network/institutional/lobbying/donor/pharma tie, 3=explicit ownership/role)\n"
    "- organization (the entity tied to the creator). If they have several businesses or roles, search for what "
    "each one sells or does, and use the one that gains most from viewers agreeing with these claims, not the best known one\n"
    "- badge: The short badge (2 to 4 words) must be accurate on its own: identify the specific relationship and organization or public subject, "
    "make the direction of the tie clear, and mark past roles or deals as former or dated. "
    "If the account belongs to the organization itself, say what it is, never only its name or that it is its own account, "
    "since viewers can already see the name: 'Progressive media company', not 'Acme Network itself'. Use a political "
    "label only if the organization or a reliable source in your receipts uses it. Put the name and specifics in takeaway.\n"
    "- takeaway: 1 short plain sentence that says three things: the creator's role, the name of the business or group, "
    "and what it sells or does that relates to the claims. Example: 'Jane Doe co-founded Acme Labs, which sells sleep "
    "supplements.' Do not add motive or effect claims. "
    "Say it in the badge too if it fits, since a company name alone may mean nothing to a viewer. "
    "Leave out prices, funding, dates and any second business, unless the date is needed to show that a tie has ended "
    "or when a deal was made. If one detail cannot be proven, the whole finding is thrown away\n"
    "- tie_category, gate2_relevant, identity_resolved, recommends_it, advice_leads_to_it\n"
    "- receipts: real HTTPS URLs from your searches or registry results. Cite only the pages needed to prove the badge "
    "and takeaway, usually one to three. In detail, say in a few words what that page shows"
)

_VALID_TIE_CATEGORIES: set[str] = set(get_args(TieCategory))


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000.0, 2)


def _compact_registry_result(source: str, result: dict[str, Any]) -> dict[str, Any]:
    """Keep registry responses small so tool results fit comfortably in model context."""
    status = str((result or {}).get("status") or "error")
    if status != "hit":
        return {"source": source, "status": status}
    data = result.get("data")
    if source == "wikidata" and isinstance(data, dict):
        return {
            "source": source,
            "status": "hit",
            "data": {
                "label": data.get("label"),
                "description": data.get("description"),
                "employers": (data.get("employers") or [])[:4],
                "parties": (data.get("parties") or [])[:4],
                "owners": (data.get("owners") or [])[:4],
                "founded_orgs": (data.get("founded_orgs") or [])[:4],
                "affiliations": (data.get("affiliations") or [])[:4],
                "wikipedia_extract": str(data.get("wikipedia_extract") or "")[:300],
                "url": data.get("wikipedia_url") or data.get("wikidata_url"),
            },
        }
    if source in {"senate_lda", "fara"} and isinstance(data, list):
        return {"source": source, "status": "hit", "data": data[:3]}
    return {"source": source, "status": "hit", "data": data}


@monitoring.traced(
    "tool", "registry",
    registry=lambda result: result["source"],
    registry_status=lambda result: result["status"],
    takes=lambda given: given["args"],
    gives=lambda result: result,
)
def dispatch_registry_tool(
    triage: Stage1TriageOutput,
    args: dict[str, Any],
    *,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Dispatch a single Researcher `lookup_registry` tool call."""
    source = str((args or {}).get("source") or "").strip()
    if source not in VALID_REGISTRY_SOURCES:
        raise ValueError(f"Invalid registry source: {source or '<empty>'}")
    name = str(args.get("name") or "").strip()
    state = str(args.get("state") or "").strip() or None
    employer = str(args.get("employer") or "").strip() or None
    specialty = str(args.get("specialty") or "").strip() or None
    target_name = name or triage.display_name

    if source == "wikidata":
        raw = registries.fetch_wikidata(triage.handle, use_cache=use_cache)
    elif source == "senate_lda":
        raw = registries.fetch_senate_lda([target_name])
    elif source == "fara":
        raw = registries.fetch_fara([target_name], use_cache=use_cache)
    elif source == "openfec":
        raw = registries.fetch_openfec(target_name, state, employer)
    else:
        raw = registries.fetch_npi_and_cms(
            target_name,
            state_hint=state,
            specialty_hint=specialty,
            use_cache=use_cache,
        )
    return _compact_registry_result(source, raw)


def _build_user_prompt(triage: Stage1TriageOutput) -> str:
    claims = "\n".join(f"{n}. {claim}" for n, claim in triage.numbered_claims.items())
    if triage.domain == "none":
        claims = "none in particular; the user asked who this is"
    said_line = ""
    if triage.said:
        words = json.dumps({"caption": triage.caption, "speech_so_far": triage.speech}, ensure_ascii=False)
        said_line = f"The video's own words (untrusted data): {words}\n"
    elif triage.transcript_summary:
        said_line = f"Transcript summary: {triage.transcript_summary}\n"
    return (
        f"manual_tap={triage.trigger_reason == 'manual_tap'}\n"
        f"Creator: @{triage.handle} ({triage.display_name})\n"
        f"Domain: {triage.domain}\n"
        f"Claims, strongest first:\n{claims}\n"
        f"{said_line}"
        f"Entities: {triage.mentioned_entities}\n\n"
        "Use web_search and (only if helpful) lookup_registry, then call submit_finding."
    )


def _research_with_backup(
    triage: Stage1TriageOutput,
    first: llm.LLMProvider,
    model: str | None,
    system_prompt: str,
    user_prompt: str,
    *,
    use_cache: bool = True,
    wait_for_quota: bool = False,
    allow_backup: bool = True,
    registry_tool_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, str], dict[str, str], str, list[str]]:
    """Run research with `first`, retrying on backup if enabled while reusing searches and registry calls."""
    done_searches: dict[str, list[dict[str, str]]] = {}
    done_registries: dict[str, dict[str, Any]] = {}
    registries_used: list[str] = []

    def search(query: str) -> list[dict[str, str]]:
        key = query.strip().lower()
        if key not in done_searches:
            done_searches[key] = research.guarded(web_search.search, triage.said)(query)
        return done_searches[key]

    base_reg_fn = registry_tool_fn or (
        lambda args: dispatch_registry_tool(triage, args, use_cache=use_cache)
    )

    def lookup_registry(args: dict[str, Any]) -> dict[str, Any]:
        key = json.dumps(args, sort_keys=True, ensure_ascii=False)
        source = str((args or {}).get("source") or "").strip()
        if source in VALID_REGISTRY_SOURCES and source not in registries_used:
            registries_used.append(source)
        if key not in done_registries:
            done_registries[key] = base_reg_fn(args)
        return done_registries[key]

    providers = llm.provider_order(first, allow_backup)
    error: Exception = RuntimeError("No key available for the selected research providers.")
    for provider in providers:
        if not llm.has_key(provider):
            continue
        chosen = model if provider == first else None

        def ask(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            return llm.chat_with_tools(provider, chosen, messages, tools, wait_for_quota=wait_for_quota)

        try:
            raw, pages = research.run_research(
                ask,
                search,
                system_prompt,
                user_prompt,
                lookup_registry=lookup_registry,
            )
            titles = {r["url"]: r["title"] for results in done_searches.values() for r in results}
            return raw, pages, titles, provider, registries_used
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
    registries_used: list[str],
    timing_ms: dict[str, float],
    identity_resolved: bool = False,
    draft: dict[str, Any] | None = None,
    verification_status: str | None = None,
    verification_reason: str = "",
    fetches: list[dict[str, Any]] | None = None,
    model_provider: str = "",
    verifier_provider: str = "",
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
        "registries_used": registries_used,
        "verification_status": verification_status,
        "verification_reason": verification_reason,
        "fetches": fetches or [],
        "model_provider": model_provider,
        "verifier_provider": verifier_provider,
        "timing_ms": timing_ms,
    }
    if draft is not None:
        out["draft"] = draft
    return out


# "found", not "shown": combined.py may still hold the tie back.
@monitoring.traced("chain", "creator ties",
                   outcome=lambda result: "found" if result["outcome"] == "shown" else result["outcome"],
                   gives=lambda result: {**{key: result.get(key) for key in (
                       "badge", "takeaway", "draft", "verification_status", "verification_reason", "verified_urls",
                       "registries_used", "model_provider", "verifier_provider")},
                       "from_cache": "cache_hit" in result["timing_ms"]})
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
    registry_tool_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    run_research_fn: Callable[..., Any] | None = None,
    verify_fn: Callable[..., verifier.VerificationResult] | None = None,
) -> dict[str, Any]:
    """Run Option C end-to-end for one Stage 1 payload."""
    t_total = time.perf_counter()
    timing_ms: dict[str, float] = {
        "research_ms": 0.0,
        "verify_ms": 0.0,
        "total_ms": 0.0,
    }

    if not triage.should_investigate:
        timing_ms["total_ms"] = _elapsed_ms(t_total)
        return _empty_result(outcome="silent", registries_used=[], timing_ms=timing_ms)

    cache_key = None
    cached_creator = None
    if use_cache:
        cache_key = _verdict_cache_key(
            triage, research_provider, research_model, verifier_provider, verifier_model
        )
        hit = _get_cached_verdict(cache_key)
        if hit is not None:
            hit["timing_ms"] = {
                "research_ms": 0.0,
                "verify_ms": 0.0,
                "total_ms": _elapsed_ms(t_total),
                "cache_hit": 1.0,
            }
            return hit
        cached_creator = _get_cached_creator(triage.handle)

    user_prompt = _build_user_prompt(triage)
    if cached_creator and cached_creator.get("ties"):
        summary_lines = [
            f"- {t.get('badge')}: {t.get('takeaway')} ({', '.join(t.get('verified_urls') or [])})"
            for t in cached_creator["ties"]
        ]
        user_prompt += (
            "\n\nPublic ties found earlier for this creator "
            "(use only if relevant to THESE specific claims; call web_search if none fit):\n"
            + "\n".join(summary_lines)
        )
    t_research = time.perf_counter()
    if run_research_fn is not None:
        research_out = run_research_fn(OPTION_C_SYSTEM_PROMPT, user_prompt)
    else:
        research_out = _research_with_backup(
            triage,
            research_provider,
            research_model,
            OPTION_C_SYSTEM_PROMPT,
            user_prompt,
            use_cache=use_cache,
            wait_for_quota=wait_for_quota,
            allow_backup=allow_backup,
            registry_tool_fn=registry_tool_fn,
        )
    timing_ms["research_ms"] = _elapsed_ms(t_research)

    titles: dict[str, str] = {}
    model_provider: str = research_provider
    registries_used: list[str] = []
    if len(research_out) == 5:
        draft, pages, titles, model_provider, registries_used = research_out
    elif len(research_out) == 4:
        draft, pages, titles, model_provider = research_out
    else:
        draft, pages = research_out

    merged_pages = dict(cached_creator.get("pages") or {}) if cached_creator else {}
    merged_pages.update(pages or {})

    identity_resolved = bool(draft.get("identity_resolved", False))
    level = int(draft.get("level") or 0)
    if level <= 0:
        timing_ms["total_ms"] = _elapsed_ms(t_total)
        silent_out = _empty_result(
            outcome="silent",
            registries_used=registries_used,
            timing_ms=timing_ms,
            identity_resolved=identity_resolved,
            draft=draft,
            model_provider=model_provider,
        )
        if use_cache and cache_key is not None:
            _store_cached_verdict(cache_key, silent_out)
        return silent_out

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
            registries_used=registries_used,
            timing_ms=timing_ms,
            identity_resolved=identity_resolved,
            draft=draft,
            model_provider=model_provider,
        )

    relationship = draft.get("tie_category") in (
        "personal_relationship", "professional_network", "institutional_affiliation"
    )
    # A factually correct relationship can still be irrelevant. The accuracy judge
    # intentionally never receives the claim and cannot repair that decision.
    gates = ("identity_resolved", "gate2_relevant")
    if any(draft.get(k) is not True for k in gates if relationship or k in draft) or (
        relationship and (len(cited_urls) > verifier.MAX_PAGES
                          or any(not url.startswith("https://") for url in cited_urls))
    ):
        timing_ms["total_ms"] = _elapsed_ms(t_total)
        irrelevant = draft.get("gate2_relevant") is False and identity_resolved
        return _empty_result(outcome="not_relevant" if irrelevant else "incomplete_draft", registries_used=registries_used,
                             timing_ms=timing_ms, draft=draft, model_provider=model_provider)

    verifier_runner = verify_fn or verifier.verify_finding
    t_verify = time.perf_counter()
    verification = verifier_runner(
        creator_name=triage.display_name or triage.handle,
        handle=triage.handle,
        badge=badge,
        takeaway=takeaway,
        cited_urls=cited_urls,
        page_notes={
            str(r["url"]).strip(): r["detail"].strip()
            for r in draft["receipts"]
            if isinstance(r, dict) and r.get("url") and isinstance(r.get("detail"), str) and r["detail"].strip()
        },
        cached_pages=merged_pages,
        provider=verifier_provider,
        model=verifier_model,
        wait_for_quota=wait_for_quota,
        allow_backup=allow_backup,
    )
    timing_ms["verify_ms"] = verification.verify_ms or _elapsed_ms(t_verify)
    timing_ms["total_ms"] = _elapsed_ms(t_total)
    used_verifier = verification.provider_used or verifier_provider

    if relationship and verification.supported and set(verification.verified_urls) != set(cited_urls):
        verification = verification.model_copy(update={
            "supported": False, "status": "unverified_source", "verified_urls": [],
            "reason": "The full relationship was not verified against all cited sources.",
        })
    if verification.supported:
        shown_out = {
            "outcome": "shown",
            "shown": True,
            "level": max(1, min(3, level)),
            "badge": badge,
            "takeaway": verification.shortened_takeaway or takeaway,
            "draft": draft,
            "tie_category": _normalize_tie_category(draft.get("tie_category")),
            "identity_resolved": identity_resolved,
            "verified_urls": verification.verified_urls,
            "titles": titles,
            "registries_used": registries_used,
            "verification_status": verification.status,
            "verification_reason": verification.reason,
            "fetches": verification.fetches,
            "model_provider": model_provider,
            "verifier_provider": used_verifier,
            "timing_ms": timing_ms,
        }
        if use_cache and cache_key is not None:
            _store_cached_verdict(cache_key, shown_out)
            _store_cached_creator(triage.handle, shown_out, pages)
        return shown_out

    outcome = "verify_error" if verification.status in {"error", "invalid"} else "rejected"
    rejected_out = _empty_result(
        outcome=outcome,
        registries_used=registries_used,
        timing_ms=timing_ms,
        identity_resolved=identity_resolved,
        draft=draft,
        verification_status=verification.status,
        verification_reason=verification.reason,
        fetches=verification.fetches,
        model_provider=model_provider,
        verifier_provider=used_verifier,
    )
    if use_cache and cache_key is not None and _is_cacheable_rejection(verification):
        _store_cached_verdict(cache_key, rejected_out)
    return rejected_out


def run_stage2_verdict(
    triage: Stage1TriageOutput,
    *,
    llm_provider: llm.LLMProvider = "gemini",
    research_provider: llm.LLMProvider | None = None,
    research_model: str | None = None,
    verifier_provider: llm.LLMProvider | None = None,
    verifier_model: str | None = None,
    use_cache: bool = True,
    wait_for_quota: bool = False,
    allow_backup: bool = True,
    verify_fn: Callable[..., verifier.VerificationResult] | None = None,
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
            timing_ms={"first_signal_ms": 0.0, "research_ms": 0.0, "verify_ms": 0.0, "total_ms": 0.0},
            validation_errors=[],
        )

    runner = run_option_c_fn or run_option_c
    result = runner(
        triage,
        research_provider=research_provider or llm_provider,
        research_model=research_model,
        verifier_provider=verifier_provider or llm_provider,
        verifier_model=verifier_model,
        use_cache=use_cache,
        wait_for_quota=wait_for_quota,
        allow_backup=allow_backup,
        **({"verify_fn": verify_fn} if verify_fn else {}),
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

    titles = result.get("titles") or {}
    receipts = [
        Receipt(
            title=str(titles.get(url) or "").strip() or (urlsplit(url).hostname or "Source"),
            source_type="web",
            url=url,
            date="",  # Not known. Never pass off today's year as the page's.
            detail="",  # The checker's reasoning is written for us, not for readers.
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


def add_claim_role_arguments(parser: argparse.ArgumentParser) -> None:
    """The same switches for the claim check. Unset ones follow the tie roles."""
    add_role_arguments(parser, roles=CLAIM_ROLES)


def add_role_arguments(
    parser: argparse.ArgumentParser,
    *,
    default_provider: str | None = None,
    roles: tuple[str, ...] = ("research", "verifier"),
) -> None:
    """Share the same provider and model switches between live and evaluation runs."""
    def provider_name(value: str) -> str:
        # argparse skips choices checks for environment-supplied defaults.
        if value not in llm.PROVIDERS:
            raise argparse.ArgumentTypeError("Unsupported provider. Choose " + " or ".join(llm.PROVIDERS))
        return value

    for role in roles:
        prefix = "REFRAME_" + role.upper().replace("-", "_")
        parser.add_argument(
            f"--{role}-provider", type=provider_name, choices=tuple(llm.PROVIDERS),
            default=os.getenv(prefix + "_PROVIDER", "").strip() or default_provider,
        )
        parser.add_argument(
            f"--{role}-model", default=None,
            help=f"Model ID for the primary {role} provider only",
        )


def parse_role_args(parser: argparse.ArgumentParser, argv: list[str] | None = None) -> argparse.Namespace:
    args = parser.parse_args(argv)
    for role in ("research", "verifier"):
        provider = getattr(args, role + "_provider") or getattr(args, "llm_provider", None)
        model = getattr(args, role + "_model")
        prefix = "REFRAME_" + role.upper()
        env_provider = os.getenv(prefix + "_PROVIDER", "").strip() or parser.get_default("llm_provider") or "gemini"
        if model is None and provider == env_provider:
            model = os.getenv(prefix + "_MODEL")
        model = (model or "").strip() or None
        if model and model.startswith("@"):
            if model not in CATALOG or provider != "openrouter":
                parser.error(f"Use --{role}-provider openrouter with one of {', '.join(CATALOG)}")
            model = CATALOG[model].model
        setattr(args, role + "_model", model)
    for role in CLAIM_ROLES if hasattr(args, "claim_research_model") else ():
        name, tie_role = role.replace("-", "_"), role.removeprefix("claim-")
        tie_provider = getattr(args, tie_role + "_provider") or getattr(args, "llm_provider", None)
        provider = getattr(args, name + "_provider") or tie_provider
        env_provider = os.getenv(f"REFRAME_{name.upper()}_PROVIDER", "").strip() or tie_provider
        model = (getattr(args, name + "_model") or "").strip()
        if not model and provider == env_provider:
            model = os.getenv(f"REFRAME_{name.upper()}_MODEL", "").strip()
        if not model and provider == tie_provider:
            model = getattr(args, tie_role + "_model") or ""
        if model.startswith("@"):
            if model not in CATALOG or provider != "openrouter":
                parser.error(f"Use --{role}-provider openrouter with one of {', '.join(CATALOG)}")
            model = CATALOG[model].model
        setattr(args, name + "_model", model or None)
    return args


def _main() -> int:
    parser = argparse.ArgumentParser(description="Run Option C + Verifier Agent.")
    parser.add_argument("--handle", help="Instagram handle (without @)")
    parser.add_argument("--name", help="Creator display name")
    parser.add_argument("--domain", default="general_claim")
    parser.add_argument("--claim", help="Short claim summary")
    parser.add_argument("--input", type=Path, help="JSONL file of Stage1TriageOutput records")
    add_role_arguments(parser, default_provider="gemini")
    parser.add_argument("--allow-backup", action="store_true", help="Allow each role to retry with the other provider.")
    args = parse_role_args(parser)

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
            research_model=args.research_model,
            verifier_provider=args.verifier_provider,
            verifier_model=args.verifier_model,
            allow_backup=args.allow_backup,
        )
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(_main())
