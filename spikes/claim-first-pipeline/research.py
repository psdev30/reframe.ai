"""Stage 2 research: the model decides what to search for, and we check what it cites.

The model asks for searches, we run them and hand back the passages, and it submits a finding.
Models also invent quotes and dates, so a receipt counts only if its quote names the
organization and appears word for word on a page we showed the model.
"""

from __future__ import annotations

import datetime
import json
import re
from collections.abc import Callable
from typing import Any, get_args
from urllib.parse import unquote, urlsplit

from schemas import Receipt, TieCategory
from validator import is_banned_domain

MAX_SEARCHES = 3
MAX_TURNS = 7
MIN_QUOTE_WORDS = 5
MAX_DETAIL_CHARS = 240

SEARCH_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "Search the web. Returns the matching passages of the best pages.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
}

FINDING_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "submit_finding",
        "description": "Submit the final answer, once the research is done.",
        "parameters": {
            "type": "object",
            "properties": {
                "level": {"type": "integer", "enum": [0, 1, 2, 3]},
                "organization": {
                    "type": ["string", "null"],
                    "description": "The company, group, campaign or person the tie is with, spelled as in the quote.",
                },
                "badge": {"type": ["string", "null"]},
                "takeaway": {"type": "string"},
                "tie_category": {"type": "string", "enum": list(get_args(TieCategory))},
                "lobbying_topics": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Senate filings only: up to 2 of the filing's topics that fit the claim.",
                },
                "gate2_relevant": {"type": "boolean"},
                "identity_resolved": {"type": "boolean"},
                "receipts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "url": {"type": "string"},
                            "quote": {"type": ["string", "null"], "description": "Web pages only."},
                            "date": {"type": ["string", "null"], "description": "Official filings only."},
                            "detail": {"type": ["string", "null"], "description": "Official filings only."},
                        },
                        "required": ["title", "url"],
                    },
                },
            },
            "required": ["level", "takeaway", "tie_category", "gate2_relevant", "identity_resolved", "receipts"],
        },
    },
}

_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:[^()]|\([^()]*\))*\)")
_FOOTNOTE_RE = re.compile(r"\\?\[(?:\d+|[a-z])\\?\]")
_ORG_EXTRAS_RE = re.compile(r"^the | (?:inc|llc|ltd|corp|co)$")
_GAP_RE = re.compile(r"\u2026|\.{3}")
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_SCALES = {"": 1, "k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6}
_SCALES |= {"b": 1e9, "bn": 1e9, "billion": 1e9, "trillion": 1e12}
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_SCALE_WORD = r"thousand|million|billion|trillion|mn|bn"
# "$8.4M", "USD 8 million", "8 million dollars", or just "8 million".
_MONEY_RE = re.compile(
    rf"(?:\bUS\s?\$|[$\u00a3\u20ac]|\bUSD)\s?(?P<symbol_number>{_NUMBER})(?:[\s-]?(?P<symbol_scale>{_SCALE_WORD})\b|(?P<letter>[kmb])\b)?"
    rf"|(?<![\w.,$])(?P<number>{_NUMBER})(?:[\s-]?(?P<scale>million|billion|trillion)\b(?:\s(?:dollars|USD)\b)?|(?P<plain_letter>[kmb])?\s(?:dollars|USD)\b)",
    re.IGNORECASE,
)


Ask = Callable[[list[dict[str, Any]], list[dict[str, Any]]], dict[str, Any]]
Search = Callable[[str], list[dict[str, str]]]


def _read_arguments(text: Any) -> dict[str, Any]:
    """The JSON object in the text, or {} if there is none."""
    text = str(text or "")
    try:
        data = json.loads(text[text.find("{") : text.rfind("}") + 1])
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def run_research(
    ask: Ask, search: Search, system_prompt: str, user_prompt: str
) -> tuple[dict[str, Any], dict[str, str]]:
    """Let the model search until it submits a finding.

    Returns the finding and the text we showed the model for each page, by URL. Models sometimes
    send their answer to a tool that does not exist, so an answer is recognized by its contents.
    """
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    pages: dict[str, str] = {}
    searches = 0
    for _ in range(MAX_TURNS):
        message = ask(messages, [SEARCH_TOOL, FINDING_TOOL])
        calls = message.get("tool_calls") or []
        messages.append({"role": "assistant", "content": message.get("content") or ""})
        if not calls:
            finding = _read_arguments(message.get("content"))
            if "level" in finding and searches:
                return finding, pages
            messages.append({"role": "user", "content": "Search first, then answer by calling submit_finding."})
            continue

        messages[-1]["tool_calls"] = calls
        for call in calls:
            name = str(call["function"].get("name") or "")
            arguments = _read_arguments(call["function"].get("arguments"))
            if "level" in arguments:
                if searches:
                    return arguments, pages
                answer = "Search first. Call web_search before submit_finding."
            elif name.endswith("web_search") and arguments.get("query"):
                if searches < MAX_SEARCHES:
                    searches += 1
                    results = search(str(arguments["query"]))
                    for result in results:
                        shown = pages.get(result["url"])
                        pages[result["url"]] = f"{shown}\n...\n{result['text']}" if shown else result["text"]
                    answer = json.dumps(results, ensure_ascii=False)
                else:
                    answer = "No searches left. Call submit_finding with what you have."
            else:
                answer = f"There is no tool called {name}. Use web_search or submit_finding."
            messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": answer})
    raise ValueError("The model never submitted a finding.")


def _words(text: str) -> str:
    """Only the words, so line breaks, footnotes, markup and dash styles do not matter."""
    text = _FOOTNOTE_RE.sub(" ", _LINK_RE.sub(r"\1", text)).replace("_", " ").lower()
    return " ".join(re.findall(r"\w+", text))


def _proven_text(quote: str, page: str) -> str:
    """The quote without any short fragments, or "" unless all of it is on the page.

    The model sometimes joins passages with "..." or copies a heading on its own line.
    """
    # "..." on the page marks text we were not given, so a quote may not run across it.
    quote = _LINK_RE.sub(r"\1", quote)  # A link's target is not matched below, so it must not be shown.
    page_words = f" {_words(_GAP_RE.sub(' passagebreak ', page))} "
    parts = [part.strip() for part in re.split(rf"{_GAP_RE.pattern}|\n", quote) if _words(part)]
    if not all(f" {_words(part)} " in page_words for part in parts):
        return ""
    return "\u2026 ".join(part for part in parts if len(_words(part).split()) >= MIN_QUOTE_WORDS)


def names_organization(text: str, organization: str) -> bool:
    """True if the text mentions the organization, ignoring "The" and endings like "Inc."."""
    name = _ORG_EXTRAS_RE.sub("", _words(organization))
    return bool(name) and f" {name} " in f" {_words(text)} "


def _is_own_site(url: str, organization: str) -> bool:
    name = _ORG_EXTRAS_RE.sub("", _words(organization)).replace(" ", "")
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    return bool(name) and host.split(".")[0].replace("-", "") == name


def _same_page_key(url: str) -> str:
    parts = urlsplit(unquote(url.strip()))
    return (parts.hostname or "").removeprefix("www.") + parts.path.rstrip("/")


def check_receipts(
    receipts: list[Any],
    pages: dict[str, str],
    filing_urls: set[str],
    organization: str,
) -> list[Receipt]:
    """Keep official filings, and web pages whose quote is real and names the organization."""
    opened = {_same_page_key(url): url for url in pages}
    kept: list[Receipt] = []
    for item in receipts:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or "Source")
        if url in filing_urls:
            kept.append(
                Receipt(
                    title=title,
                    source_type="filing",
                    url=url,
                    date=str(item.get("date") or ""),
                    detail=str(item.get("detail") or ""),
                )
            )
            continue

        page_url = opened.get(_same_page_key(url))
        if page_url is None or is_banned_domain(page_url):
            continue
        quote = _proven_text(str(item.get("quote") or ""), pages[page_url])
        if not quote:
            continue
        if not (names_organization(quote, organization) or _is_own_site(page_url, organization)):
            continue
        year = _YEAR_RE.search(quote)
        kept.append(
            Receipt(
                title=title,
                source_type="web",
                url=page_url,
                date=year.group(0) if year else f"viewed {datetime.date.today().year}",
                detail=quote[:MAX_DETAIL_CHARS],
            )
        )
    return kept


