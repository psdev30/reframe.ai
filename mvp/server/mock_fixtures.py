"""Deterministic mock Stage2Verdict fixtures for Reframe.

Used when `mvp/server/app.py` runs with `--mode mock` so Android and Mac demos
and wire tests get predictable L3/L2/L1/L0 responses with zero network or API spend.
"""

from __future__ import annotations

from zlib import crc32

from schemas import (
    MANUAL_TAP_EMPTY_TAKEAWAY,
    ClaimContext,
    Receipt,
    Stage1TriageOutput,
    Stage2Verdict,
    normalize_handle,
)

_ZERO_TIMING: dict[str, float] = {
    "first_signal_ms": 0.0,
    "registries_ms": 0.0,
    "research_ms": 0.0,
    "total_ms": 0.0,
}

_DETOX_CONTEXT = ClaimContext(
    badge="Little detox research",
    takeaway="Few studies have tested \"detox\" programs in people, and those had design problems, according to the NIH.",
    context_category="unverified_or_disputed",
    receipts=[
        Receipt(
            title="\"Detoxes\" and \"Cleanses\": What You Need To Know (NCCIH)",
            source_type="web",
            url="https://www.nccih.nih.gov/health/detoxes-and-cleanses-what-you-need-to-know",
            date="2026",
            detail="Synthetic demo fixture.",
        )
    ],
)

