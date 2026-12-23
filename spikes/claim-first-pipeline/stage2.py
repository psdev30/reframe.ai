"""Stage 2: look up the creator, then decide whether a documented tie is worth showing.

Modes:
- `offline`: free official registries and fixed rules. No API key and no web search.
- `live`: the same registries, then a model searches the web and submits a finding (see
  research.py). If one model's allowance runs out, the next one takes over. The models are sent
  only `{handle, display_name, domain, claim_query, mentioned_entities}`, registry results and
  search results, never captions.

Every live web receipt must carry a quote that we find on a page we showed the model.
"""

from __future__ import annotations

import datetime
import json
import re
import time
from typing import Any, Literal, get_args
from urllib.parse import urlsplit

import web_search
from amounts import Amount, find_amounts, is_proven, needs_proof, plain, quoted_amounts
from llm import DEFAULT_MODELS, LLMProvider, chat_with_tools, has_key
from registries import is_matching_lda_client, run_all_registries
from research import (
    check_receipts,
    fix_dates,
    names_organization,
    run_research,
    unsupported_years,
)
from schemas import Receipt, Stage1TriageOutput, Stage2Verdict, TieCategory
from validator import MANUAL_TAP_EMPTY_TAKEAWAY, MAX_TAKEAWAY_CHARS, breaks_wording_rules, validate_verdict

