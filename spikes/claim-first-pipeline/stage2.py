"""Stage 2 parallel retrieval (free registries + pluggable web search) and synthesis.

Modes:
- `offline`: Stage 0 fast-path + live free official registries + pluggable web
  search (`free` = Google News RSS + Wikipedia Search by default) + deterministic
  compliant synthesis ($0, no LLM API key required).
- `live`: runs free official registries in parallel with pluggable web search
  (strictly sending `{handle, display_name, domain, claim_query,
  mentioned_entities}` — never raw transcripts), then synthesizes the verdict
  via pluggable LLM (`groq` -> `openai/gpt-oss-120b` Free Tier by default;
  `gemini` -> `gemini-helium`) under `docs/wording-rules.md` with strict URL
  allowlist checking.
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal, get_args

from llm import (
    LLMProvider,
    build_gemini_stage2_payload,
    call_llm_json,
    default_model_for,
)
from registries import is_matching_lda_client, run_all_registries
from schemas import Receipt, Stage1TriageOutput, Stage2Verdict, TieCategory
from search import SearchProvider, search_web
from validator import MANUAL_TAP_EMPTY_TAKEAWAY, validate_verdict

DEFAULT_STAGE2_MODEL = default_model_for("groq", "stage2")

__all__ = [
    "DEFAULT_STAGE2_MODEL",
    "build_gemini_stage2_payload",
    "run_stage2",
    "run_stage2_with_meta",
]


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


def _compact_evidence_for_llm(
    reg_bundle: dict[str, Any],
    web_search: dict[str, Any],
    allowed_urls: set[str],
) -> str:
    """Keep Stage 2 evidence valid JSON (<=6000 chars) while preserving registry URLs."""
    sources = reg_bundle.get("sources", {})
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

    registry_urls = sorted(_collect_allowed_urls_from_registries(reg_bundle))
    compact_web = [
        {
            "title": str(r.get("title") or "")[:100],
            "publisher": str(r.get("publisher") or ""),
            "date": str(r.get("date") or "")[:16],
            "url": str(r.get("url") or ""),
            "snippet": str(r.get("snippet") or "")[:140],
        }
        for r in (web_search.get("results") or [])[:5]
        if r.get("url")
    ]

    def _build_blob(web_items: list[dict[str, str]]) -> str:
        ordered_urls: list[str] = list(registry_urls)
        seen = set(ordered_urls)
        for item in web_items:
            u = item["url"]
            if u in allowed_urls and u not in seen:
                seen.add(u)
                ordered_urls.append(u)
        blob = {
            "registries": compact_regs,
            "web_search": web_items,
            "allowed_urls": ordered_urls,
        }
        return json.dumps(blob, ensure_ascii=False)

    serialized = _build_blob(compact_web)
    while len(serialized) > 6000 and compact_web:
        compact_web.pop()
        serialized = _build_blob(compact_web)
    return serialized


def _llm_synthesize(
    triage: Stage1TriageOutput,
    reg_bundle: dict[str, Any],
    web_search: dict[str, Any],
    allowed_urls: set[str],
    provider: LLMProvider = "groq",
    model: str | None = None,
) -> tuple[Stage2Verdict, float]:
    t0 = time.perf_counter()
    evidence_str = _compact_evidence_for_llm(reg_bundle, web_search, allowed_urls)

    system_rules = (
        "You are Reframe's evidence synthesizer. Strictly follow docs/wording-rules.md:\n"
        "1. Plain English badge (2-4 words max) + 1 plain sentence takeaway (<=200 chars) "
        "including a year/date (e.g. '2025', '2022-present', '1973', 'in this post'). "
        "Every receipt MUST also include a non-empty date/year.\n"
        "2. State the documented tie — NEVER claim motive or guess why they posted. Receipts prove payments, roles and filings, not effects: "
        "never say or imply that anyone influenced, shaped or swayed policy, lawmakers or opinion.\n"
        "3. Primary receipts only — cite ONLY exact URLs from allowed_urls (prefer registry/Wikipedia URLs over news links when both document the tie).\n"
        "4. Evidence Strength Scale:\n"
        "   - Level 0: weak/unverified/common-name mismatch/irrelevant to domain -> badge=null, receipts=[].\n"
        "   - Level 1: single verified public event/appearance (e.g. campaign rally appearance) -> state literally, no permanent label.\n"
        "   - Level 2: documented institutional/ideological/lobbying/donor/pharma tie (e.g. think tank, political strategist/commentator, Senate LDA filings, FEC donations, CMS Open Payments, relevant lawsuit).\n"
        "   - Level 3: explicit paid role, product/brand co-founder or owner, political party/media network founder, disclosed ad, or repeated first-party advocacy.\n"
        "5. Gate 2 relevance (two general ways a documented tie matters):\n"
        "   - (a) Direct tie to a mentioned entity: financial, ownership, employment, agency, legal, donor, or campaign tie to a brand, org, or person named in the Reel.\n"
        "   - (b) Documented stake in the arena: when the Reel argues a stance on public policy, politics, labor, regulation, healthcare, or finance "
        "(even if domain is corporate_tech or finance_crypto because a company is used as an example in a policy or regulatory debate), "
        "a creator's documented partisan media founder/host role, political party/campaign role, think tank, lobbying group, pharma/industry payments, or investment fund IS relevant. "
        "Do NOT return level=0 merely because they lack a direct tie to a company mentioned as an example — surface their documented ideological, media, lobbying, or financial stake in that arena.\n"
        "   - News results: IGNORE articles that are only hot takes, opinion reactions, or generic topic coverage. "
        "ONLY cite a news article if it documents an actual financial, ownership, employment, legal/lobbying, donor, or campaign tie.\n"
        "   - Guardrail: Return level=0 if the creator only has a generic job title with no partisan/lobbying/financial/ownership stake, "
        "if the Reel is unrelated entertainment/sports/lifestyle, or if identity does not clearly match the creator.\n"
        "6. Senate LDA filings report what an org SPENT on lobbying. The money goes to staff and lobbying firms, "
        "never to the Senate, Congress, or lawmakers. Use badge 'Lobbies Congress'. Say '[Org] reported $X in lobbying expenses "
        "for [spend_period]' using lobbying_spend_usd exactly; if it is null, give NO dollar amount. Do not say what the lobbying was about; the evidence does not state it.\n"
        "7. BANNED words (never output in badge, takeaway, or receipt title/detail): because, paid to say, paid off, shill, grifter, "
        "propaganda, biased, pushing an agenda, corrupt, bought, conflict of interest, "
        "allegedly, rumored, people say, critics claim, reportedly linked, accused of, "
        "may have a material connection, potential affiliation, could be influenced by, "
        "clean, unbiased, independent, no conflicts, trustworthy, lobbying payments, payments to Congress/the Senate.\n"
        "If level==0 and manual_tap is true, takeaway MUST be exactly: "
        f"'{MANUAL_TAP_EMPTY_TAKEAWAY}'"
    )

    user_prompt = (
        f"manual_tap={triage.trigger_reason == 'manual_tap'}\n"
        f"Creator: @{triage.handle} ({triage.display_name})\n"
        f"Domain: {triage.domain}\n"
        f"Claim summary: {triage.claim_query}\n"
        f"Entities: {triage.mentioned_entities}\n\n"
        f"Evidence JSON:\n{evidence_str}\n\n"
        "Return strict JSON matching:\n"
        '{"level": 0|1|2|3, "badge": str|null, "takeaway": str, '
        '"tie_category": "in_post_ad"|"ownership_equity"|"medical_pharma"|'
        '"political_media"|"political_donations"|"institutional_lobbying"|'
        '"foreign_agent"|"agency_rep"|"none", "gate2_relevant": bool, '
        '"identity_resolved": bool, "receipts": [{"title": str, "source_type": str, '
        '"url": str, "date": str, "detail": str}]}'
    )

    raw = call_llm_json(
        provider=provider,
        model=model,
        system_prompt=system_rules,
        user_prompt=user_prompt,
        stage="stage2",
    )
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
    raw_level = int(raw.get("level", 0))
    level = max(0, min(3, raw_level))
    valid_categories = set(get_args(TieCategory))
    raw_cat = str(raw.get("tie_category", "none") or "none")
    tie_category: TieCategory = raw_cat if raw_cat in valid_categories else "none"  # type: ignore[assignment]
    verdict = Stage2Verdict(
        level=level,
        badge=raw.get("badge"),
        takeaway=str(raw.get("takeaway", "")),
        receipts=receipts,
        tie_category=tie_category,
        gate2_relevant=bool(raw.get("gate2_relevant", False)),
        identity_resolved=bool(raw.get("identity_resolved", reg_bundle.get("identity_resolved", False))),
    )
    _state_only_what_sources_show(verdict, triage, reg_bundle)
    if not verdict.gate2_relevant and verdict.level > 0:
        verdict = Stage2Verdict(
            level=0,
            badge=None,
            takeaway=(
                MANUAL_TAP_EMPTY_TAKEAWAY
                if triage.trigger_reason == "manual_tap"
                else "No relevant documented ties found as of 2026."
            ),
            receipts=[],
            tie_category="none",
            gate2_relevant=False,
            identity_resolved=verdict.identity_resolved,
        )
    return verdict, round((time.perf_counter() - t0) * 1000.0, 2)


# A trailing clause that adds an effect the sources do not show, e.g. ", influencing policy".
# Without a comma, only "influencing"/"swaying" are cut, and never right after a word that needs them.
_EFFECT_CLAUSE_RE = re.compile(
    r"(?:,\s*(?:(?:and|thereby|thus)\s+)?"
    r"(?:influenc|shap|sway|affect|impact|reflect|show|demonstrat|highlight|indicat|underscor)ing"
    r"|(?<!\bin)(?<!\bof)(?<!\bat)(?<!\bby)(?<!\bfor)(?<!\band)\s+(?:influenc|sway)ing)"
    r"\b(?:[^.;(]|\.(?=\d))*",
    re.IGNORECASE,
)


def _state_only_what_sources_show(
    verdict: Stage2Verdict, triage: Stage1TriageOutput, reg_bundle: dict[str, Any]
) -> None:
    """Drop unproven effects from LLM wording; word Senate lobbying filings from the data itself."""
    lda = (reg_bundle.get("sources", {}).get("senate_lda") or {}).get("data") or []
    by_url = {m["filing_document_url"]: m for m in lda if m.get("filing_document_url")}
    for r in verdict.receipts:
        if match := by_url.get(r.url):
            r.title, r.source_type = "U.S. Senate LDA", "senate_lda"
            r.date = str((match.get("years") or [r.date])[0])
            r.detail = f"{_lda_summary(match)}."
        else:
            r.detail = _EFFECT_CLAUSE_RE.sub("", r.detail)
    verdict.takeaway = _EFFECT_CLAUSE_RE.sub("", verdict.takeaway)

    # The whole sentence is safe to replace only when the creator is the org that filed;
    # otherwise it may also carry the person's own tie to that org.
    cited = [by_url.get(r.url) for r in verdict.receipts]
    if verdict.level > 0 and cited and all(cited):
        match = cited[0]
        org = match.get("query_org") or match["client_name"]
        if any(is_matching_lda_client(org, name) for name in (triage.handle, triage.display_name)):
            verdict.badge = "Lobbies Congress"
            verdict.takeaway = (
                f"{_lda_summary({**match, 'client_name': org})} (Senate LDA, {verdict.receipts[0].date})."
            )


def _lda_summary(match: dict[str, Any]) -> str:
    """State the lobbying tie, with an amount only when the cited filing prints one."""
    if match.get("lobbying_spend_usd"):
        return (
            f"{match['client_name']} reported {_format_usd(match['lobbying_spend_usd'])} "
            f"in lobbying expenses for {match['spend_period']}"
        )
    return f"{match['client_name']} is a named client in federal lobbying filings"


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
                            detail=f"{_lda_summary(l0)}.",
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
        return Stage2Verdict(
            level=2,
            badge="Lobbies Congress",
            takeaway=f"{_lda_summary(m)} (Senate LDA, {yr}).",
            receipts=[
                Receipt(
                    title="U.S. Senate LDA",
                    source_type="senate_lda",
                    url=m["filing_document_url"],
                    date=yr,
                    detail=f"{_lda_summary(m)}.",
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
    search_provider: SearchProvider = "free",
    llm_provider: LLMProvider = "groq",
    stage2_model: str | None = None,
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
            timing_ms={"first_signal_ms": 0.0, "registries_ms": 0.0, "web_search_ms": 0.0, "total_ms": 0.0},
        )
        verdict.validation_errors = validate_verdict(verdict, manual_tap=False)
        return verdict, {
            "sources": {},
            "web_search_status": "skipped",
            "web_search_provider": search_provider,
            "filtered_gossip_count": 0,
            "cache_hit": False,
        }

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
            timing_ms={
                "first_signal_ms": 0.0,
                "registries_ms": 0.0,
                "web_search_ms": 0.0,
                "total_ms": round((time.perf_counter() - t_total) * 1000.0, 2),
            },
        )
        verdict.validation_errors = validate_verdict(verdict, manual_tap=False)
        return verdict, {
            "sources": {},
            "web_search_status": "skipped",
            "web_search_provider": search_provider,
            "filtered_gossip_count": 0,
            "cache_hit": False,
        }

    # Run free official registries and pluggable web search in parallel.
    web_search: dict[str, Any] = {
        "status": "skipped",
        "provider": search_provider,
        "elapsed_ms": 0.0,
        "filtered_gossip_count": 0,
        "results": [],
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        reg_fut = pool.submit(run_all_registries, triage, use_cache)
        search_fut = (
            pool.submit(search_web, triage, search_provider, use_cache)
            if search_provider != "none"
            else None
        )
        reg_bundle = reg_fut.result()
        if search_fut is not None:
            web_search = search_fut.result()

    allowed_urls = _collect_allowed_urls_from_registries(reg_bundle)
    for item in web_search.get("results", []):
        if item.get("url"):
            allowed_urls.add(str(item["url"]))

    synth_ms = 0.0
    if mode == "live":
        verdict, synth_ms = _llm_synthesize(
            triage,
            reg_bundle,
            web_search,
            allowed_urls,
            provider=llm_provider,
            model=stage2_model,
        )
    else:
        verdict = _offline_synthesize(triage, reg_bundle)

    # Guarantee exact empty takeaway on manual tap if level 0
    if verdict.level == 0 and manual_tap:
        verdict.takeaway = MANUAL_TAP_EMPTY_TAKEAWAY
        verdict.badge = None

    total_ms = round((time.perf_counter() - t_total) * 1000.0, 2)
    reg_ms = float(reg_bundle.get("total_ms", 0.0))
    search_ms = float(web_search.get("elapsed_ms", 0.0))
    first_signal_ms = reg_ms if verdict.level > 0 else total_ms
    verdict.timing_ms = {
        "first_signal_ms": first_signal_ms,
        "registries_ms": reg_ms,
        "web_search_ms": search_ms,
        "synth_ms": synth_ms,
        "total_ms": total_ms,
    }
    verdict.validation_errors = validate_verdict(
        verdict,
        allowed_urls=allowed_urls,
        manual_tap=manual_tap,
    )
    meta = {
        "sources": reg_bundle.get("sources", {}),
        "web_search_status": web_search.get("status", "skipped"),
        "web_search_provider": web_search.get("provider", search_provider),
        "web_search_results_count": len(web_search.get("results", [])),
        "filtered_gossip_count": int(web_search.get("filtered_gossip_count", 0)),
        "cache_hit": bool(reg_bundle.get("cache_hit", False)),
        "verified_name": reg_bundle.get("verified_name"),
    }
    return verdict, meta


def run_stage2(
    triage: Stage1TriageOutput,
    mode: Literal["offline", "live"] = "offline",
    use_cache: bool = True,
    search_provider: SearchProvider = "free",
    llm_provider: LLMProvider = "groq",
    stage2_model: str | None = None,
) -> Stage2Verdict:
    """Convenience wrapper returning only `Stage2Verdict`."""
    verdict, _ = run_stage2_with_meta(
        triage,
        mode=mode,
        use_cache=use_cache,
        search_provider=search_provider,
        llm_provider=llm_provider,
        stage2_model=stage2_model,
    )
    return verdict
