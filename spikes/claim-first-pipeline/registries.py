"""Parallel free official registry lookups for Reframe Stage 2.

All 6 endpoints are $0-spend public sources verified live on 2026-12-20:
1. Wikidata SPARQL (`P2003` exact IG handle) + Wikipedia REST summary
2. NPPES NPI Registry (strict unique-match disambiguation)
3. CMS Open Payments (2025 + 2024 DKAN datastore, keyed by verified NPI)
4. U.S. Senate LDA (`lda.gov`, keyed by verified org/brand entity)
5. OpenFEC Schedule A (strictly gated on verified full name + state/employer)
6. DOJ FARA Active Registrants (cached locally for <5 ms normalized lookup)
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from schemas import Stage1TriageOutput

USER_AGENT = "ReframeSpike/0.1 (contact@reframe.ai)"
CACHE_DIR = Path(__file__).resolve().parent / ".cache"
FARA_CACHE_FILE = CACHE_DIR / "fara_active.json"
FARA_TTL_SEC = 7 * 24 * 3600
CREATOR_CACHE_TTL_SEC = 7 * 24 * 3600
SOURCE_TIMEOUT_SEC = 3.5

CMS_DATASETS: list[tuple[str, str]] = [
    ("2025", "fb0b1734-1410-429d-92f6-3f4b35218e5e"),
    ("2024", "e6b17c6a-2534-4207-a4a1-6746a14911ff"),
]

_ORG_STOP_WORDS = {
    "the",
    "inc",
    "incorporated",
    "llc",
    "ltd",
    "corp",
    "corporation",
    "company",
    "co",
    "group",
    "foundation",
    "institute",
    "association",
    "partners",
    "holdings",
    "us",
    "of",
    "and",
    "for",
    "american",
}

_PHYSICIAN_HINT_RE = re.compile(r"\b(dr\.?|m\.?d\.?|d\.?o\.?|physician|doctor|surgeon)\b", re.IGNORECASE)

_STATE_ABBR: dict[str, str] = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
    "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}


def _http_get_json(url: str, timeout: float = SOURCE_TIMEOUT_SEC) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_post_json(url: str, body: dict[str, Any], timeout: float = SOURCE_TIMEOUT_SEC) -> Any:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _normalize_org_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def _significant_org_tokens(name: str) -> set[str]:
    return {t for t in _normalize_org_name(name).split() if len(t) >= 3 and t not in _ORG_STOP_WORDS}


def _cache_read(path: Path, ttl_sec: float) -> Any | None:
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


def _extract_state_abbr(text: str) -> str | None:
    low = text.lower()
    for state_name, abbr in _STATE_ABBR.items():
        if re.search(rf"\b{re.escape(state_name)}\b", low):
            return abbr
    return None


def _split_person_name(full_name: str) -> tuple[str, str] | None:
    cleaned = re.sub(r"\b(dr\.?|m\.?d\.?|d\.?o\.?|ph\.?d\.?|jr\.?|sr\.?|iii|ii)\b", "", full_name, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^A-Za-z\s'\-]", " ", cleaned)
    parts = [p for p in cleaned.split() if len(p) >= 2]
    if len(parts) < 2:
        return None
    return parts[0], parts[-1]


def fetch_wikidata(handle: str, use_cache: bool = True) -> dict[str, Any]:
    """Query Wikidata P2003 (exact Instagram handle) + Wikipedia REST summary."""
    t0 = time.perf_counter()
    clean_handle = handle.strip().lstrip("@")
    variants: list[str] = []
    for cand in (clean_handle, clean_handle.lower(), clean_handle.upper()):
        if cand and re.fullmatch(r"[A-Za-z0-9._]+", cand) and cand not in variants:
            variants.append(cand)
    if not variants:
        return {"status": "skipped", "elapsed_ms": 0.0, "data": None}

    safe_handle = re.sub(r"[^a-zA-Z0-9._-]+", "_", clean_handle.lower())
    wd_cache = CACHE_DIR / f"wd_{safe_handle}.json"
    if use_cache:
        cached = _cache_read(wd_cache, CREATOR_CACHE_TTL_SEC)
        if isinstance(cached, dict) and cached.get("status") in {"hit", "miss"}:
            out = dict(cached)
            out["cached"] = True
            out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            return out

    values_clause = " ".join(f'"{v}"' for v in variants)
    sparql = f"""
