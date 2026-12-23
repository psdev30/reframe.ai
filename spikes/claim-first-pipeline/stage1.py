"""Stage 0 deterministic fast-path and Stage 1 on-device claim triage.

Supports:
- `heuristic`: lightweight deterministic classifier (0 ms, $0 spend) that
  simulates on-device Gate 1 triage without sending raw transcripts anywhere.
- `llm` (or `groq` / `gemini`): calls pluggable LLM via `llm.py`
  (`openai/gpt-oss-20b` on Groq Free Tier by default; `gemini-3.5-flash-lite`
  on Gemini). Output is sanitized so verbatim transcript phrases never leak
  into `claim_query`.
"""

from __future__ import annotations

import re
import time
from typing import Literal

from llm import (
    LLMProvider,
    build_gemini_stage1_payload,
    call_llm_json,
    default_model_for,
    extract_gemini_text,
)
from schemas import DomainType, ReelCaptureInput, Stage1TriageOutput

DEFAULT_STAGE1_MODEL = default_model_for("groq", "stage1")

__all__ = [
    "DEFAULT_STAGE1_MODEL",
    "build_gemini_stage1_payload",
    "extract_gemini_text",
    "normalize_handle",
    "run_stage1",
]

_BRAND_STOP_WORDS = {
    "for",
    "to",
    "in",
    "on",
    "at",
    "and",
    "or",
    "use",
    "link",
    "today",
    "now",
    "right",
    "because",
    "check",
    "get",
    "try",
    "my",
    "the",
    "this",
    "that",
    "is",
    "are",
    "with",
}

_DISCLOSURE_BRAND_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\bpaid\s+partnership\s+with\s+([A-Za-z0-9][A-Za-z0-9&.'\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9&.'\-]*){0,2})",
            re.IGNORECASE,
        ),
        "brand",
    ),
    (
        re.compile(
            r"\bsponsored\s+by\s+([A-Za-z0-9][A-Za-z0-9&.'\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9&.'\-]*){0,2})",
            re.IGNORECASE,
        ),
        "brand",
    ),
    (
        re.compile(
            r"\bbrought\s+to\s+you\s+by\s+([A-Za-z0-9][A-Za-z0-9&.'\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9&.'\-]*){0,2})",
            re.IGNORECASE,
        ),
        "brand",
    ),
]

_DISCLOSURE_FLAG_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(?:^|\s)#ad\b", re.IGNORECASE),
    re.compile(r"(?:^|\s)#sponsored\b", re.IGNORECASE),
    re.compile(r"(?:^|\s)#paidpartnership\b", re.IGNORECASE),
    re.compile(r"\bpaid\s+partnership\b", re.IGNORECASE),
    re.compile(r"\baffiliate\s+link\b", re.IGNORECASE),
    re.compile(r"\bcommission\s+earned\b", re.IGNORECASE),
    re.compile(r"\buse\s+(?:my\s+)?(?:promo\s+|discount\s+)?code\s+([A-Z0-9]{3,16})\b", re.IGNORECASE),
]

