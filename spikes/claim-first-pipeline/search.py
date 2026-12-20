"""Pluggable web search adapter for Reframe Stage 2.

Decouples web retrieval from Gemini's $14/1K built-in Search Grounding fee so
Stage 2 runs on the strict $0 Free Tier right now and stays swappable later.

Providers:
- `free` (default, $0, zero keys, zero CAPTCHAs): Google News RSS + Wikipedia
  Search API run in parallel. (DuckDuckGo HTML/Lite is intentionally avoided
  because it serves CAPTCHAs on cloud VM IPs.)
- `serper`: Google SERP JSON via Serper.dev (`SERPER_API_KEY`; 2,500 free,
  then $0.30-$1.00 / 1K).
- `perplexity`: Perplexity Search API Fast mode (`PERPLEXITY_API_KEY`;
  $1.00 / 1K).
- `exa`: Exa Search API (`EXA_API_KEY`; $4.00 / 1K Lite).
- `none`: Skip web search entirely.

Every result is filtered through `validator.is_banned_domain` BEFORE it can
reach an LLM synthesizer or citation allowlist.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

from schemas import Stage1TriageOutput
from validator import is_banned_domain

SearchProvider = Literal["free", "serper", "perplexity", "exa", "none"]

USER_AGENT = "ReframeSpike/0.1 (contact@reframe.ai)"
CACHE_DIR = Path(__file__).resolve().parent / ".cache"
SEARCH_CACHE_TTL_SEC = 7 * 24 * 3600
SEARCH_TIMEOUT_SEC = 4.0

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _cache_read(path: Path, ttl_sec: float = SEARCH_CACHE_TTL_SEC) -> Any | None:
    if not path.exists():
        return None
    if (time.time() - path.stat().st_mtime) > ttl_sec:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _cache_write(path: Path, payload: Any) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _strip_html(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_HTML_TAG_RE.sub(" ", raw or ""))).strip()


def _http_get_bytes(url: str, timeout: float = SEARCH_TIMEOUT_SEC) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_post_json(
    url: str,
    body: dict[str, Any],
    headers: dict[str, str],
    timeout: float = SEARCH_TIMEOUT_SEC,
) -> Any:
    data = json.dumps(body).encode("utf-8")
    merged_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
        **headers,
    }
    req = urllib.request.Request(url, data=data, headers=merged_headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def build_search_queries(triage: Stage1TriageOutput) -> tuple[str, str]:
    """Build privacy-safe (news_query, bio_query) from Stage 1 output only.

    Never sees raw Instagram Closed Caption transcripts.
    """
    subject = (triage.display_name or triage.handle).strip()
    if subject.lower() == triage.handle.lower():
        quoted_subject = f'"{subject}"'
    else:
        quoted_subject = f'"{subject}"'

    entities = [e.strip() for e in triage.mentioned_entities if e.strip()][:2]
    entity_hint = " ".join(entities)

    domain_news_terms = {
        "health_pharma": "sponsor OR pharma OR funding OR payments OR advisory",
        "politics_policy": "rally OR campaign OR employer OR host OR lobbying OR PAC OR donor",
        "finance_crypto": "founder OR sponsor OR investor OR partnership OR SEC",
        "product_promo": "founder OR co-founder OR sponsor OR owner OR deal",
        "corporate_tech": "owner OR parent OR employer OR investor OR founder",
        "sports_entertainment": "agency OR sponsor OR rally OR network",
        "general_claim": "sponsor OR affiliation OR founder OR employer",
        "none": "bio OR affiliation OR employer",
    }
    terms = domain_news_terms.get(triage.domain, domain_news_terms["general_claim"])
    if entity_hint:
        news_query = f"{quoted_subject} {entity_hint} ({terms})"
        bio_query = f"{subject} {entity_hint}"
    else:
        news_query = f"{quoted_subject} ({terms})"
        bio_query = f"{subject} {triage.handle}".strip()
    return news_query, bio_query


def parse_google_news_rss(
    xml_bytes: bytes,
    max_results: int = 6,
) -> tuple[list[dict[str, str]], int]:
    """Parse Google News RSS XML, filtering gossip publishers before returning.

    Returns `(clean_results, filtered_gossip_count)`.
    """
    root = ET.fromstring(xml_bytes)
    results: list[dict[str, str]] = []
    filtered_gossip = 0

    for item in root.findall(".//item"):
        title = _strip_html(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        desc = _strip_html(item.findtext("description") or "")
        source_el = item.find("source")
        publisher = (source_el.text or "").strip() if source_el is not None else ""
        source_url = (source_el.attrib.get("url") or "").strip() if source_el is not None else ""

        # Check publisher domain first because RSS <link> is a news.google.com redirect.
        check_url = source_url or link
        if not link.startswith("https://") or is_banned_domain(check_url):
            if check_url and is_banned_domain(check_url):
                filtered_gossip += 1
            continue

        # Trim redundant trailing " - Publisher" from Google News titles if present.
        if publisher and title.endswith(f" - {publisher}"):
            title = title[: -(len(publisher) + 3)].strip()

        results.append(
            {
                "title": title,
                "url": link,
                "publisher": publisher or source_url,
                "date": pub_date,
                "snippet": desc[:260] or title,
                "source": "google_news_rss",
            }
        )
        if len(results) >= max_results:
            break

    return results, filtered_gossip


def _fetch_google_news_rss(news_query: str) -> tuple[list[dict[str, str]], int, str | None]:
    url = (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(news_query)
        + "&hl=en-US&gl=US&ceid=US:en"
    )
    try:
        xml_bytes = _http_get_bytes(url, timeout=SEARCH_TIMEOUT_SEC)
        results, filtered = parse_google_news_rss(xml_bytes, max_results=6)
        return results, filtered, None
    except Exception as exc:
        return [], 0, str(exc)[:180]


def _fetch_wikipedia_search(bio_query: str) -> tuple[list[dict[str, str]], str | None]:
    url = (
        "https://en.wikipedia.org/w/api.php?action=query&list=search"
        "&srsearch=" + urllib.parse.quote(bio_query) + "&format=json&srlimit=3"
    )
    try:
        raw = _http_get_bytes(url, timeout=SEARCH_TIMEOUT_SEC)
        payload = json.loads(raw.decode("utf-8"))
        hits = (payload.get("query") or {}).get("search") or []
        results: list[dict[str, str]] = []
        for hit in hits:
            title = str(hit.get("title") or "").strip()
            if not title:
                continue
            page_url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
            results.append(
                {
                    "title": title,
                    "url": page_url,
                    "publisher": "Wikipedia",
                    "date": str(hit.get("timestamp") or "")[:10],
                    "snippet": _strip_html(str(hit.get("snippet") or ""))[:260],
                    "source": "wikipedia_search",
                }
            )
        return results, None
    except Exception as exc:
        return [], str(exc)[:180]


def _search_free(news_query: str, bio_query: str) -> dict[str, Any]:
    with ThreadPoolExecutor(max_workers=2) as pool:
        gn_fut = pool.submit(_fetch_google_news_rss, news_query)
        wp_fut = pool.submit(_fetch_wikipedia_search, bio_query)
        gn_results, filtered_gossip, gn_err = gn_fut.result()
        wp_results, wp_err = wp_fut.result()

    combined = gn_results + wp_results
    errors = [e for e in (gn_err, wp_err) if e]
    if combined:
        status = "hit"
    elif errors and len(errors) == 2:
        status = "error"
    else:
        status = "miss"
    out: dict[str, Any] = {
        "status": status,
        "provider": "free",
        "filtered_gossip_count": filtered_gossip,
        "results": combined,
    }
    if errors:
        out["error"] = "; ".join(errors)
    return out


def _search_serper(news_query: str) -> dict[str, Any]:
    api_key = os.environ.get("SERPER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("SERPER_API_KEY is not set; required for search provider='serper'.")
    res = _http_post_json(
        "https://google.serper.dev/search",
        {"q": news_query, "num": 10},
        headers={"X-API-KEY": api_key},
        timeout=SEARCH_TIMEOUT_SEC,
    )
    results: list[dict[str, str]] = []
    filtered_gossip = 0

    kg = res.get("knowledgeGraph") or {}
    if isinstance(kg, dict) and kg.get("title"):
        kg_url = str(kg.get("website") or kg.get("descriptionLink") or "").strip()
        if kg_url.startswith("https://") and not is_banned_domain(kg_url):
            results.append(
                {
                    "title": str(kg.get("title")),
                    "url": kg_url,
                    "publisher": str(kg.get("descriptionSource") or "Knowledge Graph"),
                    "date": "",
                    "snippet": str(kg.get("description") or kg.get("type") or "")[:260],
                    "source": "serper_kg",
                }
            )

    for item in res.get("organic") or []:
        link = str(item.get("link") or "").strip()
        if not link.startswith("https://") or is_banned_domain(link):
            if link and is_banned_domain(link):
                filtered_gossip += 1
            continue
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": link,
                "publisher": urllib.parse.urlparse(link).hostname or "",
                "date": str(item.get("date") or ""),
                "snippet": str(item.get("snippet") or "")[:260],
                "source": "serper",
            }
        )

    return {
        "status": "hit" if results else "miss",
        "provider": "serper",
        "filtered_gossip_count": filtered_gossip,
        "results": results[:10],
    }


def _search_perplexity(news_query: str) -> dict[str, Any]:
    api_key = os.environ.get("PERPLEXITY_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("PERPLEXITY_API_KEY is not set; required for search provider='perplexity'.")
    res = _http_post_json(
        "https://api.perplexity.ai/search",
        {"query": news_query, "max_results": 8, "search_type": "fast"},
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=SEARCH_TIMEOUT_SEC,
    )
    results: list[dict[str, str]] = []
    filtered_gossip = 0
    for item in res.get("results") or []:
        link = str(item.get("url") or "").strip()
        if not link.startswith("https://") or is_banned_domain(link):
            if link and is_banned_domain(link):
                filtered_gossip += 1
            continue
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": link,
                "publisher": urllib.parse.urlparse(link).hostname or "",
                "date": str(item.get("date") or ""),
                "snippet": str(item.get("snippet") or "")[:260],
                "source": "perplexity",
            }
        )
    return {
        "status": "hit" if results else "miss",
        "provider": "perplexity",
        "filtered_gossip_count": filtered_gossip,
        "results": results[:8],
    }


def _search_exa(news_query: str) -> dict[str, Any]:
    api_key = os.environ.get("EXA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("EXA_API_KEY is not set; required for search provider='exa'.")
    res = _http_post_json(
        "https://api.exa.ai/search",
        {"query": news_query, "numResults": 8, "type": "fast", "contents": {"highlights": True}},
        headers={"x-api-key": api_key},
        timeout=SEARCH_TIMEOUT_SEC,
    )
    results: list[dict[str, str]] = []
    filtered_gossip = 0
    for item in res.get("results") or []:
        link = str(item.get("url") or "").strip()
        if not link.startswith("https://") or is_banned_domain(link):
            if link and is_banned_domain(link):
                filtered_gossip += 1
            continue
        highlights = item.get("highlights") or []
        snippet = " ".join(str(h) for h in highlights[:2]).strip() if highlights else str(item.get("text") or "")
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": link,
                "publisher": urllib.parse.urlparse(link).hostname or "",
                "date": str(item.get("publishedDate") or "")[:10],
                "snippet": snippet[:260],
                "source": "exa",
            }
        )
    return {
        "status": "hit" if results else "miss",
        "provider": "exa",
        "filtered_gossip_count": filtered_gossip,
        "results": results[:8],
    }


def search_web(
    triage: Stage1TriageOutput,
    provider: SearchProvider = "free",
    use_cache: bool = True,
) -> dict[str, Any]:
    """Run pluggable web search scoped to Stage 1's privacy-safe triage payload."""
    t0 = time.perf_counter()
    if provider == "none":
        return {
            "status": "skipped",
            "provider": "none",
            "elapsed_ms": 0.0,
            "filtered_gossip_count": 0,
            "results": [],
        }

    news_query, bio_query = build_search_queries(triage)
    digest = hashlib.sha1(f"{provider}|{news_query}|{bio_query}".encode("utf-8")).hexdigest()[:12]
    cache_path = CACHE_DIR / f"search_{provider}_{digest}.json"
    if use_cache:
        cached = _cache_read(cache_path, SEARCH_CACHE_TTL_SEC)
        if isinstance(cached, dict):
            cached["cache_hit"] = True
            cached["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            return cached

    try:
        if provider == "free":
            payload = _search_free(news_query, bio_query)
        elif provider == "serper":
            payload = _search_serper(news_query)
        elif provider == "perplexity":
            payload = _search_perplexity(news_query)
        elif provider == "exa":
            payload = _search_exa(news_query)
        else:
            raise ValueError(f"Unknown search provider: {provider}")
    except Exception as exc:
        return {
            "status": "error",
            "provider": provider,
            "error": str(exc)[:200],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "filtered_gossip_count": 0,
            "results": [],
        }

    payload["cache_hit"] = False
    payload["queries"] = {"news": news_query, "bio": bio_query}
    payload["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    if use_cache and payload.get("status") in {"hit", "miss"}:
        _cache_write(cache_path, payload)
    return payload