SELECT DISTINCT ?item ?itemLabel ?desc ?wp
       ?employerLabel ?partyLabel ?ownerLabel ?affiliationLabel
       ?residenceLabel ?occupationLabel ?foundedOrgLabel ?instanceLabel
WHERE {{
  VALUES ?h {{ {values_clause} }}
  ?item wdt:P2003 ?h .
  OPTIONAL {{
    ?wp schema:about ?item ;
        schema:isPartOf <https://en.wikipedia.org/> .
  }}
  OPTIONAL {{ ?item wdt:P108 ?employer . }}
  OPTIONAL {{ ?item wdt:P102 ?party . }}
  OPTIONAL {{ ?item wdt:P127 ?owner . }}
  OPTIONAL {{ ?item wdt:P463 ?affiliation . }}
  OPTIONAL {{ ?item wdt:P551 ?residence . }}
  OPTIONAL {{ ?item wdt:P106 ?occupation . }}
  OPTIONAL {{ ?item wdt:P31 ?instance . }}
  OPTIONAL {{ ?foundedOrg wdt:P112 ?item . }}
  SERVICE wikibase:label {{
    bd:serviceParam wikibase:language "en".
    ?item rdfs:label ?itemLabel .
    ?item schema:description ?desc .
    ?employer rdfs:label ?employerLabel .
    ?party rdfs:label ?partyLabel .
    ?owner rdfs:label ?ownerLabel .
    ?affiliation rdfs:label ?affiliationLabel .
    ?residence rdfs:label ?residenceLabel .
    ?occupation rdfs:label ?occupationLabel .
    ?instance rdfs:label ?instanceLabel .
    ?foundedOrg rdfs:label ?foundedOrgLabel .
  }}
}} LIMIT 40
""".strip()
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(sparql)
    try:
        res = _http_get_json(url, timeout=6.0)
        bindings = res.get("results", {}).get("bindings", [])
        if not bindings:
            miss_res = {
                "status": "miss",
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "data": None,
            }
            if use_cache:
                _cache_write(wd_cache, miss_res)
            return miss_res

        def _collect(key: str) -> list[str]:
            seen: list[str] = []
            for b in bindings:
                val = b.get(key, {}).get("value", "").strip()
                if val and not re.fullmatch(r"Q\d+", val) and val not in seen:
                    seen.append(val)
            return seen

        first = bindings[0]
        item_uri = first.get("item", {}).get("value", "")
        wp_url = first.get("wp", {}).get("value", "")
        wiki_extract = ""
        if wp_url and "/wiki/" in wp_url:
            title = wp_url.split("/wiki/", 1)[1]
            try:
                wp_summary = _http_get_json(
                    f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}",
                    timeout=2.5,
                )
                wiki_extract = wp_summary.get("extract", "")[:400]
            except Exception:
                wiki_extract = ""

        data = {
            "qid": item_uri.rsplit("/", 1)[-1] if item_uri else "",
            "wikidata_url": item_uri.replace("http://", "https://") if item_uri else "",
            "wikipedia_url": wp_url,
            "wikipedia_extract": wiki_extract,
            "label": first.get("itemLabel", {}).get("value", ""),
            "description": first.get("desc", {}).get("value", ""),
            "employers": _collect("employerLabel"),
            "parties": _collect("partyLabel"),
            "owners": _collect("ownerLabel"),
            "affiliations": _collect("affiliationLabel"),
            "residences": _collect("residenceLabel"),
            "occupations": _collect("occupationLabel"),
            "founded_orgs": _collect("foundedOrgLabel"),
            "instances": _collect("instanceLabel"),
        }
        hit_res = {
            "status": "hit",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": data,
        }
        if use_cache:
            _cache_write(wd_cache, hit_res)
        return hit_res
    except Exception as exc:
        return {
            "status": "error",
            "error": str(exc)[:180],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": None,
        }


def select_unique_npi(
    results: list[dict[str, Any]],
    state_hint: str | None = None,
    specialty_hint: str | None = None,
) -> tuple[str | None, str]:
    """Strict disambiguation helper: return NPI only if uniquely resolved."""
    if not results:
        return None, "miss"
    if len(results) == 1:
        return str(results[0].get("number", "")), "hit"

    filtered = results
    if state_hint:
        state_up = state_hint.upper()
        state_matches = [
            r
            for r in filtered
            if any(
                (a.get("state") or "").upper() == state_up
                for a in r.get("addresses", [])
            )
        ]
        if state_matches:
            filtered = state_matches
    if len(filtered) > 1 and specialty_hint:
        spec_low = specialty_hint.lower()
        spec_matches = [
            r
            for r in filtered
            if any(
                spec_low in (t.get("desc") or "").lower()
                for t in r.get("taxonomies", [])
            )
        ]
        if spec_matches:
            filtered = spec_matches

    if len(filtered) == 1:
        return str(filtered[0].get("number", "")), "hit"
    return None, "ambiguous_skipped"


def fetch_npi_and_cms(
    person_name: str,
    state_hint: str | None = None,
    specialty_hint: str | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Resolve physician via NPPES NPI (unique match only), then query CMS Open Payments."""
    t0 = time.perf_counter()
    split = _split_person_name(person_name)
    if not split:
        return {"status": "skipped", "elapsed_ms": 0.0, "data": None}
    first_name, last_name = split
    params = urllib.parse.urlencode(
        {
            "version": "2.1",
            "first_name": first_name,
            "last_name": last_name,
            "enumeration_type": "NPI-1",
            "limit": "10",
        }
    )
    npi_url = f"https://npiregistry.cms.hhs.gov/api/?{params}"
    try:
        npi_res = _http_get_json(npi_url, timeout=SOURCE_TIMEOUT_SEC)
        results = npi_res.get("results", []) or []
        npi, npi_status = select_unique_npi(results, state_hint=state_hint, specialty_hint=specialty_hint)
        if npi_status != "hit" or not npi:
            return {
                "status": npi_status,
                "candidate_count": len(results),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "data": None,
            }

        # Query CMS Open Payments 2025 + 2024 DKAN datasets by unique NPI.
        cms_cache = CACHE_DIR / f"cms_{npi}.json"
        cached = _cache_read(cms_cache, CREATOR_CACHE_TTL_SEC) if use_cache else None
        if cached is not None:
            return {
                "status": "hit" if cached.get("total_usd", 0) > 0 else "miss",
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "data": cached,
                "cached": True,
            }

        total_usd = 0.0
        by_manufacturer: dict[str, float] = {}
        natures: set[str] = set()
        years_hit: list[str] = []
        row_count = 0

        for year, dataset_id in CMS_DATASETS:
            cms_url = f"https://openpaymentsdata.cms.gov/api/1/datastore/query/{dataset_id}/0"
            body = {
                "conditions": [
                    {
                        "property": "covered_recipient_npi",
                        "value": npi,
                        "operator": "=",
                    }
                ],
                "limit": 100,
            }
            cms_res = _http_post_json(cms_url, body, timeout=SOURCE_TIMEOUT_SEC)
            rows = cms_res.get("results", []) or []
            if rows:
                years_hit.append(year)
                row_count += len(rows)
                for row in rows:
                    try:
                        amt = float(row.get("total_amount_of_payment_usdollars") or 0.0)
                    except (TypeError, ValueError):
                        amt = 0.0
                    total_usd += amt
                    mfg = str(
                        row.get("applicable_manufacturer_or_applicable_gpo_making_payment_name") or "Unknown"
                    ).strip()
                    by_manufacturer[mfg] = by_manufacturer.get(mfg, 0.0) + amt
                    nature = str(row.get("nature_of_payment_or_transfer_of_value") or "").strip()
                    if nature:
                        natures.add(nature)

        top_mfgs = sorted(by_manufacturer.items(), key=lambda kv: kv[1], reverse=True)[:3]
        payload = {
            "npi": npi,
            "npi_url": f"https://npiregistry.cms.hhs.gov/provider-view/{npi}",
            "cms_url": f"https://openpaymentsdata.cms.gov/search?keyword={npi}",
            "total_usd": round(total_usd, 2),
            "years": years_hit,
            "row_count": row_count,
            "top_manufacturers": [{"name": k, "usd": round(v, 2)} for k, v in top_mfgs],
            "natures": sorted(natures)[:4],
        }
        _cache_write(cms_cache, payload)
        return {
            "status": "hit" if row_count > 0 else "miss",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": payload,
        }
    except Exception as exc:
        return {
            "status": "error",
            "error": str(exc)[:180],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": None,
        }


