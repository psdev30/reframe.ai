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
                "badge": {
                    "type": ["string", "null"],
                    "description": "2 to 4 words. If the tie is over or is a dispute, it must say so. null only at level 0.",
                },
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
            "required": ["level", "organization", "badge", "takeaway", "tie_category", "gate2_relevant", "identity_resolved", "receipts"],
        },
    },
}

_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:[^()]|\([^()]*\))*\)")
_FOOTNOTE_RE = re.compile(r"\\?\[(?:\d+|[a-z])\\?\]")
_ORG_EXTRAS_RE = re.compile(r"^the | (?:inc|llc|ltd|corp|co)$")
_GAP_RE = re.compile(r"\u2026|\.{3}")
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")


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


def clean_badge(badge: Any) -> str | None:
    """The badge as text, or None if the model gave none."""
    text = " ".join(badge.split()) if isinstance(badge, str) else ""
    filler = text.strip(" .\"'-\u200b").lower() in ("", "null", "none", "n/a", "unknown", "no badge")
    return None if filler else text


def _with_badge(ask: Ask, messages: list[dict[str, Any]], unanswered: list[dict[str, Any]], finding: dict[str, Any]) -> dict[str, Any]:
    """Ask once more if a finding has no badge, or one too long to show.

    Only the badge is taken from the second answer, unless the model withdraws the finding. We do
    not write a badge ourselves: "Acme tie" would be false for someone who sued Acme.
    """
    if str(finding["level"]) == "0" or 1 <= len((clean_badge(finding.get("badge")) or "").split()) <= 4:
        return finding
    request = (
        "This finding needs a badge of 2 to 4 words. People see it before the takeaway, so it must be true on its own: "
        "if the tie is over or is a dispute, say so. Call submit_finding again with the same finding and the badge."
    )
    if unanswered:
        messages += [{"role": "tool", "tool_call_id": call.get("id"), "content": request} for call in unanswered]
    else:
        messages.append({"role": "user", "content": request})
    try:
        message = ask(messages, [FINDING_TOOL])
        answers = [call["function"].get("arguments") for call in message.get("tool_calls") or []]
        found = [_read_arguments(answer) for answer in [*answers, message.get("content")]]
    except Exception:  # noqa: BLE001 - whatever went wrong, the first finding is already in hand.
        return finding
    second = next((answer for answer in found if "badge" in answer or "level" in answer), {})
    level = str(second.get("level", finding["level"]))
    if level == "0":
        return second
    # A badge for another tie, or for a single event (level 1), would be wrong above this takeaway.
    name, other = str(finding.get("organization") or ""), str(second.get("organization") or "")
    same_tie = not other or names_organization(other, name) or names_organization(name, other)
    if not same_tie or (level == "1" and str(finding["level"]) != "1"):
        return finding
    return {**finding, "badge": second.get("badge") or finding.get("badge")}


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
                return _with_badge(ask, messages, [], finding), pages
            messages.append({"role": "user", "content": "Search first, then answer by calling submit_finding."})
            continue

        messages[-1]["tool_calls"] = calls
        for index, call in enumerate(calls):
            name = str(call["function"].get("name") or "")
            arguments = _read_arguments(call["function"].get("arguments"))
            if "level" in arguments:
                if searches:
                    return _with_badge(ask, messages, calls[index:], arguments), pages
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
    """Years stated in the text that the evidence never mentions, apart from our own note at the end."""
    text = re.sub(rf"\(checked in {datetime.date.today().year}\)\.?$", "", text)
    return sorted(set(_YEAR_RE.findall(text)) - set(_YEAR_RE.findall(evidence)))


# Cutting "in 2017" after one of these would break the sentence: "in 2012 and in 2017".
_NEEDS_A_YEAR = ("and", "or", "but", "not", "until", "from", "to", "by", "early", "late", "later",
                 "only", "than", "then", "again", "back", "earlier", "never", "except")
# The same goes for cutting "in 2010" before one of these: "in 2010 and 2012", "in 2010 – present".
_RANGE_FOLLOWS = r"(?!\s(?:[-–—]|(?:and|or|to|until)\s(?:\w+\s)?\d{4}))"


def _cut_year(text: str, year: str) -> str:
    """The text without an invented year, where that leaves a whole sentence."""
    if year == str(datetime.date.today().year):
        # Only for this year: "as of 2019" says that a fact is old, so that must not be lost.
        text = re.sub(rf"^As of {year}, (\w)", lambda m: m[1].upper(), text)
        text = re.sub(rf"\b(and|but), as of {year},", r"\1", text)
        text = re.sub(rf"\s*\(as of {year}\)|,? as of {year}(?=,|\.?$)", "", text)
    text = re.sub(rf"\s*\((?:in |since )?{year}\)", "", text)
    before = "".join(rf"(?<!\b{word})" for word in _NEEDS_A_YEAR)
    return re.sub(rf"{before},?\s(?:in|since) {year}(?=[.,;\s]|$){_RANGE_FOLLOWS}", "", text)


def fix_dates(takeaway: str, evidence: str) -> str:
    """Cut out years the evidence does not give, then say when we checked if no year is left.

    The caller must still reject any invented year that remains. We write "checked in" and not
    "as of", which would make a tie that ended years ago look current.
    """
    for year in unsupported_years(takeaway, evidence):
        takeaway = _cut_year(takeaway, year)
    if not takeaway or _YEAR_RE.search(takeaway):
        return takeaway
    return f"{takeaway.rstrip(' .')} (checked in {datetime.date.today().year})."