# Domain topic matchers: map regex patterns to normalized topic labels so
# `claim_query` is always synthesized from clean concepts, never raw CC text.
_DOMAIN_TOPICS: dict[DomainType, list[tuple[re.Pattern[str], str, int]]] = {
    "health_pharma": [
        (re.compile(r"\b(ozempic|wegovy|semaglutide)\b", re.IGNORECASE), "GLP-1 weight-loss drugs", 3),
        (re.compile(r"\b(mounjaro|tirzepatide|glp-?1)\b", re.IGNORECASE), "GLP-1 medication", 3),
        (re.compile(r"\b(weight[- ]loss\s+drugs?|obesity\s+drugs?)\b", re.IGNORECASE), "weight-loss drugs", 3),
        (re.compile(r"\b(statins?|cholesterol\s+meds?|blood\s+pressure\s+meds?)\b", re.IGNORECASE), "prescription heart medication", 3),
        (re.compile(r"\b(vaccines?|mrna|booster|immunization)\b", re.IGNORECASE), "vaccines", 3),
        (re.compile(r"\b(fda|clinical\s+trials?|big\s+pharma|pharmaceuticals?|prescription)\b", re.IGNORECASE), "pharma regulation", 2),
        (re.compile(r"\b(peptides?|insulin|metformin|ssri|antidepressants?|hormone\s+therapy|testosterone)\b", re.IGNORECASE), "prescription therapy", 2),
        (re.compile(r"\b(supplements?|magnesium|creatine|collagen|electrolytes?|greens\s+powder|seed\s+oils?)\b", re.IGNORECASE), "nutrition supplements", 2),
        (re.compile(r"\b(side\s+effects?|dosage|patients|prescribe|blood\s+sugar|gut\s+health)\b", re.IGNORECASE), "medical guidance", 1),
    ],
    "politics_policy": [
        (re.compile(r"\b(jd\s+vance|pete\s+hegset+h|donald\s+trump|trump|biden|kamala\s+harris)\b", re.IGNORECASE), "US political figures", 3),
        (re.compile(r"\b(congress|senate|house\s+bill|legislation|executive\s+order|supreme\s+court)\b", re.IGNORECASE), "federal legislation", 3),
        (re.compile(r"\b(tariffs?|trade\s+policy|american\s+manufacturing|steel\s+workers?|domestic\s+jobs?)\b", re.IGNORECASE), "trade and manufacturing policy", 3),
        (re.compile(r"\b(elections?|voting|ballots?|primaries|swing\s+states?|campaign)\b", re.IGNORECASE), "elections and voting", 3),
        (re.compile(r"\b(tax\s+cuts?|tax\s+bill|taxes|deficit|national\s+debt|spending\s+bill|subsidy|subsidies)\b", re.IGNORECASE), "fiscal policy", 2),
        (re.compile(r"\b(immigration|border\s+policy|deportations?|asylum|foreign\s+policy|nato|pentagon)\b", re.IGNORECASE), "immigration and foreign policy", 3),
        (re.compile(r"\b(energy\s+policy|climate\s+bill|oil\s+and\s+gas|renewables?|grid|epa)\b", re.IGNORECASE), "energy and climate policy", 3),
        (re.compile(r"\b(maga|republicans?|democrats?|gop|dnc|white\s+house|administration|cabinet)\b", re.IGNORECASE), "partisan politics", 2),
        (re.compile(r"\b(abortion|gun\s+control|second\s+amendment|lobbying|pac|regulation|deregulation|policy|speech)\b", re.IGNORECASE), "policy framing", 2),
        (re.compile(r"\b(american\s+workers?|working\s+class|economic\s+revival|rally|town\s+hall|healthcare\s+bill)\b", re.IGNORECASE), "civic policy", 2),
    ],
    "finance_crypto": [
        (re.compile(r"\b(hedging|gpu\s+compute|compute\s+prices?|derivatives?|options\s+trading)\b", re.IGNORECASE), "compute and derivatives hedging", 3),
        (re.compile(r"\b(stock\s+market|stocks|etfs?|s&p\s*500|index\s+funds?|dividend|valuation|short\s+selling)\b", re.IGNORECASE), "equity investing", 3),
        (re.compile(r"\b(bitcoin|crypto|ethereum|solana|stablecoins?|blockchain|token)\b", re.IGNORECASE), "cryptocurrency", 3),
        (re.compile(r"\b(trading\s+app|brokerage|roth\s+ira|401k|mortgage\s+rates?|interest\s+rates?|fed\s+rate|inflation|yield)\b", re.IGNORECASE), "personal finance and markets", 2),
        (re.compile(r"\b(portfolio|hedge\s+fund|venture\s+capital|passive\s+income|real\s+estate\s+investing|apr|credit\s+card)\b", re.IGNORECASE), "financial strategy", 2),
    ],
    "product_promo": [
        (re.compile(r"\b(prime\s+hydration|drink\s+prime|better\s+than\s+gatorade|hydration\s+drink)\b", re.IGNORECASE), "beverage product pitch", 3),
        (re.compile(r"\b(ag1|athletic\s+greens|whoop|oura\s+ring|eight\s+sleep|betterhelp|factor\s+meals)\b", re.IGNORECASE), "consumer brand pitch", 3),
        (re.compile(r"\b(link\s+in\s+bio|free\s+trial|discount\s+code|promo\s+code|sign\s+up\s+today|zero\s+sugar\s+electrolytes?)\b", re.IGNORECASE), "promotional call to action", 2),
        (re.compile(r"\b(game\s+changer|best\s+app|switch\s+to|you\s+need\s+this|stopped\s+buying)\b", re.IGNORECASE), "product endorsement", 2),
    ],
    "corporate_tech": [
        (re.compile(r"\b(ai\s+compan(?:y|ies)|ai\s+logos?|openai|anthropic|deepmind|llm|data\s+centers?)\b", re.IGNORECASE), "AI industry commentary", 2),
        (re.compile(r"\b(disney\+?|streaming\s+prices?|bundling|espn\+|hulu)\b", re.IGNORECASE), "media company strategy", 2),
        (re.compile(r"\b(nvidia|microsoft|google|meta|apple|amazon|tesla|antitrust|monopoly|layoffs)\b", re.IGNORECASE), "big tech business claims", 2),
    ],
}

