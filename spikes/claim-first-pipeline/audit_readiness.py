"""Read-only ($0) Phase 1 readiness audit for Reframe.

Checks:
1. OpenRouter public model catalog & endpoint health/uptime for all CATALOG models (PRA-62).
2. Direct HTTPS source URL health and v2_dev_passages.json anchor checks across all 242-clip manifests.
3. Sample Instagram and TikTok embed player HTTP headers/statuses (PRA-64; no login, no bot bypass).

Never sends clip transcripts, API keys, or paid inference requests.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DATASETS_DIR = HERE / "datasets"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import llm  # noqa: E402
from model_catalog import CATALOG  # noqa: E402
import verifier  # noqa: E402

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
SHORT_TEXT_THRESHOLD = 200
UPTIME_WARNING_THRESHOLD = 0.95
MANIFEST_FILES: tuple[str, ...] = (
    "real_clips_dev.json",
    "real_clips_heldout.json",
    "public_proposals.json",
    "v2_dev_evidence_urls.json",
    "v2_heldout_evidence_urls.json",
    "v2_dev_revisions.json",
    "v2_heldout_revisions.json",
)


def _add_url(buckets: dict[str, set[str]], url: Any, source_name: str) -> None:
    if isinstance(url, str):
        clean = url.strip()
        if clean.startswith("https://"):
            buckets[clean].add(source_name)


def _collect_sources_list(buckets: dict[str, set[str]], items: Any, source_name: str) -> None:
    if not isinstance(items, list):
        return
    for item in items:
        if isinstance(item, dict):
            _add_url(buckets, item.get("url"), source_name)
        elif isinstance(item, str):
            _add_url(buckets, item, source_name)


def collect_dataset_urls(datasets_dir: Path | None = None) -> dict[str, list[str]]:
    """Collect unique HTTPS source URLs from all benchmark manifests without reading clip text."""
    root = datasets_dir or DATASETS_DIR
    buckets: dict[str, set[str]] = defaultdict(set)
    for name in MANIFEST_FILES:
        path = root / name
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for urls in data.values():
                _collect_sources_list(buckets, urls, name)
        elif isinstance(data, list):
            for row in data:
                if not isinstance(row, dict):
                    continue
                truth = row.get("ground_truth")
                if isinstance(truth, dict):
                    _collect_sources_list(buckets, truth.get("verified_sources"), name)
                _collect_sources_list(buckets, row.get("sources"), name)
                _collect_sources_list(buckets, row.get("verified_sources"), name)
    return {url: sorted(sources) for url, sources in sorted(buckets.items())}


def _fetch_json(url: str, timeout: float = 12.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": llm.USER_AGENT, "Accept": "application/json"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _parse_rate_per_million(raw: Any) -> float | None:
    if raw is None:
        return None
    try:
        return round(float(raw) * 1_000_000.0, 6)
    except (TypeError, ValueError):
        return None


def audit_openrouter_catalog(
    fetch_json_fn: Callable[[str], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Check current pricing, tool support, and endpoint uptime for all CATALOG models."""
    getter = fetch_json_fn or _fetch_json
    catalog_data = getter(OPENROUTER_MODELS_URL)
    models_by_id = {
        str(m.get("id")): m
        for m in (catalog_data.get("data") or [])
        if isinstance(m, dict) and m.get("id")
    }

    rows: list[dict[str, Any]] = []
    for alias, cand in CATALOG.items():
        model = models_by_id.get(cand.model)
        entry: dict[str, Any] = {
            "alias": alias,
            "model": cand.model,
            "found": model is not None,
            "catalog_input_rate": cand.input_rate,
            "catalog_output_rate": cand.output_rate,
            "live_input_rate": None,
            "live_output_rate": None,
            "price_drift": False,
            "tool_support": False,
            "endpoint_count": 0,
            "tool_endpoint_count": 0,
            "min_uptime_30m": None,
            "max_uptime_30m": None,
            "uptime_warning": False,
            "error": None,
        }
        if model is None:
            entry["error"] = "not_in_catalog"
            rows.append(entry)
            continue

        pricing = model.get("pricing") or {}
        live_in = _parse_rate_per_million(pricing.get("prompt"))
        live_out = _parse_rate_per_million(pricing.get("completion"))
        entry["live_input_rate"] = live_in
        entry["live_output_rate"] = live_out
        if live_in is not None and abs(live_in - cand.input_rate) > 1e-6:
            entry["price_drift"] = True
        if live_out is not None and abs(live_out - cand.output_rate) > 1e-6:
            entry["price_drift"] = True

        params = set(model.get("supported_parameters") or [])
        entry["tool_support"] = "tools" in params

        ep_url = f"{OPENROUTER_MODELS_URL}/{cand.model}/endpoints"
        try:
            ep_data = getter(ep_url)
            endpoints = ((ep_data.get("data") or {}).get("endpoints") or []) if isinstance(ep_data, dict) else []
            entry["endpoint_count"] = len(endpoints)
            uptimes: list[float] = []
            tool_eps = 0
            for ep in endpoints:
                if not isinstance(ep, dict):
                    continue
                ep_params = set(ep.get("supported_parameters") or [])
                if "tools" in ep_params:
                    tool_eps += 1
                uptime = ep.get("uptime_last_30m")
                if isinstance(uptime, (int, float)):
                    # OpenRouter sometimes returns 0-100 percentage or 0-1 fraction; normalize to 0-1.
                    uptimes.append(uptime / 100.0 if uptime > 1.0 else float(uptime))
            entry["tool_endpoint_count"] = tool_eps
            if uptimes:
                entry["min_uptime_30m"] = round(min(uptimes), 4)
                entry["max_uptime_30m"] = round(max(uptimes), 4)
                entry["uptime_warning"] = max(uptimes) < UPTIME_WARNING_THRESHOLD
        except Exception as exc:  # noqa: BLE001
            entry["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(entry)
    return rows


def audit_source_urls(
    url_sources: dict[str, list[str]],
    *,
    fetch_fn: Callable[[str], dict[str, Any]] | None = None,
    passages: dict[str, list[str]] | None = None,
    workers: int = 4,
) -> dict[str, Any]:
    """Fetch source URLs via verifier.fetch_url and classify health + passage anchors."""
    getter = fetch_fn or (lambda u: verifier.fetch_url(u, timeout=8.0, max_chars=None))
    urls = sorted(url_sources.keys())

    def check_one(url: str) -> tuple[str, dict[str, Any]]:
        try:
            res = getter(url)
        except Exception as exc:  # noqa: BLE001
            res = {"ok": False, "http_status": None, "error": f"{type(exc).__name__}: {exc}"}
        return url, res

    if workers <= 1:
        results = [check_one(u) for u in urls]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(check_one, urls))

    buckets: dict[str, list[dict[str, Any]]] = {
        "ok": [],
        "short_text": [],
        "bot_blocked": [],
        "dead": [],
        "error": [],
    }
    missing_anchors: dict[str, list[str]] = {}
    anchor_map = passages or {}

    for url, res in results:
        status = res.get("http_status")
        item: dict[str, Any] = {
            "url": url,
            "http_status": status,
            "sources": url_sources[url],
        }
        if res.get("ok"):
            text = str(res.get("text") or "")
            item["chars"] = len(text)
            if len(text) < SHORT_TEXT_THRESHOLD:
                buckets["short_text"].append(item)
            else:
                buckets["ok"].append(item)
            if url in anchor_map:
                low = text.lower()
                missing = [a for a in anchor_map[url] if a.lower() not in low]
                if missing:
                    missing_anchors[url] = missing
        elif status in verifier.DEAD_LINK_STATUSES:
            item["error"] = res.get("error")
            buckets["dead"].append(item)
        elif status in verifier.BOT_BLOCK_STATUSES:
            item["error"] = res.get("error")
            buckets["bot_blocked"].append(item)
        else:
            item["error"] = res.get("error")
            buckets["error"].append(item)

    return {
        "total": len(urls),
        "counts": {k: len(v) for k, v in buckets.items()},
        "buckets": buckets,
        "missing_anchors": missing_anchors,
    }


