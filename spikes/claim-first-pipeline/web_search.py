"""Web search through Exa, which returns the passages of each page that match the search."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

import llm

EXA_SEARCH_URL = "https://api.exa.ai/search"
RESULTS_PER_SEARCH = 5
MAX_CHARS_PER_PAGE = 1200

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


def search(query: str) -> list[dict[str, str]]:
    """Return `{title, url, text}` for the best pages, leaving out gossip and social sites."""
    api_key = os.environ.get("EXA_API_KEY", "").strip()
    if not api_key:
        raise SearchError("EXA_API_KEY is not set; live lookups need it to search the web.")
    payload: dict[str, Any] = {
        "query": query,
        "type": "lite",  # The cheapest and fastest kind.
        "numResults": RESULTS_PER_SEARCH,
        "excludeDomains": sorted(BANNED_DOMAINS),
        "contents": {"highlights": {"maxCharacters": MAX_CHARS_PER_PAGE}},
    }
    try:
        raw = llm.post_json_with_retry(
            EXA_SEARCH_URL,
            payload,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=8.0,
            label="Exa search",
            wait_for_quota=False,
        )
    except (RuntimeError, OSError) as exc:
        raise SearchError(str(exc)) from exc

    results = []
    for item in raw.get("results") or []:
        url = str(item.get("url") or "")
        text = "\n\n...\n\n".join(item.get("highlights") or [])
        if url.startswith("https://") and text and not is_banned_domain(url):
            results.append({"title": str(item.get("title") or ""), "url": url, "text": text})
    return results
