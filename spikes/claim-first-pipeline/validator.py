"""Automated wording & source validator enforcing docs/wording-rules.md."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from schemas import Stage2Verdict

MANUAL_TAP_EMPTY_TAKEAWAY = (
    "Nothing documented found in public records. This does not mean no ties exist."
)

# Exact banned words/phrases from docs/wording-rules.md §5
BANNED_PHRASE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # Motive / editorializing
    ("because", re.compile(r"\bbecause\b", re.IGNORECASE)),
    ("paid to say", re.compile(r"\bpaid\s+to\s+say\b", re.IGNORECASE)),
    ("paid off", re.compile(r"\bpaid\s+off\b", re.IGNORECASE)),
    ("shill", re.compile(r"\bshill(?:s|ing|ed)?\b", re.IGNORECASE)),
    ("grifter", re.compile(r"\bgrifter(?:s)?\b", re.IGNORECASE)),
    ("propaganda", re.compile(r"\bpropaganda\b", re.IGNORECASE)),
    ("biased", re.compile(r"\bbiased\b", re.IGNORECASE)),
    ("pushing an agenda", re.compile(r"\bpushing\s+an\s+agenda\b", re.IGNORECASE)),
    ("corrupt", re.compile(r"\bcorrupt(?:ion|ed)?\b", re.IGNORECASE)),
    ("bought", re.compile(r"\bbought\b", re.IGNORECASE)),
    ("conflict of interest", re.compile(r"\bconflicts?\s+of\s+interest\b", re.IGNORECASE)),
    # Misreads LDA filings: lobbying spend goes to staff and firms, never to Congress.
    # Donations to a named campaign or PAC ("Senate candidate X") stay allowed.
    ("lobbying payments", re.compile(r"\blobbying\s+payments?\b", re.IGNORECASE)),
    (
        "payments to congress",
        re.compile(
            r"\b(?:paid|pays|payments?|gave|spent|spending|expenses)\b[^.;]{0,40}?\bto\s+(?:the\s+)?(?:u\.?s\.?\s+)?"
            r"(?:senate|congress|house|senators|lawmakers)\b"
            r"(?!\s+(?:candidates?|campaigns?|races?|majority|leadership|democrats?|republicans?|conservatives))",
            re.IGNORECASE,
        ),
    ),
    # Gossip / hedging
    ("allegedly", re.compile(r"\ballegedly\b", re.IGNORECASE)),
    ("rumored", re.compile(r"\brumou?red\b", re.IGNORECASE)),
    ("people say", re.compile(r"\bpeople\s+say\b", re.IGNORECASE)),
    ("critics claim", re.compile(r"\bcritics\s+claim\b", re.IGNORECASE)),
    ("reportedly linked", re.compile(r"\breportedly\s+linked\b", re.IGNORECASE)),
    ("accused of", re.compile(r"\baccused\s+of\b", re.IGNORECASE)),
    # Bureaucratic filler
    ("may have a material connection", re.compile(r"\bmay\s+have\s+a\s+material\s+connection\b", re.IGNORECASE)),
    ("potential affiliation", re.compile(r"\bpotential\s+affiliation\b", re.IGNORECASE)),
    ("could be influenced by", re.compile(r"\bcould\s+be\s+influenced\s+by\b", re.IGNORECASE)),
    # False clearance
    # "Clean Air and Water" is an official lobbying topic.
    ("clean", re.compile(r"\bclean\b(?!\s+air\s+and\s+water\b)", re.IGNORECASE)),
    ("unbiased", re.compile(r"\bunbiased\b", re.IGNORECASE)),
    ("independent", re.compile(r"\bindependent\b", re.IGNORECASE)),
    ("no conflicts", re.compile(r"\bno\s+conflicts\b", re.IGNORECASE)),
    ("trustworthy", re.compile(r"\btrustworthy\b", re.IGNORECASE)),
]

# A receipt shows a payment, role or filing, never its effect. "Influence" and "Sway" with a capital
# are allowed, so names such as "Influence Media" pass. Receipt titles are not checked: they may be
# published headlines.
_EFFECT_CLAIM_RE = re.compile(
    r"\b(?:influence|sway|[Ii]nfluenc(?:es|ed|ing)|[Ss]way(?:s|ed|ing)"
    r"|[Ss]hap(?:e|es|ed|ing)\s+(?:\w+\s+){0,2}(?:policy|policies|legislation|laws?|regulations?|opinions?))\b"
)

BANNED_DOMAINS: set[str] = {
    "reddit.com",
    "tmz.com",
    "quora.com",
    "perezhilton.com",
    "dailymail.co.uk",
    "pagesix.com",
    "thesun.co.uk",
    "fandom.com",
    "tiktok.com",
    "instagram.com",
    "facebook.com",
    "fb.com",
    "threads.net",
}

MAX_TAKEAWAY_CHARS = 220

_TIME_TOKEN_RE = re.compile(r"\b(?:19|20)\d{2}\b|\bpresent\b|\bin this post\b", re.IGNORECASE)


def _hostname(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def is_banned_domain(url: str) -> bool:
    if url.startswith("in-post://"):
        return False
    host = _hostname(url)
    if not host:
        return True
    return any(host == d or host.endswith("." + d) for d in BANNED_DOMAINS)


def _check_banned_phrases(text: str, field_name: str) -> list[str]:
    errs: list[str] = []
    if not text:
        return errs
    for label, pat in BANNED_PHRASE_PATTERNS:
        if pat.search(text):
            errs.append(f"banned_phrase:{field_name}:{label}")
    return errs


def validate_verdict(
    verdict: Stage2Verdict,
    allowed_urls: set[str] | None = None,
    manual_tap: bool = False,
) -> list[str]:
    """Validate a Stage2Verdict against docs/wording-rules.md and URL allowlist."""
    errors: list[str] = []

    # Always scan badge + takeaway + receipt titles/details for banned phrases.
    # For the exact manual-tap empty takeaway, no banned phrases appear anyway.
    errors.extend(_check_banned_phrases(verdict.badge or "", "badge"))
    errors.extend(_check_banned_phrases(verdict.takeaway, "takeaway"))
    for idx, rcpt in enumerate(verdict.receipts):
        errors.extend(_check_banned_phrases(rcpt.title, f"receipt[{idx}].title"))
        errors.extend(_check_banned_phrases(rcpt.detail, f"receipt[{idx}].detail"))

    # The detail of a web receipt is a quote we found on the page, so those words are the source's own.
    ours = [("badge", verdict.badge or ""), ("takeaway", verdict.takeaway)]
    ours += [(f"receipt[{i}].detail", r.detail) for i, r in enumerate(verdict.receipts) if r.source_type != "web"]
    errors.extend(f"unproven_effect:{name}" for name, text in ours if _EFFECT_CLAIM_RE.search(text))

    if verdict.level == 0:
        if verdict.badge is not None:
            errors.append("level0_must_have_null_badge")
        if manual_tap and verdict.takeaway != MANUAL_TAP_EMPTY_TAKEAWAY:
            errors.append("level0_manual_tap_exact_disclaimer_required")
        return errors

    # Level 1–3 rules
    badge = (verdict.badge or "").strip()
    if not badge:
        errors.append("missing_badge")
    else:
        word_count = len(badge.split())
        if word_count < 1 or word_count > 4:
            errors.append(f"badge_word_count_invalid:{word_count}")

    takeaway = verdict.takeaway.strip()
    if not takeaway:
        errors.append("missing_takeaway")
    else:
        if len(takeaway) > MAX_TAKEAWAY_CHARS:
            errors.append(f"takeaway_too_long:{len(takeaway)}")
        if not _TIME_TOKEN_RE.search(takeaway):
            errors.append("takeaway_missing_time_or_year")

    if not verdict.receipts:
        errors.append("missing_receipts")

    for idx, rcpt in enumerate(verdict.receipts):
        if not rcpt.date.strip():
            errors.append(f"receipt[{idx}].missing_date")
        url = rcpt.url.strip()
        if not (url.startswith("https://") or url.startswith("in-post://")):
            errors.append(f"receipt[{idx}].invalid_scheme")
            continue
        if is_banned_domain(url):
            errors.append(f"receipt[{idx}].banned_domain:{_hostname(url)}")
        if allowed_urls is not None and url.startswith("https://") and url not in allowed_urls:
            errors.append(f"receipt[{idx}].hallucinated_url:{url}")

    return errors
