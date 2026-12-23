"""Web search through Exa, which returns the passages of each page that match the search."""

from __future__ import annotations

import os
from typing import Any

import llm
from validator import BANNED_DOMAINS, is_banned_domain

EXA_SEARCH_URL = "https://api.exa.ai/search"
RESULTS_PER_SEARCH = 5
MAX_CHARS_PER_PAGE = 1200


class SearchError(Exception):
    """The search service failed. Trying another model would not help."""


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
            headers={"x-api-key": api_key},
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