__all__ = [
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


def _filing_urls(reg_bundle: dict[str, Any]) -> set[str]:
    """Official records. Wikipedia and Wikidata are not filings, so they need a quote."""
    wd = ((reg_bundle.get("sources") or {}).get("wikidata") or {}).get("data") or {}
    return _collect_allowed_urls_from_registries(reg_bundle) - {
        wd.get("wikidata_url"), wd.get("wikipedia_url")
    }


def _date_evidence(receipts: list[Receipt], reg_bundle: dict[str, Any]) -> str:
    """The text a stated year must appear in: the proven quotes, and any filings cited."""
    filing_urls = _filing_urls(reg_bundle)
    evidence = " ".join(r.detail for r in receipts if r.url not in filing_urls)
    if any(r.url in filing_urls for r in receipts):
        evidence += json.dumps(reg_bundle.get("sources", {}))
    return evidence


_QUARTER = r"Q[1-4]|[1-4]Q|(?:first|second|third|fourth|1st|2nd|3rd|4th)[\s-]quarter(?:\s\(Q[1-4]\))?"
_YEAR = r"(?<![\d$.,])(?:19|20)\d\d"
_PERIOD_RE = re.compile(
    rf"\b(?P<year_first>{_YEAR})(?:['\u2019]s)?,?[\s-]\(?(?P<quarter_last>{_QUARTER})(?!\w)(?!,?\s(?:of\s)?\(?{_YEAR})"
    rf"|\b(?P<quarter>{_QUARTER})(?!\w)(?:,?\s(?:of\s)?\(?(?P<year>{_YEAR}|['\u2019]\d\d)\b)?|\b(?P<year_alone>{_YEAR})\b",
    re.IGNORECASE,
)
_REPEATS_RE = re.compile(r"\b(?:(?:a|per|each|every)[\s-](?:year|quarter|month|week|day)|annually|yearly|quarterly|monthly)\b", re.IGNORECASE)


def _periods(text: str) -> list[tuple[int, str]]:
    """Where each quarter or year stands in the text, written like "Q4 2025", "Q4" or "2025"."""
    # Our own source note gives the filing's year, not the period of the amount.
    source = r"\((?:U\.?S\.? )?(?:Senate LDA|Senate|LDA)(?: filings?)?,? \d{4}\)"
    text = re.sub(source, lambda m: " " * len(m.group(0)), text)
    found = []
    for match in _PERIOD_RE.finditer(text):
        quarter = (match["quarter_last"] or match["quarter"] or "").lower()
        number = re.search(r"[1-4]", quarter)
        words = ("first", "second", "third", "fourth")
        name = f"Q{number[0] if number else words.index(re.split(r'[^a-z]', quarter)[0]) + 1}" if quarter else ""
        year = match["year_first"] or match["year"] or match["year_alone"] or ""
        found.append((match.start(), f"{name} {'20' + year[1:] if len(year) == 3 else year}".strip()))
    return found


def _is_for_quarter(periods: list[tuple[int, str]], amount: Amount, period: str) -> bool:
    """True if a text with these periods gives the amount for this quarter, such as "Q4 2025".

    The filing's year on its own or another quarter makes the amount wrong or unclear. Any other
    year is fine as long as the quarter is the first date after the amount, or if none follows,
    the last one before it.
    """
    if any(p != period and (p.startswith("Q") or p == period[-4:]) for _, p in periods):
        return False
    after = [p for start, p in periods if start >= amount.end]
    before = [p for start, p in periods if start < amount.start]
    return (after[0] if after else before[-1] if before else "") == period


def _record_amounts(data: Any) -> list[tuple[float, str]]:
    """The numbers in a registry record with their currency, and any in the names it lists."""
    if isinstance(data, str):
        return quoted_amounts(data)
    if isinstance(data, list):
        return [amount for item in data for amount in _record_amounts(item)]
    found: list[tuple[float, str]] = []
    for key, value in data.items() if isinstance(data, dict) else ():
        if isinstance(value, (int, float)):
            found.append((float(value), "USD" if key.endswith("usd") else ""))
        elif not isinstance(value, str) or key in ("name", "client_name", "query_org"):
            found += _record_amounts(value)
    return found


def _amount_errors(text: str, receipts: list[Receipt], reg_bundle: dict[str, Any]) -> list[str]:
    """Sums of money and large numbers in the text that no quote or cited filing gives."""
    text = plain(text)
    cited = {r.url for r in receipts}
    proven = [amount for r in receipts if r.source_type == "web" for amount in quoted_amounts(r.detail)]
    lobbying: list[tuple[str, tuple[float, str]]] = []  # Quarter and amount, for each cited filing.
    # "2024-25" names two years.
    years_named = set(re.findall(r"\b20\d\d\b", re.sub(r"\b20(\d\d[-\u2013/])(\d\d)\b(?!-)", r"20\g<1>20\2", text)))
    for payload in (reg_bundle.get("sources") or {}).values():
        data = (payload or {}).get("data") or []
        for record in data if isinstance(data, list) else [data]:
            # The NPI page shows who a doctor is, not what they were paid.
            if not cited & {v for k, v in record.items() if isinstance(v, str) and k != "npi_url"}:
                continue
            numbers = _record_amounts(record)
            if period := record.get("spend_period"):
                spent = (record.get("lobbying_spend_usd") or 0.0, "USD")
                lobbying.append((str(period), spent))
                numbers = [n for n in numbers if n != spent]
            # Payment totals cover every year listed, so they are wrong beside only some of them.
            years = {str(year) for year in record.get("years") or []}
            if years & years_named and not {min(years), max(years)} <= years_named:
                numbers = [n for n in numbers if n[1] != "USD"]
            proven += numbers
    # "$8.4M a year" is not what a quarterly filing shows, so then no quarter fits.
    periods = [] if _REPEATS_RE.search(text) else _periods(text)
    return [
        f"unsupported_amount:{amount.written}"
        for amount in find_amounts(text)
        if needs_proof(amount)
        and not is_proven(amount, proven + [spent for period, spent in lobbying if _is_for_quarter(periods, amount, period)])
    ]


def _compact_registries(reg_bundle: dict[str, Any]) -> str:
    """Registry results as short JSON, with the URLs the model may cite."""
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

    return json.dumps(
        {"registries": compact_regs, "urls": sorted(_collect_allowed_urls_from_registries(reg_bundle))},
        ensure_ascii=False,
    )


def _research_with_backup(
    first: LLMProvider,
    model: str | None,
    system_prompt: str,
    user_prompt: str,
    wait_for_quota: bool,
) -> tuple[dict[str, Any], dict[str, str], dict[str, str], str]:
    """Research with the first provider, then start over with the next if it fails.

    Returns the finding, the text and the titles of the pages by URL, and the provider that answered.
    """
    done: dict[str, list[dict[str, str]]] = {}

    def search(query: str) -> list[dict[str, str]]:
        key = query.strip().lower()
        if key not in done:
            done[key] = web_search.search(query)
        return done[key]

    error: Exception = RuntimeError("Set GEMINI_API_KEY or GROQ_API_KEY for live lookups.")
    for provider in [first, *(p for p in DEFAULT_MODELS if p != first)]:
        if not has_key(provider):
            continue
        chosen = model if provider == first else None

        def ask(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            return chat_with_tools(provider, chosen, messages, tools, wait_for_quota)

        try:
            raw, pages = run_research(ask, search, system_prompt, user_prompt)
            titles = {result["url"]: result["title"] for results in done.values() for result in results}
            return raw, pages, titles, provider
        except (RuntimeError, OSError, ValueError, KeyError) as exc:
            error = exc
    raise error


def _llm_synthesize(
    triage: Stage1TriageOutput,
    reg_bundle: dict[str, Any],
    provider: LLMProvider = "gemini",
    model: str | None = None,
    wait_for_quota: bool = True,
) -> tuple[Stage2Verdict, dict[str, str], str]:
    """Return the checked verdict, the pages shown to the model, and which provider answered."""
    evidence_str = _compact_registries(reg_bundle)

    system_rules = (
        "You are Reframe's researcher. A creator is making a claim in a short video. Find any documented "
        "tie of theirs that matters to that claim: a company they founded, own, work for or are paid by, "
        "or a political or lobbying role.\n"
        "Always work in this order:\n"
        "A. Search the web, even when the registries found nothing: they rarely list companies. "
        "Choose your own searches. In the first one, look for companies of theirs that sell something related to "
        "the subject of the claim. Never put a company you remember in it: your memory is out of date. "
        "Search again if the results do not fit the claim; you have at most 3 searches.\n"
        "B. Read the passages. Make sure they are about this creator, not a namesake.\n"
        "C. List every business and role you found, and pick the one closest to the claim. "
        "If there is no particular claim, pick the most significant business.\n"
        "D. Write it up following docs/wording-rules.md:\n"
        "1. Plain English badge (2-4 words max) + 1 plain sentence takeaway (<=200 chars) "
        "naming the organization. State only what your quotes or filings say. Include a year only if the quote "
        "or filing gives it for that tie; otherwise leave it out and we add the date. "
        "Any dollar amount must be in your quote or the filing you cite, or we discard the finding.\n"
        "2. State the documented tie — NEVER claim motive or guess why they posted. Receipts prove payments, roles "
        "and filings, not effects: never say or imply that anyone influenced, shaped or swayed policy, lawmakers or opinion.\n"
        "3. Primary receipts only: official filings, the creator's or company's own pages, Wikipedia, or reputable news. "
        "Cite only pages from your search results. Copy into `quote` one sentence, word for word and at most 200 characters, that names the organization and proves the tie. "
        "We check every quote against the page and discard the finding if it is not there. "
        "Official filings from the registries need no quote; give `date` and `detail` instead.\n"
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
        "for [spend_period]' using lobbying_spend_usd exactly; if it is null, give NO dollar amount. "
        "In a sentence about a person tied to the org, leave the amount out; the receipt shows it. `topics` lists what the filing covers. Copy up to 2 that fit the claim, word for word, "
        "into lobbying_topics, and we show them. Do not say anywhere else what the lobbying was about.\n"
        "   CMS amounts add up every year in `years`. Name the first and the last of them, or no year.\n"
        "7. BANNED words (never output in badge, takeaway, or receipt title/detail): because, paid to say, paid off, shill, grifter, "
        "propaganda, biased, pushing an agenda, corrupt, bought, conflict of interest, "
        "allegedly, rumored, people say, critics claim, reportedly linked, accused of, "
        "may have a material connection, potential affiliation, could be influenced by, "
        "clean, unbiased, independent, no conflicts, trustworthy, lobbying payments, payments to Congress/the Senate.\n"
        "If level==0 and manual_tap is true, takeaway MUST be exactly: "
        f"'{MANUAL_TAP_EMPTY_TAKEAWAY}'"
    )

    # A tap with no detected claim arrives with a placeholder, which is no use as a search.
    claim = triage.claim_query if triage.domain != "none" else "none in particular; the user asked who this is"
    user_prompt = (
        f"manual_tap={triage.trigger_reason == 'manual_tap'}\n"
        f"Creator: @{triage.handle} ({triage.display_name})\n"
        f"Domain: {triage.domain}\n"
        f"Claim summary: {claim}\n"
        f"Entities: {triage.mentioned_entities}\n\n"
        f"Official registry results:\n{evidence_str}\n\n"
        "When your research is done, answer with submit_finding."
    )

    raw, pages, titles, used = _research_with_backup(provider, model, system_rules, user_prompt, wait_for_quota)
    organization = str(raw.get("organization") or "")
    original = str(raw.get("takeaway") or "")
    takeaway = _cut_effect(original, organization)
    filing_urls = _filing_urls(reg_bundle)
    receipts = check_receipts(raw.get("receipts") or [], pages, filing_urls, organization)
    if unsupported_years(takeaway, _date_evidence(receipts, reg_bundle)):
        takeaway = original  # An invented year is no reason to trust the cut; see _cut_effect.
    if not names_organization(takeaway, organization):
        receipts = [r for r in receipts if r.url in filing_urls]  # The quotes prove some other tie.
    for r in receipts:
        if r.source_type == "web":
            r.title = _page_title(r.url, titles.get(r.url, ""))
    filings = _word_filings_from_data(receipts, reg_bundle, raw.get("lobbying_topics"))
    level = max(0, min(3, int(raw.get("level", 0))))
    badge = _usable_badge(raw.get("badge"))
    valid_categories = set(get_args(TieCategory))
    raw_cat = str(raw.get("tie_category", "none") or "none")
    tie_category: TieCategory = raw_cat if raw_cat in valid_categories else "none"  # type: ignore[assignment]
    own = _own_lobbying_finding(
        takeaway, organization, tie_category, receipts, filings, triage, raw.get("lobbying_topics")
    )
    if level > 0 and own:
        takeaway, receipts = own
        level, badge, tie_category = 2, "Lobbies Congress", "institutional_lobbying"
    if level >= 2 and not badge:  # Level 1 is a single event, which must not become a label.
        badge = _plain_badge(organization, takeaway, triage)
    if level > 0:
        takeaway = fix_dates(takeaway, _date_evidence(receipts, reg_bundle))
    verdict = Stage2Verdict(
        level=level,
        badge=badge,
        takeaway=takeaway,
        receipts=receipts,
        tie_category=tie_category,
        gate2_relevant=bool(raw.get("gate2_relevant", False)),
        identity_resolved=bool(raw.get("identity_resolved", reg_bundle.get("identity_resolved", False))),
    )
    if verdict.level > 0 and not (verdict.gate2_relevant and verdict.receipts):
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
    return verdict, pages, used


# A final clause that says nothing but an effect, e.g. ", influencing U.S. drug policy", maybe
# followed by "(2021)". It must end at the thing influenced: more words could hold the end of a tie.
_EFFECT_CLAUSE_RE = re.compile(
    r",\s*(?:(?:thereby|thus)\s+)?(?:influenc|shap|sway)ing\s+"
    r"(?:(?:U\.S\.|\$[\d.]+\w*|[a-z-]+)\s+){0,5}"
    r"(?:policy|policies|legislation|laws?|regulations?|opinions?|debates?|congress|lawmakers|votes?)\b"
    r"(?=(?:\s*\((?:19|20)\d{2}\))?\.?\s*$)",
    re.IGNORECASE,
)


def _usable_badge(badge: Any) -> str | None:
    """The model's badge, or None if it gave none or more than the four words we show."""
    text = str(badge or "").strip()
    return None if text.lower() in ("", "null", "none", "n/a") or len(text.split()) > 4 else text


def _plain_badge(organization: str, takeaway: str, triage: Stage1TriageOutput) -> str:
    """A badge for a proven tie the model gave no usable one for: "Acme Labs tie".

    It says no more than the takeaway, which still has to pass every check.
    """
    badge = f"{organization.strip()} tie"
    is_creator = names_organization(triage.display_name, organization) or is_matching_lda_client(organization, triage.handle)
    fits = len(badge.split()) <= 4 and len(badge) <= 28
    return badge if fits and not is_creator and names_organization(takeaway, organization) else "Documented tie"


def _cut_effect(takeaway: str, organization: str) -> str:
    """Drop a final clause that claims an effect. The validator blocks the ones we leave.

    The rest must still name the organization and give a year. Without its own year it would be
    dated today, and a tie that the clause placed in the past would look current.
    """
    cut = _EFFECT_CLAUSE_RE.sub("", takeaway)
    return cut if names_organization(cut, organization) and re.search(r"\b(?:19|20)\d{2}\b", cut) else takeaway


def _word_filings_from_data(
    receipts: list[Receipt], reg_bundle: dict[str, Any], picked_topics: Any
) -> dict[str, dict[str, Any]]:
    """Reword cited Senate filings from the registry data. Returns that data by URL."""
    lda = (reg_bundle.get("sources", {}).get("senate_lda") or {}).get("data") or []
    by_url = {m["filing_document_url"]: m for m in lda if m.get("filing_document_url")}
    for r in receipts:
        if match := by_url.get(r.url):
            r.title, r.source_type = "U.S. Senate LDA", "senate_lda"
            r.date = str((match.get("years") or [r.date])[0])
            r.detail = _lda_detail(match, _fitting_topics(match, picked_topics))
        elif r.source_type != "web":  # A web receipt is a quote, so it stays word for word.
            r.detail = _EFFECT_CLAUSE_RE.sub("", r.detail)
    return {r.url: by_url[r.url] for r in receipts if r.url in by_url}


def _own_lobbying_finding(
    takeaway: str,
    organization: str,
    tie_category: str,
    receipts: list[Receipt],
    filings: dict[str, dict[str, Any]],
    triage: Stage1TriageOutput,
    picked_topics: Any,
) -> tuple[str, list[Receipt]] | None:
    """The sentence and receipts to use when the creator is the org that filed, or None.

    The model's sentence stays if it is about something else: it cites another org's filing, or a
    web page for a tie with another org or one that has nothing to do with lobbying.
    """
    cited = [r for r in receipts if r.url in filings]
    orgs = [filings[r.url].get("query_org") or filings[r.url]["client_name"] for r in cited]

    def is_creator(org: str) -> bool:
        return any(is_matching_lda_client(org, name) for name in (triage.handle, triage.display_name))

    if not cited or not all(is_creator(org) for org in orgs):
        return None
    about_lobbying = (tie_category == "institutional_lobbying" and "$" in takeaway) or re.search(
        r"\b(?:lobb(?:y|ying|ied|ies|yists?)|LDA)\b", takeaway, re.IGNORECASE
    )
    # The model may give the org's full legal name, or name Congress as the other side.
    legal_name = re.sub(r"\s*\([^()]*\)$", "", filings[cited[0].url]["client_name"])
    about_itself = is_creator(organization) or is_matching_lda_client(legal_name, organization) or re.fullmatch(
        r"(?:the )?(?:u\.?s\.? )?(?:congress|senate|house(?: of representatives)?)", organization.strip(), re.IGNORECASE
    )
    if len(cited) < len(receipts) and not (about_itself and about_lobbying):
        return None
    match = filings[cited[0].url]
    summary, source = _lda_summary({**match, "client_name": orgs[0]}), f" (Senate LDA, {cited[0].date})."
    topics = _fitting_topics(match, picked_topics)
    for shown in (topics, topics[:1], topics[1:]):
        sentence = f"{summary}{_topic_phrase(shown)}{source}"
        if len(sentence) <= MAX_TAKEAWAY_CHARS:
            return sentence, cited
    return summary + source, cited


def _fitting_topics(match: dict[str, Any], picked: Any) -> list[str]:
    """The topics the model picked, at most 2, leaving out any the filing does not list."""
    listed = {topic.lower(): topic for topic in match.get("topics") or []}
    names = [str(topic).strip().lower() for topic in picked] if isinstance(picked, list) else []
    return list(dict.fromkeys(listed[name] for name in names if name in listed))[:2]


def _topic_phrase(shown: list[str]) -> str:
    """Always "including": the org's other filings may list more topics than this one."""
    joined = (", and " if any(" and " in topic for topic in shown) else " and ").join(shown)
    return f", on topics including {joined}" if shown else ""


def _page_title(url: str, title: str) -> str:
    """The page's own title, or its address, whichever we may show."""
    for text in (title.strip()[:120], urlsplit(url).hostname or ""):
        if text and not breaks_wording_rules(text):
            return text
    return "Web page"


def _lda_summary(match: dict[str, Any]) -> str:
    """State the lobbying tie, with an amount only when the cited filing prints one."""
    if match.get("lobbying_spend_usd"):
        return (
            f"{match['client_name']} reported {_format_usd(match['lobbying_spend_usd'])} "
            f"in lobbying expenses for {match['spend_period']}"
        )
    return f"{match['client_name']} is a named client in federal lobbying filings"


def _lda_detail(match: dict[str, Any], fitting: list[str] | None = None) -> str:
    """The receipt text for a Senate filing: the tie, then its topics, the fitting ones first."""
    topics = list(dict.fromkeys([*(fitting or []), *(match.get("topics") or [])]))
    if not topics:
        return f"{_lda_summary(match)}."
    more = f" and {len(topics) - 6} more" if len(topics) > 6 else ""
    return f"{_lda_summary(match)}. Topics listed: {', '.join(topics[:6])}{more}."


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
                            detail=_lda_detail(l0),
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
                    detail=_lda_detail(m),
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
    llm_provider: LLMProvider = "gemini",
    stage2_model: str | None = None,
    wait_for_quota: bool = True,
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
        return verdict, {
            "sources": {},
            "pages_read": [],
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
                "total_ms": round((time.perf_counter() - t_total) * 1000.0, 2),
            },
        )
        verdict.validation_errors = validate_verdict(verdict, manual_tap=False)
        return verdict, {
            "sources": {},
            "pages_read": [],
            "cache_hit": False,
        }

    reg_bundle = run_all_registries(triage, use_cache)
    allowed_urls = _collect_allowed_urls_from_registries(reg_bundle)

    research_ms = 0.0
    pages: dict[str, str] = {}
    used = ""
    if mode == "live":
        t_research = time.perf_counter()
        verdict, pages, used = _llm_synthesize(
            triage, reg_bundle, provider=llm_provider, model=stage2_model, wait_for_quota=wait_for_quota
        )
        research_ms = round((time.perf_counter() - t_research) * 1000.0, 2)
        allowed_urls |= set(pages)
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
        "research_ms": research_ms,
        "total_ms": total_ms,
    }
    verdict.validation_errors = validate_verdict(
        verdict,
        allowed_urls=allowed_urls,
        manual_tap=manual_tap,
    )
    if mode == "live" and verdict.level > 0:
        evidence = _date_evidence(verdict.receipts, reg_bundle)
        stated = " ".join([verdict.takeaway, *(r.date for r in verdict.receipts)])
        verdict.validation_errors += [f"unsupported_year:{year}" for year in unsupported_years(stated, evidence)]
        filing_texts = [text for r in verdict.receipts if r.source_type != "web" for text in (r.title, r.detail)]
        for text in (verdict.badge or "", verdict.takeaway, *filing_texts):
            verdict.validation_errors += _amount_errors(text, verdict.receipts, reg_bundle)
    meta = {
        "sources": reg_bundle.get("sources", {}),
        "pages_read": list(pages),
        "model_provider": used,
        "cache_hit": bool(reg_bundle.get("cache_hit", False)),
        "verified_name": reg_bundle.get("verified_name"),
    }
    return verdict, meta


def run_stage2(
    triage: Stage1TriageOutput,
    mode: Literal["offline", "live"] = "offline",
    use_cache: bool = True,
    llm_provider: LLMProvider = "gemini",
    stage2_model: str | None = None,
    wait_for_quota: bool = True,
) -> Stage2Verdict:
    """Convenience wrapper returning only `Stage2Verdict`."""
    verdict, _ = run_stage2_with_meta(
        triage,
        mode=mode,
        use_cache=use_cache,
        llm_provider=llm_provider,
        stage2_model=stage2_model,
        wait_for_quota=wait_for_quota,
    )
    return verdict