MOCK_VERDICTS: dict[str, Stage2Verdict] = {
    "drinkag1": Stage2Verdict(
        level=3,
        badge="Paid promo",
        takeaway="Disclosed paid ad from AG1 in this post.",
        receipts=[
            Receipt(
                title="In-post ad disclosure",
                source_type="in_post",
                url="https://drinkag1.com/",
                date="in this post",
                detail="Instagram Ad label observed for AG1 in this post (2026).",
            )
        ],
        tie_category="in_post_ad",
        gate2_relevant=True,
        identity_resolved=True,
        timing_ms=dict(_ZERO_TIMING),
    ),
    "officialbenshapiro": Stage2Verdict(
        level=3,
        badge="Daily Wire founder",
        takeaway="Ben Shapiro co-founded The Daily Wire (2015–present).",
        receipts=[
            Receipt(
                title="Ben Shapiro — Wikipedia",
                source_type="wikidata",
                url="https://en.wikipedia.org/wiki/Ben_Shapiro",
                date="2015–present",
                detail="Co-founder of The Daily Wire, launched in 2015.",
            )
        ],
        tie_category="political_media",
        gate2_relevant=True,
        identity_resolved=True,
        timing_ms=dict(_ZERO_TIMING),
    ),
    "loganpaul": Stage2Verdict(
        level=3,
        badge="Prime Hydration co-founder",
        takeaway="Logan Paul co-founded Prime Hydration (2022–present).",
        receipts=[
            Receipt(
                title="Logan Paul — Wikipedia",
                source_type="wikidata",
                url="https://en.wikipedia.org/wiki/Logan_Paul",
                date="2022–present",
                detail="Co-founder of Prime Hydration, launched in 2022.",
            )
        ],
        tie_category="ownership_equity",
        gate2_relevant=True,
        identity_resolved=True,
        timing_ms=dict(_ZERO_TIMING),
    ),
    "phrma": Stage2Verdict(
        level=2,
        badge="Lobbies Congress",
        takeaway="PhRMA reported $8.4M in lobbying expenses for Q4 2025 (Senate LDA).",
        receipts=[
            Receipt(
                title="U.S. Senate LDA filing — PhRMA",
                source_type="senate_lda",
                url="https://lda.gov/filings/public/filing/7b3aeb18-d5fc-4d57-8b7f-3fd1543aefaa/print/",
                date="2025",
                detail="Quarterly report listing $8,410,000 in lobbying expenses (Oct–Dec 2025).",
            )
        ],
        tie_category="institutional_lobbying",
        gate2_relevant=True,
        identity_resolved=True,
        timing_ms=dict(_ZERO_TIMING),
    ),
    "heritagefoundation": Stage2Verdict(
        level=2,
        badge="Conservative think tank",
        takeaway="The Heritage Foundation is a conservative policy think tank founded in 1973.",
        receipts=[
            Receipt(
                title="The Heritage Foundation — Wikipedia",
                source_type="wikidata",
                url="https://en.wikipedia.org/wiki/The_Heritage_Foundation",
                date="1973–present",
                detail="U.S. conservative public policy think tank founded in 1973.",
            )
        ],
        tie_category="political_media",
        gate2_relevant=True,
        identity_resolved=True,
        timing_ms=dict(_ZERO_TIMING),
    ),
    "drdrewpinsky": Stage2Verdict(
        level=2,
        badge="Paid by Novo Nordisk",
        takeaway="Received $18,400 in speaking and consulting fees from Novo Nordisk (CMS Open Payments, 2025).",
        receipts=[
            Receipt(
                title="CMS Open Payments",
                source_type="cms_open_payments",
                url="https://openpaymentsdata.cms.gov/",
                date="2025",
                detail="Synthetic demo fixture: $18,400 in speaking and consulting fees from Novo Nordisk (2025).",
            )
        ],
        tie_category="medical_pharma",
        gate2_relevant=True,
        identity_resolved=True,
        timing_ms=dict(_ZERO_TIMING),
    ),
    "rudolph2mason": Stage2Verdict(
        level=1,
        badge="Rally appearance",
        takeaway="Appeared on stage at a Donald Trump rally in Pennsylvania (Oct 2024).",
        receipts=[
            Receipt(
                title="Mason Rudolph — Wikipedia",
                source_type="wikidata",
                url="https://en.wikipedia.org/wiki/Mason_Rudolph",
                date="Oct 2024",
                detail="Synthetic demo fixture referencing stage appearance at a Pennsylvania rally (Oct 2024).",
            )
        ],
        tie_category="political_media",
        gate2_relevant=True,
        identity_resolved=True,
        timing_ms=dict(_ZERO_TIMING),
    ),
    "demo_claim_only": Stage2Verdict(level=0, claim_context=_DETOX_CONTEXT, timing_ms=dict(_ZERO_TIMING)),
    "demo_defensible": Stage2Verdict(
        level=0,
        claim_context=ClaimContext(
            badge="Short walks help too",
            takeaway="Studies link several short walks a day to similar benefits as one long one (fictional demo).",
            finding="defensible",
            receipts=[Receipt(title="Fictional review", source_type="web", url="https://example.com/walks",
                              date="2026", detail="Synthetic demo fixture.")],
        ),
        timing_ms=dict(_ZERO_TIMING),
    ),
    "demo_tie_and_claim": Stage2Verdict(
        level=3,
        badge="Detox brand founder",
        takeaway="Founded a company that sells detox kits (fictional demo).",
        receipts=[
            Receipt(
                title="Fictional company page",
                source_type="web",
                url="https://example.com/about",
                date="2026",
                detail="Synthetic demo fixture.",
            )
        ],
        tie_category="ownership_equity",
        gate2_relevant=True,
        identity_resolved=True,
        claim_context=_DETOX_CONTEXT,
        timing_ms=dict(_ZERO_TIMING),
    ),
    "demo_half_and_half": Stage2Verdict(
        level=3,
        badge="Detox brand founder",
        takeaway="Founded a company that sells detox kits (fictional demo).",
        receipts=[Receipt(title="Fictional company page", source_type="web", url="https://example.com/about",
                          date="2026", detail="Synthetic demo fixture.")],
        tie_category="ownership_equity",
        identity_resolved=True,
        tie_is_strong=True,
        claim_context=_DETOX_CONTEXT,
        timing_ms=dict(_ZERO_TIMING),
    ),
    "small_bakery_mom": Stage2Verdict(
        level=0,
        badge=None,
        takeaway="",
        receipts=[],
        tie_category="none",
        gate2_relevant=False,
        identity_resolved=False,
        timing_ms=dict(_ZERO_TIMING),
    ),
}

# Gate 2 domain filters for fixtures that should stay silent outside their domain.
_DOMAIN_GATES: dict[str, set[str]] = {
    "drdrewpinsky": {"health_pharma"},
    "rudolph2mason": {"politics_policy"},
}