_LDA_LEGAL_FILLER = {"the", "inc", "incorporated", "llc", "corp", "corporation", "ltd"}


def is_matching_lda_client(query_org: str, client_name: str) -> bool:
    """Reject Senate LDA substring collisions (e.g., 'Hispanic Heritage Foundation')."""
    def _core_tokens(raw: str) -> list[str]:
        norm = re.sub(r"[^a-z0-9]+", " ", (raw or "").lower()).strip()
        return [tok for tok in norm.split() if tok and tok not in _LDA_LEGAL_FILLER]

    q_tokens = _core_tokens(query_org)
    c_tokens = _core_tokens(client_name)
    if not q_tokens or not c_tokens:
        return False
    return q_tokens == c_tokens


_LDA_QUARTERS = {
    "first_quarter": "Q1",
    "second_quarter": "Q2",
    "third_quarter": "Q3",
    "fourth_quarter": "Q4",
}


def _lda_name(row: dict[str, Any], role: str) -> str:
    return (row.get(role) or {}).get("name") or ""


def _lda_topics(row: dict[str, Any]) -> list[str]:
    """The official topic areas ticked on a filing, without notes such as "(domestic/foreign)".

    The filing's free text is not used: its items run together, so part of a bill's name could be
    mistaken for something the org supports.
    """
    names = [str((a or {}).get("general_issue_code_display") or "") for a in row.get("lobbying_activities") or []]
    return list(dict.fromkeys(name for n in names if (name := re.sub(r"\s*\(.*\)$", "", n).strip())))