# Known entity extraction patterns (normalized canonical forms)
_ENTITY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bjd\s+vance\b", re.IGNORECASE), "JD Vance"),
    (re.compile(r"\bpete\s+hegset+h\b", re.IGNORECASE), "Pete Hegseth"),
    (re.compile(r"\b(?:donald\s+)?trump\b", re.IGNORECASE), "Donald Trump"),
    (re.compile(r"\bbiden\b", re.IGNORECASE), "Joe Biden"),
    (re.compile(r"\b(?:ozempic|wegovy|semaglutide)\b", re.IGNORECASE), "Novo Nordisk"),
    (re.compile(r"\b(?:mounjaro|tirzepatide)\b", re.IGNORECASE), "Eli Lilly"),
    (re.compile(r"\bprime(?:\s+hydration)?\b", re.IGNORECASE), "Prime Hydration"),
    (re.compile(r"\bgatorade\b", re.IGNORECASE), "Gatorade"),
    (re.compile(r"\bag1\b", re.IGNORECASE), "AG1"),
    (re.compile(r"\bphrma\b", re.IGNORECASE), "PhRMA"),
    (re.compile(r"\bheritage\s+foundation\b", re.IGNORECASE), "Heritage Foundation"),
    (re.compile(r"\bdaily\s+wire\b", re.IGNORECASE), "The Daily Wire"),
    (re.compile(r"\bturning\s+point\s+usa\b", re.IGNORECASE), "Turning Point USA"),
    (re.compile(r"\bdisney\+?\b", re.IGNORECASE), "Walt Disney Company"),
    (re.compile(r"\bgpu\s+compute\b", re.IGNORECASE), "GPU compute"),
    (re.compile(r"\bopenai\b", re.IGNORECASE), "OpenAI"),
    (re.compile(r"\banthropic\b", re.IGNORECASE), "Anthropic"),
    (re.compile(r"\bnvidia\b", re.IGNORECASE), "NVIDIA"),
    (re.compile(r"\bmedicare\b", re.IGNORECASE), "Medicare"),
    (re.compile(r"\bfda\b", re.IGNORECASE), "FDA"),
    (re.compile(r"\bbitcoin\b", re.IGNORECASE), "Bitcoin"),
    (re.compile(r"\bthe\s+onion\b", re.IGNORECASE), "The Onion"),
    (re.compile(r"\bamerican\s+manufacturing\b", re.IGNORECASE), "US manufacturing"),
    (re.compile(r"\bpennsylvania\b", re.IGNORECASE), "Pennsylvania"),
]

# Strong banter / skit / sports play-by-play / lifestyle negative indicators
_BANTER_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bhair\s+done\b", re.IGNORECASE),
    re.compile(r"\browing\s+team\b", re.IGNORECASE),
    re.compile(r"\bcount\s+from\s+one\s+to\s+five\b", re.IGNORECASE),
    re.compile(r"\bsecond\s+and\s+ten\b|\bbackfield\b|\bfootwork\b|\bdropback\b|\bpocket\s+presence\b", re.IGNORECASE),
    re.compile(r"\bcorporate\s+culture\b|\blet'?s\s+take\s+it\s+offline\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+happened\?|oh\s+man\.\s+hey\b", re.IGNORECASE),
    re.compile(r"\bwould\s+you\s+rather\b|\brather\s+have\s+your\s+dad\b", re.IGNORECASE),
    re.compile(r"\bsnatched\s+my\s+drink\b|\bnot\s+like\s+those\s+other\b", re.IGNORECASE),
    re.compile(r"\bvacation\b|\bsunset\b|\bbeach\b|\bmaui\b|\bout\s+of\s+office\b|\bno\s+emails\b", re.IGNORECASE),
    re.compile(r"\bno\s+speech\b|\bmusic\s+only\b", re.IGNORECASE),
]