def _sample_embed_urls(datasets_dir: Path | None = None) -> list[dict[str, str]]:
    """Pick up to 2 Instagram and 2 TikTok canonical player URLs from the v1 manifests."""
    root = datasets_dir or DATASETS_DIR
    import review_clips

    seen: dict[str, list[dict[str, str]]] = {"instagram": [], "tiktok": []}
    for name in ("real_clips_dev.json", "real_clips_heldout.json"):
        path = root / name
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            clip = row.get("clip") or {}
            platform = clip.get("platform")
            if platform in seen and len(seen[platform]) < 2:
                embed = review_clips.player_url(platform, clip.get("post_url", ""))
                if embed:
                    seen[platform].append({"platform": platform, "url": embed})
    return seen["instagram"] + seen["tiktok"]


def _probe_embed(url: str, referer: str | None = None, timeout: float = 8.0) -> dict[str, Any]:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; ReframeReadinessCheck/0.1)"}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {
                "http_status": resp.status,
                "x_frame_options": resp.headers.get("X-Frame-Options"),
                "csp_frame_ancestors": _extract_frame_ancestors(resp.headers.get("Content-Security-Policy")),
            }
    except urllib.error.HTTPError as exc:
        return {
            "http_status": exc.code,
            "x_frame_options": exc.headers.get("X-Frame-Options") if exc.headers else None,
            "csp_frame_ancestors": _extract_frame_ancestors(
                exc.headers.get("Content-Security-Policy") if exc.headers else None
            ),
        }
    except Exception as exc:  # noqa: BLE001
        return {"http_status": None, "error": f"{type(exc).__name__}: {exc}"}