def pick_lda_spend_report(org: str, rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Latest quarterly report the org filed about its own lobbying, or None.

    Only a self-filed report states what the org spent. Outside firms' `income` is not
    added: it is already part of the org's own total, so summing filings double-counts.
    """
    own_reports = [
        r
        for r in rows
        if r.get("expenses") is not None
        and r.get("filing_period") in _LDA_QUARTERS
        and is_matching_lda_client(org, _lda_name(r, "client"))
        and is_matching_lda_client(org, _lda_name(r, "registrant"))
    ]
    if not own_reports:
        return None
    # Within a quarter the most recently posted filing wins, so amendments supersede.
    return max(
        own_reports,
        key=lambda r: (_LDA_QUARTERS[r["filing_period"]], str(r.get("dt_posted") or "")),
    )


def _is_acronym_of(short: str, full_name: str) -> bool:
    """True if `short` is built from the leading letters of every main word, in order.

    Allows several letters per word, e.g. PhRMA = PHarmaceutical Research Manufacturers America.
    """
    minor = {"of", "and", "the", "for", "in", "on"}
    words = [w for w in re.findall(r"[a-z0-9]+", full_name.lower()) if w not in minor]
    if len(words) < 2:
        return False

    def _fits(rest: str, idx: int) -> bool:
        if idx == len(words):
            return not rest
        return any(
            rest.startswith(words[idx][:n]) and _fits(rest[n:], idx + 1)
            for n in range(1, min(len(rest), len(words[idx])) + 1)
        )

    return _fits(re.sub(r"[^a-z0-9]", "", short.lower()), 0)


def resolve_lda_full_name(org: str, rows: list[dict[str, Any]]) -> str | None:
    """Full legal name behind a short name, from clients listed as "Full Name (SHORT)".

    Attributing a filing to the wrong org is worse than showing no amount, so this needs a
    true acronym, two different registrants agreeing, and no competing full name.
    """
    registrants: dict[str, set[str]] = {}
    for row in rows:
        m = re.fullmatch(r"\s*(.+?)\s*\(([^()]+)\)\s*", _lda_name(row, "client"))
        if m and is_matching_lda_client(org, m[2]) and _is_acronym_of(org, m[1]):
            registrants.setdefault(m[1].upper(), set()).add(_lda_name(row, "registrant").upper())
    if len(registrants) != 1:
        return None
    full_name, sources = next(iter(registrants.items()))
    return full_name if len(sources) >= 2 else None


def fetch_senate_lda(org_names: list[str]) -> dict[str, Any]:
    """Query U.S. Senate LDA filings (`lda.gov`) for recent (2024-2025) verified org entities.

    `lobbying_spend_usd` is always the figure printed on the filing at
    `filing_document_url`; it is None when no self-filed report was found. `topics` are from
    that same filing.
    """
    t0 = time.perf_counter()
    clean_orgs = [o.strip() for o in org_names if o and len(o.strip()) >= 3][:2]
    if not clean_orgs:
        return {"status": "skipped", "elapsed_ms": 0.0, "data": None}

    def _filings(year: int, **names: str) -> list[dict[str, Any]]:
        params = {**names, "filing_year": year, "page_size": 25, "ordering": "-dt_posted"}
        url = f"https://lda.gov/api/v1/filings/?{urllib.parse.urlencode(params)}"
        return _http_get_json(url, timeout=SOURCE_TIMEOUT_SEC).get("results") or []

    def _query_one(org: str) -> tuple[dict[str, Any] | None, str | None]:
        for year in (2025, 2024):
            try:
                rows = _filings(year, client_name=org)
            except Exception as exc:
                return None, str(exc)[:120]
            if not rows:
                continue
            # Large clients have several pages of outside-firm filings, so ask for the
            # org's own reports directly instead of hoping they are on page 1.
            full_name = None
            try:
                own_rows = _filings(year, client_name=org, registrant_name=org)
                spend = pick_lda_spend_report(org, own_rows + rows)
                if spend is None and (full_name := resolve_lda_full_name(org, rows)):
                    own_rows = _filings(year, client_name=full_name, registrant_name=full_name)
                    spend = pick_lda_spend_report(full_name, own_rows)
            except Exception:
                spend = None  # The tie still stands; only the amount is unknown.
            matched = [r for r in rows if is_matching_lda_client(org, _lda_name(r, "client"))]
            if spend is None and not matched:
                continue
            # Without a spend figure, prefer an activity report over a bare registration.
            cited = spend or next((r for r in matched if r.get("income") is not None), matched[0])
            return (
                {
                    "query_org": org,
                    "client_name": f"{_lda_name(cited, 'client')} ({org})"
                    if spend and full_name
                    else _lda_name(cited, "client") or org,
                    "years": [year],
                    "lobbying_spend_usd": float(spend["expenses"]) if spend else None,
                    "topics": _lda_topics(cited),
                    "spend_period": f"{_LDA_QUARTERS[spend['filing_period']]} {year}" if spend else None,
                    "filing_document_url": cited.get("filing_document_url")
                    or cited.get("url")
                    or "https://lda.gov/filings/public/filing/search/",
                },
                None,
            )
        return None, None

    matches: list[dict[str, Any]] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for match, err in pool.map(_query_one, clean_orgs):
            if match:
                matches.append(match)
            elif err:
                errors.append(err)

    if matches:
        return {
            "status": "hit",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": matches,
        }
    if errors:
        return {
            "status": "error",
            "error": "; ".join(errors),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": None,
        }
    return {
        "status": "miss",
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "data": None,
    }


def can_query_openfec(
    verified_full_name: str | None,
    state_abbr: str | None,
    employer: str | None,
) -> bool:
    """Hard gate: never query OpenFEC by display name alone."""
    if not verified_full_name or _split_person_name(verified_full_name) is None:
        return False
    return bool((state_abbr and len(state_abbr) == 2) or (employer and len(employer.strip()) >= 3))


def fetch_openfec(
    verified_full_name: str | None,
    state_abbr: str | None,
    employer: str | None,
) -> dict[str, Any]:
    """Query OpenFEC Schedule A only when verified full name + state/employer exist."""
    t0 = time.perf_counter()
    if not can_query_openfec(verified_full_name, state_abbr, employer):
        return {
            "status": "skipped",
            "reason": "missing_verified_name_plus_state_or_employer",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": None,
        }
    api_key = os.environ.get("FEC_API_KEY", "").strip() or "DEMO_KEY"
    params: dict[str, str] = {
        "api_key": api_key,
        "contributor_name": verified_full_name or "",
        "per_page": "5",
        "sort": "-contribution_receipt_date",
    }
    if state_abbr:
        params["contributor_state"] = state_abbr.upper()
    if employer:
        params["contributor_employer"] = employer.strip()[:40]
    url = "https://api.open.fec.gov/v1/schedules/schedule_a/?" + urllib.parse.urlencode(params)
    try:
        res = _http_get_json(url, timeout=SOURCE_TIMEOUT_SEC)
        rows = res.get("results", []) or []
        if not rows:
            return {
                "status": "miss",
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "data": None,
            }
        total = sum(float(r.get("contribution_receipt_amount") or 0.0) for r in rows)
        committees = []
        for r in rows:
            cname = (r.get("committee") or {}).get("name") or ""
            if cname and cname not in committees:
                committees.append(cname)
        latest_date = rows[0].get("contribution_receipt_date") or ""
        return {
            "status": "hit",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": {
                "contributor": verified_full_name,
                "sample_count": len(rows),
                "sample_total_usd": round(total, 2),
                "committees": committees[:3],
                "latest_date": latest_date,
                "url": "https://www.fec.gov/data/receipts/individual-contributions/?"
                + urllib.parse.urlencode({"contributor_name": verified_full_name or ""}),
            },
        }
    except urllib.error.HTTPError as exc:
        status = "rate_limited" if exc.code == 429 else "error"
        return {
            "status": status,
            "error": f"HTTP {exc.code}",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": None,
        }
    except Exception as exc:
        return {
            "status": "error",
            "error": str(exc)[:180],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": None,
        }


def load_fara_registrants(use_cache: bool = True) -> tuple[list[dict[str, Any]], bool]:
    """Load DOJ FARA active registrants (cached locally for 7 days for <5 ms lookups)."""
    if use_cache:
        cached = _cache_read(FARA_CACHE_FILE, FARA_TTL_SEC)
        if isinstance(cached, list) and cached:
            return cached, True
    res = _http_get_json("https://efile.fara.gov/api/v1/Registrants/json/Active", timeout=SOURCE_TIMEOUT_SEC)
    raw = res.get("REGISTRANTS_ACTIVE", []) if isinstance(res, dict) else []
    if isinstance(raw, dict):
        rows = raw.get("ROW", []) if isinstance(raw.get("ROW"), list) else []
    elif isinstance(raw, list):
        rows = raw
    else:
        rows = []
    if rows:
        _cache_write(FARA_CACHE_FILE, rows)
    return rows, False


def fetch_fara(org_names: list[str], use_cache: bool = True) -> dict[str, Any]:
    """Match normalized org names against cached DOJ FARA active registrants."""
    t0 = time.perf_counter()
    clean_orgs = [o.strip() for o in org_names if o and len(o.strip()) >= 3]
    if not clean_orgs:
        return {"status": "skipped", "elapsed_ms": 0.0, "data": None}
    try:
        rows, was_cached = load_fara_registrants(use_cache=use_cache)
        t_match = time.perf_counter()
        matches: list[dict[str, Any]] = []
        for org in clean_orgs:
            norm_q = _normalize_org_name(org)
            toks_q = _significant_org_tokens(org)
            if not norm_q:
                continue
            for r in rows:
                reg_name = str(r.get("Name") or "")
                norm_r = _normalize_org_name(reg_name)
                if not norm_r:
                    continue
                exact = norm_q == norm_r
                token_match = len(toks_q) >= 2 and toks_q.issubset(_significant_org_tokens(reg_name))
                if exact or token_match:
                    reg_num = str(r.get("Registration_Number") or "")
                    matches.append(
                        {
                            "query_org": org,
                            "registrant_name": reg_name,
                            "registration_number": reg_num,
                            "registration_date": str(r.get("Registration_Date") or ""),
                            "url": f"https://efile.fara.gov/ords/fara/f?p=1381:130:0::NO:RP,130:P130_REG_NUM:{reg_num}"
                            if reg_num
                            else "https://efile.fara.gov/ords/fara/f?p=1381:1:0::NO:::",
                        }
                    )
                    if len(matches) >= 3:
                        break
        return {
            "status": "hit" if matches else "miss",
            "cached": was_cached,
            "match_ms": round((time.perf_counter() - t_match) * 1000.0, 2),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": matches or None,
        }
    except Exception as exc:
        return {
            "status": "error",
            "error": str(exc)[:180],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "data": None,
        }


def run_all_registries(triage: Stage1TriageOutput, use_cache: bool = True) -> dict[str, Any]:
    """Run all applicable free registries using Wikidata identity gating first."""
    t0 = time.perf_counter()
    cache_key = re.sub(r"[^a-zA-Z0-9._-]+", "_", f"{triage.handle}_{triage.domain}")
    creator_cache = CACHE_DIR / f"reg_v3_{cache_key}.json"
    if use_cache:
        cached = _cache_read(creator_cache, CREATOR_CACHE_TTL_SEC)
        if isinstance(cached, dict):
            cached_wd_status = ((cached.get("sources") or {}).get("wikidata") or {}).get("status")
            if cached_wd_status != "error":
                # Re-run FARA match from local cache? Already included; note cache hit.
                cached["cache_hit"] = True
                cached["total_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
                return cached

    # Step 1: Resolve creator identity via Wikidata P2003 (cached per handle).
    wd = fetch_wikidata(triage.handle, use_cache=use_cache)
    wd_data = wd.get("data") or {}
    instances = {i.lower() for i in wd_data.get("instances", [])}
    is_human = "human" in instances
    verified_name = wd_data.get("label") if is_human else None
    is_org_item = bool(wd_data) and not is_human

    # Gather ONLY creator-attributed org candidates (avoid blaming creators for mentioned
    # third-party brands like Gatorade/Novo Nordisk, or unrelated employers on drug clips).
    org_candidates: list[str] = []
    self_tokens = {_normalize_org_name(triage.handle), _normalize_org_name(triage.display_name)}
    wikidata_orgs = (
        ([wd_data.get("label")] if is_org_item and wd_data.get("label") else [])
        + wd_data.get("founded_orgs", [])
        + wd_data.get("owners", [])
        + wd_data.get("employers", [])
        + wd_data.get("affiliations", [])
    )
    self_matching_entities = [
        ent
        for ent in triage.mentioned_entities
        if _normalize_org_name(ent) in self_tokens
    ]
    raw_org_pool = self_matching_entities + (
        wikidata_orgs
        if (is_org_item or triage.domain == "politics_policy")
        else []
    )
    for org in raw_org_pool:
        if org and org not in org_candidates and len(org) >= 3:
            if org.lower() in {"jd vance", "pete hegseth", "donald trump", "joe biden", "gpu compute", "pennsylvania", "us manufacturing", "the onion"}:
                continue
            org_candidates.append(org)

    # Determine eligibility for physician NPI/CMS lookup.
    looks_physician = (
        bool(_PHYSICIAN_HINT_RE.search(triage.display_name))
        or bool(_PHYSICIAN_HINT_RE.search(wd_data.get("description", "")))
        or any("physician" in o.lower() or "doctor" in o.lower() or "surgeon" in o.lower() for o in wd_data.get("occupations", []))
    )
    run_cms = (triage.domain == "health_pharma") or (looks_physician and triage.domain == "health_pharma")
    # Also run NPI lookup only when we have a plausible physician name (never query random handles on CMS).
    cms_person_name = None
    if run_cms and looks_physician:
        cms_person_name = verified_name or triage.display_name

    # State / employer hints for strict OpenFEC gate (NEVER display name alone).
    state_hint = None
    for res_loc in wd_data.get("residences", []):
        abbr = _extract_state_abbr(res_loc)
        if abbr:
            state_hint = abbr
            break
    if not state_hint:
        state_hint = _extract_state_abbr(wd_data.get("wikipedia_extract", ""))
    employer_hint = wd_data.get("employers", [None])[0] if wd_data.get("employers") else None

    # Step 2: Run LDA, FARA, CMS (if physician), OpenFEC (if policy + verified gate) in parallel.
    results: dict[str, Any] = {"wikidata": wd}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(fetch_senate_lda, org_candidates): "senate_lda",
            pool.submit(fetch_fara, org_candidates, use_cache): "fara",
        }
        if cms_person_name:
            futures[pool.submit(fetch_npi_and_cms, cms_person_name, state_hint, None, use_cache)] = "cms_open_payments"
        else:
            results["cms_open_payments"] = {"status": "skipped", "elapsed_ms": 0.0, "data": None}

        if triage.domain == "politics_policy":
            futures[pool.submit(fetch_openfec, verified_name, state_hint, employer_hint)] = "openfec"
        else:
            results["openfec"] = {"status": "skipped", "elapsed_ms": 0.0, "data": None}

        for fut in as_completed(futures):
            name = futures[fut]
            try:
                results[name] = fut.result()
            except Exception as exc:
                results[name] = {"status": "error", "error": str(exc)[:180], "elapsed_ms": 0.0, "data": None}

    bundle = {
        "cache_hit": False,
        "identity_resolved": bool(wd.get("status") == "hit"),
        "verified_name": verified_name,
        "org_candidates": org_candidates[:6],
        "sources": results,
        "total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
    if use_cache and wd.get("status") != "error":
        _cache_write(creator_cache, bundle)
    return bundle