_SAMPLE_SOURCE = Receipt(title="Made-up source", source_type="web", url="https://example.com/sample", date="2026",
                         detail="Shows what a source looks like.")
_SAMPLE_NOTE = "This is a made-up example. Nothing about this Reel or its creator was looked up."


def _sample_claim(badge: str, finding: str) -> ClaimContext:
    return ClaimContext(badge=badge, takeaway=_SAMPLE_NOTE, finding=finding, receipts=[_SAMPLE_SOURCE])


_SAMPLE_TIE = {"level": 3, "badge": "Sample tie", "takeaway": _SAMPLE_NOTE, "receipts": [_SAMPLE_SOURCE],
               "tie_category": "ownership_equity", "identity_resolved": True, "timing_ms": _ZERO_TIMING}
# One of each color. They can show next to a real creator's name, so each says that it is made up.
SAMPLES: tuple[Stage2Verdict, ...] = (
    Stage2Verdict(level=0, claim_context=_sample_claim("Sample claim note", "corrected"), timing_ms=_ZERO_TIMING),
    Stage2Verdict(level=0, claim_context=_sample_claim("Sample gray note", "defensible"), timing_ms=_ZERO_TIMING),
    Stage2Verdict(**_SAMPLE_TIE),
    Stage2Verdict(**_SAMPLE_TIE, tie_is_strong=True, claim_context=_sample_claim("Sample claim", "corrected")),
)


def make_empty_verdict(*, manual_tap: bool, identity_resolved: bool = False) -> Stage2Verdict:
    """Return a clean Level 0 verdict with exact disclaimer only on manual tap."""
    return Stage2Verdict(
        level=0,
        badge=None,
        takeaway=MANUAL_TAP_EMPTY_TAKEAWAY if manual_tap else "",
        receipts=[],
        tie_category="none",
        gate2_relevant=False,
        identity_resolved=identity_resolved,
        timing_ms=dict(_ZERO_TIMING),
    )


def lookup_mock_verdict(triage: Stage1TriageOutput, sample_everyone: bool = False) -> Stage2Verdict:
    """Look up a fresh copy of the mock Stage2Verdict for a Stage1TriageOutput.

    `sample_everyone`: a creator without one gets a sample instead of nothing, always the same one."""
    if not triage.should_investigate:
        return make_empty_verdict(manual_tap=False, identity_resolved=False)

    manual_tap = triage.trigger_reason == "manual_tap"
    handle_key = normalize_handle(triage.handle).lower()

    fixture = MOCK_VERDICTS.get(handle_key)
    if fixture is not None:
        allowed_domains = _DOMAIN_GATES.get(handle_key)
        if allowed_domains is not None and triage.domain not in allowed_domains:
            return make_empty_verdict(
                manual_tap=manual_tap,
                identity_resolved=fixture.identity_resolved,
            )
        if fixture.level == 0 and fixture.claim_context is None:
            return make_empty_verdict(
                manual_tap=manual_tap,
                identity_resolved=fixture.identity_resolved,
            )
        return fixture.model_copy(deep=True)

    # Generic Stage 0 fallback for non-fixture handles tagged as ads/disclosures.
    if triage.trigger_reason in {"ig_ad", "in_post_disclosure"}:
        brand = triage.in_post_brand or triage.display_name or handle_key
        takeaway = (
            f"Disclosed paid ad from {brand} in this post."
            if triage.trigger_reason == "ig_ad"
            else f"Disclosed paid partnership with {brand} in this post."
        )
        return Stage2Verdict(
            level=3,
            badge="Paid promo",
            takeaway=takeaway,
            receipts=[
                Receipt(
                    title="In-post disclosure",
                    source_type="in_post",
                    url=f"in-post://{handle_key}",
                    date="in this post",
                    detail=f"Detected via {triage.trigger_reason} at {triage.trigger_time_sec:.1f}s.",
                )
            ],
            tie_category="in_post_ad",
            gate2_relevant=True,
            identity_resolved=True,
            timing_ms=dict(_ZERO_TIMING),
        )

    if sample_everyone:
        return SAMPLES[crc32(handle_key.encode()) % len(SAMPLES)].model_copy(deep=True)
    return make_empty_verdict(manual_tap=manual_tap, identity_resolved=False)
