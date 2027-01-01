"""Web search through Exa, which returns the passages of each page that match the search."""

from __future__ import annotations

import os
from urllib.parse import urlparse

from exa_py import Exa

import monitoring
import sandbox

RESULTS_PER_SEARCH = 5
MAX_CHARS_PER_PAGE = 1200
SEARCH_TIMEOUT_SEC = 8.0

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


class SearchError(Exception):
    """The search service failed. Trying another model would not help."""


def is_banned_domain(url: str) -> bool:
    """True if a URL belongs to a gossip or social-media domain we never cite."""
    if url.startswith("in-post://"):
        return False
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if not host:
        return True
    return any(host == d or host.endswith("." + d) for d in BANNED_DOMAINS)


@monitoring.traced("generation", "web search", model="exa-search-lite", provider="exa",
                   takes=lambda given: given["query"], gives=lambda results: results)
def search(query: str) -> list[dict[str, str]]:
    """Return `{title, url, text}` for the best pages, leaving out gossip and social sites."""
    api_key = os.environ.get("EXA_API_KEY", "").strip()
    if not api_key:
        raise SearchError("EXA_API_KEY is not set; live lookups need it to search the web.")
    sandbox.take_search()
    try:
        reply = Exa(api_key=api_key).search(
            query,
            type="lite",  # The cheapest and fastest kind.
            num_results=RESULTS_PER_SEARCH,
            exclude_domains=sorted(BANNED_DOMAINS),
            contents={"highlights": {"max_characters": MAX_CHARS_PER_PAGE}},
            timeout=SEARCH_TIMEOUT_SEC,
        )
        found = reply.results
    except Exception as exc:  # The SDK documents ValueError, but also lets others through.
        raise SearchError(str(exc)) from exc
    # Exa's own estimate at its list price. It does not take off the free amount each month.
    monitoring.cost(getattr(getattr(reply, "cost_dollars", None), "total", None))

    results = []
    for item in found:
        url = item.url or ""
        text = "\n\n...\n\n".join(item.highlights or [])
        if url.startswith("https://") and text and not is_banned_domain(url):
            results.append({"title": item.title or "", "url": url, "text": text})
    return results