def unsupported_years(text: str, evidence: str) -> list[str]:
    """Years stated in the text that the evidence never mentions. This year is always fine."""
    known = set(_YEAR_RE.findall(evidence)) | {str(datetime.date.today().year)}
    return sorted(set(_YEAR_RE.findall(text)) - known)


def fix_dates(takeaway: str, evidence: str) -> str:
    """Cut out invented years, then date the takeaway by when we checked if no year is left.

    Only years that lift out cleanly, like "in 2017" or "(2017)", are cut. The caller must
    still reject any that remain.
    """
    for year in unsupported_years(takeaway, evidence):
        takeaway = re.sub(rf"\s*(?:\((?:in |since )?{year}\)|\b(?:in|since) {year}\b)", "", takeaway)
    if not takeaway or _YEAR_RE.search(takeaway):
        return takeaway
    return f"{takeaway.rstrip(' .')} (as of {datetime.date.today().year})."


def _amounts(text: str) -> list[tuple[str, float, float]]:
    """Each sum of money in the text: as written, its value, and the size of its last given digit."""
    found = []
    for match in _MONEY_RE.finditer(text):
        written = match.group(0)
        digits = (match["symbol_number"] or match["number"]).rstrip(",").replace(",", "")
        scale = _SCALES[(match["symbol_scale"] or match["letter"] or match["scale"] or match["plain_letter"] or "").lower()]
        whole, _, decimals = digits.partition(".")
        step = 10.0 ** -len(decimals) if decimals else 10.0 ** (len(whole) - len(whole.rstrip("0")))
        found.append((written.strip(" ,"), float(digits) * scale, step * scale))
    return found


def unsupported_amounts(text: str, proven: list[float]) -> list[str]:
    """Sums of money in the text that match none of the proven ones, allowing for rounding.

    "$8.4M" matches 8,410,000. Rounding may never move a sum by more than 5%.
    """
    return [
        written
        for written, value, step in _amounts(text)
        if not any(value == p or (abs(value - p) < step and abs(value - p) <= 0.05 * p) for p in proven)
    ]


def quoted_amounts(text: str) -> list[float]:
    return [value for _, value, _ in _amounts(text)]
