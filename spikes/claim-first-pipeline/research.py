"""Stage 2 research: Groq decides what to search for, and we check what it cites.

Groq's built-in `browser_search` tool runs on Groq's servers. The model writes its own searches,
opens pages and answers, all within one request. It also invents links and dates, so a receipt
counts only if its quote names the organization and appears word for word on a page the model opened.
"""

from __future__ import annotations

import datetime
import json
import re
from typing import Any, get_args
from urllib.parse import unquote, urlsplit

from schemas import Receipt, TieCategory
from validator import is_banned_domain

MIN_QUOTE_WORDS = 5
MAX_DETAIL_CHARS = 240

# The model answers by calling this. Left to answer in text, it often called a made-up tool
# named "json" instead, which Groq rejects.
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

_LINE_NUMBER_RE = re.compile(r"^L\d+: ?", re.MULTILINE)
_LINK_RE = re.compile(r"【\d+†([^】†]*)(?:†[^】]*)?】")
_CITATION_RE = re.compile(r"【[^】]*】")
_FOOTNOTE_RE = re.compile(r"\\?\[(?:\d+|[a-z])\\?\]")
_ORG_EXTRAS_RE = re.compile(r"^the | (?:inc|llc|ltd|corp|co)$")
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")


def read_browser_reply(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Return the model's submitted answer and the text of each page it opened, by URL."""
    message = raw["choices"][0]["message"]
    if not message.get("executed_tools"):
        raise ValueError("The model answered without searching.")
    pages: dict[str, str] = {}
    for tool in message.get("executed_tools") or []:
        if tool.get("name") == "browser.search":
            continue  # A list of titles. The model has not read these pages.
        results = (tool.get("search_results") or {}).get("results") or []
        url = str(results[0].get("url") or "") if results else ""
        if url.startswith("https://"):
            pages[url] = pages.get(url, "") + "\n" + str(tool.get("output") or "")

    calls = message.get("tool_calls") or []
    answer = calls[0]["function"]["arguments"] if calls else message.get("content")
    text = _CITATION_RE.sub("", str(answer or ""))
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The model's answer contained no JSON object.")
    return json.loads(text[start : end + 1]), pages


def _words(text: str) -> str:
    """Only the words, so line breaks, footnotes, markup and dash styles do not matter."""
    text = _LINK_RE.sub(r"\1", _LINE_NUMBER_RE.sub("", text))
    text = _FOOTNOTE_RE.sub(" ", text).replace("_", " ").lower()
    return " ".join(re.findall(r"\w+", text))


def _proven_text(quote: str, page: str) -> str:
    """The quote without any short fragments, or "" unless all of it is on the page.

    The model sometimes joins passages with "..." or copies a heading on its own line.
    """
    page_words = f" {_words(page)} "
    parts = [part.strip() for part in re.split(r"\u2026|\.{3}|\n", quote) if _words(part)]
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
                    source_type=str(item.get("source_type") or "filing"),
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