_DOMAIN_LABELS: dict[DomainType, str] = {
    "health_pharma": "health or medication claim",
    "politics_policy": "political or policy commentary",
    "finance_crypto": "finance or market claim",
    "product_promo": "product endorsement claim",
    "corporate_tech": "tech or media industry commentary",
    "sports_entertainment": "sports or entertainment banter",
    "general_claim": "factual claim",
    "none": "",
}


def normalize_handle(raw_handle: str) -> str:
    """Strip leading @ and Instagram collab suffixes (` and N others`)."""
    cleaned = raw_handle.replace("\u00a0", " ").strip().lstrip("@")
    cleaned = re.split(r"\s+and\s+", cleaned, maxsplit=1)[0].strip()
    return cleaned


def _clean_brand(raw: str) -> str:
    tokens = raw.strip(" .,!?;:\"'").split()
    kept: list[str] = []
    for tok in tokens:
        low = tok.lower().strip(".,!?;:\"'")
        if low in _BRAND_STOP_WORDS and kept:
            break
        if low in _BRAND_STOP_WORDS and not kept:
            continue
        kept.append(tok.strip(".,!?;:\"'"))
    return " ".join(kept[:3]).strip()


def _detect_disclosure(text: str) -> tuple[bool, str | None]:
    if not text:
        return False, None
    for pat, _ in _DISCLOSURE_BRAND_PATTERNS:
        m = pat.search(text)
        if m:
            brand = _clean_brand(m.group(1)) if m.group(1) else ""
            return True, brand or None
    for pat in _DISCLOSURE_FLAG_PATTERNS:
        if pat.search(text):
            return True, None
    return False, None


