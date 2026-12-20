"""Stage 2 parallel retrieval (free registries + grounded web search) and synthesis.

Modes:
- `offline`: Stage 0 fast-path + live free official registries + deterministic
  compliant synthesis ($0, no LLM API key required).
- `live`: runs free official registries in parallel with Gemini 2.5 Flash
  Google Search grounding (strictly sending `{handle, display_name, domain,
  claim_query, mentioned_entities}` — never raw transcripts), then synthesizes
  the verdict under `docs/wording-rules.md` with strict URL allowlist checking.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

from registries import run_all_registries
from schemas import Receipt, Stage1TriageOutput, Stage2Verdict, TieCategory
from validator import MANUAL_TAP_EMPTY_TAKEAWAY, is_banned_domain, validate_verdict

GEMINI_STAGE2_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-2.5-flash:generateContent"
)


def _format_usd(amount: float) -> str:
    if amount >= 1_000_000:
        return f"${amount / 1_000_000:.1f}M"
    if amount >= 10_000:
        return f"${amount / 1_000:.0f}K"
    return f"${amount:,.0f}"


def _extract_year(text: str, fallback: str = "2026") -> str:
    m = re.search(r"\b(19|20)\d{2}\b", text or "")
    return m.group(0) if m else fallback


def _collect_allowed_urls_from_registries(reg_bundle: dict[str, Any]) -> set[str]:
    urls: set[str] = set()
    sources = reg_bundle.get("sources", {})
    wd = (sources.get("wikidata") or {}).get("data") or {}
    for k in ("wikidata_url", "wikipedia_url"):
        if wd.get(k):
            urls.add(wd[k])
    cms = (sources.get("cms_open_payments") or {}).get("data") or {}
    for k in ("npi_url", "cms_url"):
        if cms.get(k):
            urls.add(cms[k])
    for match in (sources.get("senate_lda") or {}).get("data") or []:
        if match.get("filing_document_url"):
            urls.add(match["filing_document_url"])
    fec = (sources.get("openfec") or {}).get("data") or {}
    if fec.get("url"):
        urls.add(fec["url"])
    for match in (sources.get("fara") or {}).get("data") or []:
        if match.get("url"):
            urls.add(match["url"])
    return urls


def _gemini_grounded_search(triage: Stage1TriageOutput) -> dict[str, Any]:
    """Run Gemini 2.5 Flash Google Search grounding with privacy-safe payload only."""
    t0 = time.perf_counter()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {"status": "skipped", "elapsed_ms": 0.0, "summary": "", "chunks": []}

    prompt = (
        "Search reputable journalism, official filings, and first-party bios/statements "
        "ONLY for documented ties relevant to the creator and topic below. "
        "Do NOT include gossip, Reddit, TMZ, or rumors.\n\n"
        f"Creator handle: @{triage.handle}\n"
        f"Display name: {triage.display_name}\n"
        f"Topic domain: {triage.domain}\n"
        f"Claim summary: {triage.claim_query}\n"
        f"Entities: {', '.join(triage.mentioned_entities)}\n\n"
        "List concrete, dated primary facts (roles, ownership, employers, sponsorships, "
        "agency signings, donations, lobbying, rallies/appearances) with dates and amounts."
    )
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.0},
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        GEMINI_STAGE2_URL,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "User-Agent": "ReframeSpike/0.1 (contact@reframe.ai)",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        cand = payload.get("candidates", [{}])[0]
        parts = cand.get("content", {}).get("parts", [])
        summary = " ".join(p.get("text", "") for p in parts if "text" in p).strip()
        raw_chunks = (cand.get("groundingMetadata") or {}).get("groundingChunks") or []
        chunks: list[dict[str, str]] = []
        for ch in raw_chunks:
            web = ch.get("web") or {}
            uri = str(web.get("uri") or "").strip()
            title = str(web.get("title") or "").strip()
            if uri.startswith("https://") and not is_banned_domain(uri):
                chunks.append({"uri": uri, "title": title})
        return {
            "status": "hit" if chunks else "miss",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "summary": summary[:2000],
            "chunks": chunks[:12],
        }
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:240]
        return {
            "status": "error",
            "error": f"HTTP {exc.code}: {detail}",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "summary": "",
            "chunks": [],
        }
    except Exception as exc:
        return {
            "status": "error",
            "error": str(exc)[:180],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "summary": "",
            "chunks": [],
        }


def _gemini_synthesize(
    triage: Stage1TriageOutput,
    reg_bundle: dict[str, Any],
    grounding: dict[str, Any],
    allowed_urls: set[str],
) -> tuple[Stage2Verdict, float]:
    t0 = time.perf_counter()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required for live synthesis.")

    compact_evidence = {
        "registries": reg_bundle.get("sources", {}),
        "web_grounding_summary": grounding.get("summary", ""),
        "web_grounding_sources": grounding.get("chunks", []),
        "allowed_urls": sorted(allowed_urls),
    }

    system_rules = (
        "You are Reframe's evidence synthesizer. Strictly follow docs/wording-rules.md:\n"
        "1. Plain English badge (2-4 words max) + 1 plain sentence takeaway (<=200 chars) "
        "including a year/date (e.g. '2025', '2022-present', 'in this post').\n"
        "2. State the tie — NEVER claim motive.\n"
        "3. Primary receipts only — cite ONLY exact URLs from allowed_urls.\n"
        "4. Match Evidence Strength Scale:\n"
        "   - Level 0: weak/unverified/irrelevant to claim_query -> badge=null, receipts=[].\n"
        "   - Level 1: single verified event/appearance -> state literally (no permanent label).\n"
        "   - Level 2: multiple/material ties (FEC, LDA, CMS, repeated appearances).\n"
        "   - Level 3: explicit paid role, ownership/co-founder, disclosed ad, repeated first-party advocacy.\n"
        "5. Gate 2 relevance: if a tie does NOT relate to claim_query, return level=0.\n"
        "6. BANNED words (never output): because, paid to say, paid off, shill, grifter, "
        "propaganda, biased, pushing an agenda, corrupt, bought, conflict of interest, "
        "allegedly, rumored, people say, critics claim, reportedly linked, accused of, "
        "may have a material connection, potential affiliation, could be influenced by, "
        "clean, unbiased, independent, no conflicts, trustworthy.\n"
        "If level==0 and manual_tap is true, takeaway MUST be exactly: "
        f"'{MANUAL_TAP_EMPTY_TAKEAWAY}'"
    )

    user_prompt = (
        f"manual_tap={triage.trigger_reason == 'manual_tap'}\n"
        f"Creator: @{triage.handle} ({triage.display_name})\n"
        f"Domain: {triage.domain}\n"
        f"Claim summary: {triage.claim_query}\n"
        f"Entities: {triage.mentioned_entities}\n\n"
        f"Evidence JSON:\n{json.dumps(compact_evidence)[:12000]}\n\n"
        "Return strict JSON matching:\n"
        '{"level": 0|1|2|3, "badge": str|null, "takeaway": str, '
        '"tie_category": "in_post_ad"|"ownership_equity"|"medical_pharma"|'
        '"political_media"|"political_donations"|"institutional_lobbying"|'
        '"foreign_agent"|"agency_rep"|"none", "gate2_relevant": bool, '
        '"identity_resolved": bool, "receipts": [{"title": str, "source_type": str, '
        '"url": str, "date": str, "detail": str}]}'
    )

    body = json.dumps(
        {
            "systemInstruction": {"parts": [{"text": system_rules}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
                "maxOutputTokens": 700,
            },
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        GEMINI_STAGE2_URL,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "User-Agent": "ReframeSpike/0.1 (contact@reframe.ai)",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=12.0) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    raw = json.loads(payload["candidates"][0]["content"]["parts"][0]["text"])
    receipts = [
        Receipt(
            title=str(r.get("title", "Source")),
            source_type=str(r.get("source_type", "web")),
            url=str(r.get("url", "")),
            date=str(r.get("date", "")),
            detail=str(r.get("detail", "")),
        )
        for r in raw.get("receipts", [])
        if isinstance(r, dict)
    ]
    verdict = Stage2Verdict(
        level=int(raw.get("level", 0)),
        badge=raw.get("badge"),
        takeaway=str(raw.get("takeaway", "")),
        receipts=receipts,
        tie_category=raw.get("tie_category", "none"),
        gate2_relevant=bool(raw.get("gate2_relevant", False)),
        identity_resolved=bool(raw.get("identity_resolved", reg_bundle.get("identity_resolved", False))),
    )
    return verdict, round((time.perf_counter() - t0) * 1000.0, 2)


def _offline_synthesize(triage: Stage1TriageOutput, reg_bundle: dict[str, Any]) -> Stage2Verdict:
    """Deterministic registry-only synthesis strictly following docs/wording-rules.md."""
    sources = reg_bundle.get("sources", {})
    wd = (sources.get("wikidata") or {}).get("data") or {}
    cms = (sources.get("cms_open_payments") or {}).get("data") or {}
    lda_list = (sources.get("senate_lda") or {}).get("data") or []
    fec = (sources.get("openfec") or {}).get("data") or {}
    fara_list = (sources.get("fara") or {}).get("data") or []
    identity_resolved = bool(reg_bundle.get("identity_resolved", False))
    manual_tap = triage.trigger_reason == "manual_tap"

    # Priority 1: CMS Open Payments for health/pharma claims (Level 2)
    if triage.domain == "health_pharma" and cms and cms.get("total_usd", 0) > 0:
        total = float(cms["total_usd"])
        years = sorted(cms.get("years") or ["2025"])
        yr_str = f"{years[0]}–{years[-1]}" if len(years) > 1 else str(years[0])
        top_mfg = (cms.get("top_manufacturers") or [{}])[0].get("name", "medical manufacturers").title()
        return Stage2Verdict(
            level=2,
            badge="Pharma payments",
            takeaway=f"Received {_format_usd(total)} in Open Payments from firms led by {top_mfg} (CMS, {yr_str}).",
            receipts=[
                Receipt(
                    title="CMS Open Payments",
                    source_type="cms_open_payments",
                    url=cms["cms_url"],
                    date=yr_str,
                    detail=f"NPI {cms['npi']}: {cms.get('row_count', 0)} records totaling {_format_usd(total)}.",
                )
            ],
            tie_category="medical_pharma",
            gate2_relevant=True,
            identity_resolved=True,
        )

    # Priority 2: DOJ FARA active registrant match (Level 2)
    if fara_list:
        m = fara_list[0]
        yr = _extract_year(m.get("registration_date", ""), "2026")
        return Stage2Verdict(
            level=2,
            badge="FARA-linked org",
            takeaway=f"Connected to {m['registrant_name']}, registered under DOJ FARA (reg. {yr}).",
            receipts=[
                Receipt(
                    title="DOJ FARA Registry",
                    source_type="fara",
                    url=m["url"],
                    date=yr,
                    detail=f"Registration #{m.get('registration_number', '')}: {m['registrant_name']}.",
                )
            ],
            tie_category="foreign_agent",
            gate2_relevant=True,
            identity_resolved=identity_resolved,
        )

    # Priority 3: Verified Wikidata identity + relevant political/media/ownership tie
    if wd:
        label = wd.get("label") or triage.display_name
        desc = wd.get("description") or ""
        wd_url = wd.get("wikipedia_url") or wd.get("wikidata_url")
        employers = wd.get("employers") or []
        parties = wd.get("parties") or []
        owners = wd.get("owners") or []
        founded = wd.get("founded_orgs") or []
        extract = wd.get("wikipedia_extract") or ""
        yr = _extract_year(extract, "2026")

        # Ownership / co-founder tie matching mentioned entity (Level 3)
        if founded:
            ent_low = {e.lower() for e in triage.mentioned_entities}
            matching_founded = [f for f in founded if f.lower() in ent_low]
            if matching_founded and wd_url:
                org = matching_founded[0]
                return Stage2Verdict(
                    level=3,
                    badge="Co-founder",
                    takeaway=f"Listed as founder/co-founder of {org} (Wikidata, {yr}).",
                    receipts=[
                        Receipt(
                            title="Wikidata / Wikipedia",
                            source_type="wikidata",
                            url=wd_url,
                            date=yr,
                            detail=f"{label}: {desc}",
                        )
                    ],
                    tie_category="ownership_equity",
                    gate2_relevant=True,
                    identity_resolved=True,
                )

        # Corporate owner tie relevant to tech/media claims (Level 3)
        if owners and triage.domain in {"corporate_tech", "politics_policy", "finance_crypto"} and wd_url:
            owner = owners[0]
            return Stage2Verdict(
                level=3,
                badge=f"Owned by {owner.split()[0]}" if len(owner.split()[0]) <= 12 else "Corporate owned",
                takeaway=f"Owned by {owner} (Wikidata, {yr}).",
                receipts=[
                    Receipt(
                        title="Wikidata / Wikipedia",
                        source_type="wikidata",
                        url=wd_url,
                        date=yr,
                        detail=f"{label} — owner: {owner}.",
                    )
                ],
                tie_category="ownership_equity",
                gate2_relevant=True,
                identity_resolved=True,
            )

        # Political / media network role on politics_policy claims (Level 2 or 3)
        if triage.domain == "politics_policy" and wd_url:
            role_bits = []
            if parties:
                role_bits.append(f"party: {parties[0]}")
            if employers:
                role_bits.append(f"employer: {employers[0]}")
            if not role_bits and re.search(r"(political|strategist|commentator|host|lawyer|party|activist|campaign|think tank)", desc, re.IGNORECASE):
                role_bits.append(desc.rstrip("."))
            if role_bits:
                level = 3 if (employers or parties) else 2
                badge = "Political profile" if not parties else f"{parties[0].split()[0]} tie"
                if len(badge.split()) > 4:
                    badge = "Political tie"
                receipts = [
                    Receipt(
                        title="Wikidata / Wikipedia",
                        source_type="wikidata",
                        url=wd_url,
                        date=yr,
                        detail=f"{label} — {'; '.join(role_bits)}.",
                    )
                ]
                tie_cat: TieCategory = "political_media"
                if fec and fec.get("sample_total_usd", 0) > 0:
                    fec_yr = _extract_year(fec.get("latest_date", ""), "2025")
                    receipts.append(
                        Receipt(
                            title="OpenFEC",
                            source_type="openfec",
                            url=fec["url"],
                            date=fec_yr,
                            detail=f"Sample filings total {_format_usd(fec['sample_total_usd'])} ({fec['sample_count']} records).",
                        )
                    )
                    tie_cat = "political_donations"
                if lda_list:
                    l0 = lda_list[0]
                    lyr = str((l0.get("years") or [2025])[0])
                    receipts.append(
                        Receipt(
                            title="U.S. Senate LDA",
                            source_type="senate_lda",
                            url=l0["filing_document_url"],
                            date=lyr,
                            detail=f"{l0['client_name']} — {l0['filing_count']} lobbying filings.",
                        )
                    )
                return Stage2Verdict(
                    level=level,
                    badge=badge,
                    takeaway=f"{label}: {desc} (Wikidata, {yr})." if not role_bits or desc else f"{label}: {'; '.join(role_bits)} (Wikidata, {yr}).",
                    receipts=receipts,
                    tie_category=tie_cat,
                    gate2_relevant=True,
                    identity_resolved=True,
                )

    # Priority 4: Senate LDA lobbying filings scoped to verified org entity (Level 2)
    if lda_list and triage.domain in {"politics_policy", "health_pharma", "corporate_tech", "finance_crypto"}:
        m = lda_list[0]
        yr = str((m.get("years") or [2025])[0])
        amt_note = f", sample reported {_format_usd(m['sample_reported_usd'])}" if m.get("sample_reported_usd", 0) > 0 else ""
        return Stage2Verdict(
            level=2,
            badge="Lobbies Congress",
            takeaway=f"{m['client_name']} has {m['filing_count']} Senate LDA lobbying filings{amt_note} (LDA, {yr}).",
            receipts=[
                Receipt(
                    title="U.S. Senate LDA",
                    source_type="senate_lda",
                    url=m["filing_document_url"],
                    date=yr,
                    detail=f"Matched entity {m['query_org']} ({m['filing_count']} filings).",
                )
            ],
            tie_category="institutional_lobbying",
            gate2_relevant=True,
            identity_resolved=identity_resolved,
        )

    # Priority 5: OpenFEC donations (only fires if strict identity gate passed)
    if fec and fec.get("sample_total_usd", 0) > 0 and triage.domain == "politics_policy":
        yr = _extract_year(fec.get("latest_date", ""), "2025")
        cmte = (fec.get("committees") or ["political committee"])[0]
        return Stage2Verdict(
            level=2,
            badge="Campaign donor",
            takeaway=f"Recorded {_format_usd(fec['sample_total_usd'])} in sample contributions incl. {cmte} (FEC, {yr}).",
            receipts=[
                Receipt(
                    title="OpenFEC Schedule A",
                    source_type="openfec",
                    url=fec["url"],
                    date=yr,
                    detail=f"{fec['sample_count']} recent filings matched verified name + state/employer.",
                )
            ],
            tie_category="political_donations",
            gate2_relevant=True,
            identity_resolved=True,
        )

    # Otherwise: Level 0 (silence, or exact manual-tap disclaimer)
    return Stage2Verdict(
        level=0,
        badge=None,
        takeaway=MANUAL_TAP_EMPTY_TAKEAWAY if manual_tap else "",
        receipts=[],
        tie_category="none",
        gate2_relevant=False,
        identity_resolved=identity_resolved,
    )


def run_stage2_with_meta(
    triage: Stage1TriageOutput,
    mode: Literal["offline", "live"] = "offline",
    use_cache: bool = True,
) -> tuple[Stage2Verdict, dict[str, Any]]:
    """Execute Stage 2 and return `(Stage2Verdict, meta)` for evaluation reporting."""
    t_total = time.perf_counter()
    manual_tap = triage.trigger_reason == "manual_tap"

    # Gate 1 silent: 0 lookups, 0 badge, 0 ms.
    if not triage.should_investigate:
        verdict = Stage2Verdict(
            level=0,
            badge=None,
            takeaway="",
            receipts=[],
            tie_category="none",
            gate2_relevant=False,
            identity_resolved=False,
            timing_ms={"first_signal_ms": 0.0, "registries_ms": 0.0, "total_ms": 0.0},
        )
        verdict.validation_errors = validate_verdict(verdict, manual_tap=False)
        return verdict, {"sources": {}, "grounding_status": "skipped", "cache_hit": False}

    # Stage 0 instant fast-path: IG Ad or explicit in-post disclosure (0 ms, Level 3).
    if triage.trigger_reason in {"ig_ad", "in_post_disclosure"}:
        brand = triage.in_post_brand or triage.display_name or triage.handle
        takeaway = (
            f"Disclosed paid ad from {brand} in this post."
            if triage.trigger_reason == "ig_ad"
            else f"Disclosed paid partnership with {brand} in this post."
        )
        verdict = Stage2Verdict(
            level=3,
            badge="Paid promo",
            takeaway=takeaway,
            receipts=[
                Receipt(
                    title="In-post disclosure",
                    source_type="in_post",
                    url=f"in-post://{triage.handle}",
                    date="in this post",
                    detail=f"Detected via {triage.trigger_reason} at {triage.trigger_time_sec:.1f}s.",
                )
            ],
            tie_category="in_post_ad",
            gate2_relevant=True,
            identity_resolved=True,
            timing_ms={"first_signal_ms": 0.0, "registries_ms": 0.0, "total_ms": round((time.perf_counter() - t_total) * 1000.0, 2)},
        )
        verdict.validation_errors = validate_verdict(verdict, manual_tap=False)
        return verdict, {"sources": {}, "grounding_status": "skipped", "cache_hit": False}

    # Run free official registries (and Gemini grounded web search in live mode) in parallel.
    grounding: dict[str, Any] = {"status": "skipped", "elapsed_ms": 0.0, "summary": "", "chunks": []}
    with ThreadPoolExecutor(max_workers=2) as pool:
        reg_fut = pool.submit(run_all_registries, triage, use_cache)
        ground_fut = pool.submit(_gemini_grounded_search, triage) if mode == "live" else None
        reg_bundle = reg_fut.result()
        if ground_fut is not None:
            grounding = ground_fut.result()

    allowed_urls = _collect_allowed_urls_from_registries(reg_bundle)
    for ch in grounding.get("chunks", []):
        if ch.get("uri"):
            allowed_urls.add(ch["uri"])

    synth_ms = 0.0
    if mode == "live":
        verdict, synth_ms = _gemini_synthesize(triage, reg_bundle, grounding, allowed_urls)
    else:
        verdict = _offline_synthesize(triage, reg_bundle)

    # Guarantee exact empty takeaway on manual tap if level 0
    if verdict.level == 0 and manual_tap:
        verdict.takeaway = MANUAL_TAP_EMPTY_TAKEAWAY
        verdict.badge = None

    total_ms = round((time.perf_counter() - t_total) * 1000.0, 2)
    reg_ms = float(reg_bundle.get("total_ms", 0.0))
    first_signal_ms = reg_ms if verdict.level > 0 else total_ms
    verdict.timing_ms = {
        "first_signal_ms": first_signal_ms,
        "registries_ms": reg_ms,
        "grounding_ms": float(grounding.get("elapsed_ms", 0.0)),
        "synth_ms": synth_ms,
        "total_ms": total_ms,
    }
    verdict.validation_errors = validate_verdict(
        verdict,
        allowed_urls=allowed_urls if mode == "live" else allowed_urls,
        manual_tap=manual_tap,
    )
    meta = {
        "sources": reg_bundle.get("sources", {}),
        "grounding_status": grounding.get("status", "skipped"),
        "cache_hit": bool(reg_bundle.get("cache_hit", False)),
        "verified_name": reg_bundle.get("verified_name"),
    }
    return verdict, meta


def run_stage2(
    triage: Stage1TriageOutput,
    mode: Literal["offline", "live"] = "offline",
    use_cache: bool = True,
) -> Stage2Verdict:
    """Convenience wrapper returning only `Stage2Verdict`."""
    verdict, _ = run_stage2_with_meta(triage, mode=mode, use_cache=use_cache)
    return verdict