def _extract_frame_ancestors(csp: str | None) -> str | None:
    if not csp:
        return None
    for part in csp.split(";"):
        clean = part.strip()
        if clean.lower().startswith("frame-ancestors"):
            return clean
    return None


def audit_embed_urls(
    samples: list[dict[str, str]] | None = None,
    probe_fn: Callable[[str, str | None], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Record public embed HTTP responses with and without a Referer header."""
    targets = samples if samples is not None else _sample_embed_urls()
    prober = probe_fn or _probe_embed
    out: list[dict[str, Any]] = []
    for item in targets:
        url = item["url"]
        out.append({
            "platform": item["platform"],
            "url": url,
            "no_referer": prober(url, None),
            "with_origin_referer": prober(url, "https://example.org/"),
        })
    return out


def _print_text_report(report: dict[str, Any]) -> None:
    if "openrouter" in report:
        print("=== OPENROUTER CATALOG (PRA-62) ===")
        for r in report["openrouter"]:
            flags = []
            if r["price_drift"]:
                flags.append("PRICE_DRIFT")
            if r["uptime_warning"]:
                flags.append("LOW_UPTIME")
            if not r["tool_support"]:
                flags.append("NO_TOOLS")
            if r["error"]:
                flags.append(f"ERR:{r['error']}")
            print(
                f"  {r['alias']:<10} in=${r['live_input_rate']} out=${r['live_output_rate']} "
                f"eps={r['tool_endpoint_count']}/{r['endpoint_count']} "
                f"uptime={r['min_uptime_30m']}..{r['max_uptime_30m']} {' '.join(flags)}"
            )
    if "urls" in report:
        u = report["urls"]
        print(f"\n=== SOURCE URLS ({u['total']} unique) ===")
        print("  counts:", u["counts"])
        for bucket in ("dead", "bot_blocked", "short_text", "error"):
            for item in u["buckets"][bucket]:
                print(f"  [{bucket}] {item.get('http_status')} {item['url']} ({item.get('chars', item.get('error'))})")
        if u["missing_anchors"]:
            print("  MISSING ANCHORS:")
            for url, missing in u["missing_anchors"].items():
                print(f"    {url}: {missing}")
    if "embeds" in report:
        print("\n=== EMBED PLAYERS (PRA-64) ===")
        for e in report["embeds"]:
            print(f"  [{e['platform']}] {e['url']}")
            print(f"    no_referer: {e['no_referer']}")
            print(f"    with_origin_referer: {e['with_origin_referer']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openrouter", action="store_true")
    parser.add_argument("--urls", action="store_true")
    parser.add_argument("--embeds", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    run_all = args.all or not (args.openrouter or args.urls or args.embeds)

    report: dict[str, Any] = {}
    if run_all or args.openrouter:
        report["openrouter"] = audit_openrouter_catalog()
    if run_all or args.urls:
        passages_path = DATASETS_DIR / "v2_dev_passages.json"
        passages = json.loads(passages_path.read_text(encoding="utf-8")) if passages_path.exists() else {}
        report["urls"] = audit_source_urls(collect_dataset_urls(), passages=passages)
    if run_all or args.embeds:
        report["embeds"] = audit_embed_urls()

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_text_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