def _extract_entities(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for pat, canonical in _ENTITY_PATTERNS:
        if pat.search(text) and canonical not in seen:
            seen.add(canonical)
            found.append(canonical)
    return found


def _score_domains(text: str) -> tuple[DomainType, int, list[str]]:
    best_domain: DomainType = "none"
    best_score = 0
    best_topics: list[str] = []
    for domain, patterns in _DOMAIN_TOPICS.items():
        score = 0
        topics: list[str] = []
        for pat, label, weight in patterns:
            if pat.search(text):
                score += weight
                if label not in topics:
                    topics.append(label)
        if score > best_score:
            best_domain = domain
            best_score = score
            best_topics = topics
    return best_domain, best_score, best_topics


def _is_empty_caption(caption: str) -> bool:
    stripped = caption.strip()
    if not stripped:
        return True
    if stripped.lower() in {"see more", "more", "..."}:
        return True
    # Hashtag-only or punctuation/emoji-only line-1 captions have no substantive claim.
    without_tags = re.sub(r"#\S+", "", stripped)
    return len(re.findall(r"[A-Za-z0-9]{2,}", without_tags)) < 3


def _build_safe_query(domain: DomainType, topics: list[str], entities: list[str]) -> str:
    label = _DOMAIN_LABELS.get(domain, "claim")
    parts: list[str] = []
    if topics:
        parts.append(topics[0])
    elif label:
        parts.append(label)
    if entities:
        parts.append("involving " + ", ".join(entities[:3]))
    query = " ".join(parts).strip()
    words = query.split()
    return " ".join(words[:15])


def _sanitize_gemini_query(raw_query: str, source_text: str, domain: DomainType, entities: list[str]) -> str:
    """Prevent verbatim transcript leakage (reject >4 consecutive overlapping words)."""
    cleaned = " ".join(raw_query.strip().split()[:15])
    if not cleaned:
        return _build_safe_query(domain, [], entities)
    q_words = [w.lower().strip(".,!?;:\"'()") for w in cleaned.split()]
    s_words = [w.lower().strip(".,!?;:\"'()") for w in source_text.split()]
    if len(q_words) >= 5 and len(s_words) >= 5:
        s_ngrams = {tuple(s_words[i : i + 5]) for i in range(len(s_words) - 4)}
        for i in range(len(q_words) - 4):
            if tuple(q_words[i : i + 5]) in s_ngrams:
                return _build_safe_query(domain, [], entities)
    return cleaned


def _call_llm_stage1(
    handle: str,
    display_name: str,
    caption_line_1: str,
    early_text: str,
    provider: LLMProvider = "groq",
    model: str | None = None,
) -> dict:
    system_prompt = (
        "You are Reframe's fast on-device Reel triage classifier. "
        "Return strict JSON only."
    )
    user_prompt = (
        "Decide whether this Instagram Reel is actually making a factual/health/finance/"
        "political/policy claim, taking a stance, framing news, or pitching an UNDISCLOSED "
        "product/service.\n"
        "Pure entertainment, comedy, skits, office jokes, sports play-by-play, music, "
        "vacation clips, AND already-disclosed ads/sponsorships (e.g., #ad, paid partnership, "
        "discount codes, 'sponsored by', 'brought to you by', or 'thanks to X for backing "
        "this video') MUST return should_investigate=false.\n"
        "If should_investigate=true, return a SHORT normalized topic summary (<=12 words) "
        "in claim_query — NEVER copy verbatim sentences from the transcript.\n\n"
        f"Creator handle: @{handle}\n"
        f"Display name: {display_name}\n"
        f"Caption line 1: {caption_line_1}\n"
        f"Early caption snippet: {early_text}\n\n"
        "Return strict JSON matching:\n"
        '{"should_investigate": bool, "domain": "health_pharma"|"politics_policy"|'
        '"finance_crypto"|"product_promo"|"corporate_tech"|"sports_entertainment"|'
        '"general_claim"|"none", "claim_query": str, "mentioned_entities": [str]}'
    )
    return call_llm_json(
        provider=provider,
        model=model,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        stage="stage1",
    )


def run_stage1(
    reel: ReelCaptureInput,
    mode: Literal["heuristic", "llm", "groq", "gemini"] = "heuristic",
    cc_window_sec: float = 5.0,
    llm_provider: LLMProvider = "groq",
    model: str | None = None,
) -> Stage1TriageOutput:
    """Run Stage 0 deterministic fast-path followed by Stage 1 Gate 1 triage."""
    t0 = time.perf_counter()
    handle = normalize_handle(reel.handle)
    early_chunks = [c for c in reel.cc_chunks if c.t_sec <= cc_window_sec]
    early_cc_text = " ".join(c.text for c in early_chunks).strip()
    caption = reel.caption_line_1.strip()
    combined_text = " ".join(part for part in (caption, early_cc_text) if part).strip()

    # Stage 0a: Native Instagram Ad flag — already disclosed by IG, stay silent (unless manual tap).
    if reel.is_ad:
        _, caption_brand = _detect_disclosure(caption)
        brand = caption_brand or (reel.display_name.strip() or handle)
        if reel.manual_tap:
            return Stage1TriageOutput(
                should_investigate=True,
                trigger_reason="manual_tap",
                trigger_time_sec=0.0,
                handle=handle,
                display_name=reel.display_name,
                is_ad=True,
                in_post_brand=brand or None,
                domain="none",
                claim_query="manual creator context lookup",
                mentioned_entities=_extract_entities(caption),
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        return Stage1TriageOutput(
            should_investigate=False,
            trigger_reason="ig_ad",
            trigger_time_sec=0.0,
            handle=handle,
            display_name=reel.display_name,
            is_ad=True,
            in_post_brand=brand or None,
            domain="none",
            claim_query="",
            mentioned_entities=[],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    # Stage 0b: Explicit in-post disclosure in caption line 1 — stay silent (unless manual tap).
    disclosed, brand = _detect_disclosure(caption)
    if disclosed:
        if reel.manual_tap:
            return Stage1TriageOutput(
                should_investigate=True,
                trigger_reason="manual_tap",
                trigger_time_sec=0.0,
                handle=handle,
                display_name=reel.display_name,
                is_ad=False,
                in_post_brand=brand,
                domain="none",
                claim_query="manual creator context lookup",
                mentioned_entities=_extract_entities(caption),
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        return Stage1TriageOutput(
            should_investigate=False,
            trigger_reason="in_post_disclosure",
            trigger_time_sec=0.0,
            handle=handle,
            display_name=reel.display_name,
            is_ad=False,
            in_post_brand=brand,
            domain="none",
            claim_query="",
            mentioned_entities=[],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    # Stage 0c: Explicit in-post disclosure spoken in early CC window — stay silent (unless manual tap).
    for chunk in early_chunks:
        cc_disclosed, cc_brand = _detect_disclosure(chunk.text)
        if cc_disclosed:
            if reel.manual_tap:
                return Stage1TriageOutput(
                    should_investigate=True,
                    trigger_reason="manual_tap",
                    trigger_time_sec=chunk.t_sec,
                    handle=handle,
                    display_name=reel.display_name,
                    is_ad=False,
                    in_post_brand=cc_brand,
                    domain="none",
                    claim_query="manual creator context lookup",
                    mentioned_entities=_extract_entities(chunk.text),
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            return Stage1TriageOutput(
                should_investigate=False,
                trigger_reason="in_post_disclosure",
                trigger_time_sec=chunk.t_sec,
                handle=handle,
                display_name=reel.display_name,
                is_ad=False,
                in_post_brand=cc_brand,
                domain="none",
                claim_query="",
                mentioned_entities=[],
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

    # Stage 0d: No native IG CC and no substantive line-1 caption -> silent (unless manual tap).
    cap_domain, cap_score, cap_topics = _score_domains(caption)
    if not early_chunks and (cap_score < 2 or _is_empty_caption(caption)):
        if not reel.manual_tap:
            return Stage1TriageOutput(
                should_investigate=False,
                trigger_reason="silent_no_cc",
                trigger_time_sec=0.0,
                handle=handle,
                display_name=reel.display_name,
                is_ad=False,
                domain="none",
                claim_query="",
                mentioned_entities=[],
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        entities = _extract_entities(caption)
        return Stage1TriageOutput(
            should_investigate=True,
            trigger_reason="manual_tap",
            trigger_time_sec=0.0,
            handle=handle,
            display_name=reel.display_name,
            is_ad=False,
            domain=cap_domain if cap_score >= 2 else "none",
            claim_query="manual creator context lookup",
            mentioned_entities=entities,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    trigger_time = early_chunks[-1].t_sec if early_chunks else 0.0

    # Stage 1 classifier
    if mode in {"llm", "groq", "gemini"}:
        provider: LLMProvider = llm_provider if mode == "llm" else mode  # type: ignore[assignment]
        data = _call_llm_stage1(
            handle,
            reel.display_name,
            caption,
            early_cc_text,
            provider=provider,
            model=model,
        )
        entities = [str(e).strip() for e in data.get("mentioned_entities", []) if str(e).strip()][:5]
        raw_domain = str(data.get("domain", "none"))
        allowed_domains = set(_DOMAIN_LABELS.keys())
        domain: DomainType = raw_domain if raw_domain in allowed_domains else "general_claim"  # type: ignore[assignment]
        should_inv = bool(data.get("should_investigate", False))
        if reel.manual_tap:
            should_inv = True
        reason = (
            "manual_tap"
            if (reel.manual_tap and not bool(data.get("should_investigate", False)))
            else ("claim_detected" if should_inv else "silent_banter")
        )
        safe_query = (
            _sanitize_gemini_query(str(data.get("claim_query", "")), combined_text, domain, entities)
            if should_inv
            else ""
        )
        return Stage1TriageOutput(
            should_investigate=should_inv,
            trigger_reason=reason,  # type: ignore[arg-type]
            trigger_time_sec=trigger_time,
            handle=handle,
            display_name=reel.display_name,
            is_ad=False,
            domain=domain if should_inv else "none",
            claim_query=safe_query,
            mentioned_entities=entities if should_inv else [],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    # Heuristic mode (simulating lightweight on-device Stage 1 classifier)
    domain, score, topics = _score_domains(combined_text)
    entities = _extract_entities(combined_text)
    banter_hits = sum(1 for pat in _BANTER_PATTERNS if pat.search(combined_text))

    # Banter/skit guard: suppress weak domain hits overwhelmed by entertainment/skit cues.
    if banter_hits > 0 and score < 4:
        should_inv = False
    elif score >= 2:
        should_inv = True
    else:
        should_inv = False

    if reel.manual_tap and not should_inv:
        return Stage1TriageOutput(
            should_investigate=True,
            trigger_reason="manual_tap",
            trigger_time_sec=trigger_time,
            handle=handle,
            display_name=reel.display_name,
            is_ad=False,
            domain="none",
            claim_query="manual creator context lookup",
            mentioned_entities=entities,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    if not should_inv:
        return Stage1TriageOutput(
            should_investigate=False,
            trigger_reason="silent_banter",
            trigger_time_sec=trigger_time,
            handle=handle,
            display_name=reel.display_name,
            is_ad=False,
            domain="none",
            claim_query="",
            mentioned_entities=[],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    return Stage1TriageOutput(
        should_investigate=True,
        trigger_reason="claim_detected",
        trigger_time_sec=trigger_time,
        handle=handle,
        display_name=reel.display_name,
        is_ad=False,
        domain=domain,
        claim_query=_build_safe_query(domain, topics, entities),
        mentioned_entities=entities,
        latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
    )
