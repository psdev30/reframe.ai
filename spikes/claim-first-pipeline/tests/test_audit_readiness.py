"""Offline unit tests for Phase 1 read-only readiness audit."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audit_readiness as audit  # noqa: E402
from model_catalog import CATALOG  # noqa: E402


class AuditReadinessTests(unittest.TestCase):
    def test_collect_dataset_urls_unions_all_datasets_without_leaking_transcripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ds = Path(tmp)
            secret = "SECRET_TRANSCRIPT_DO_NOT_EMIT"
            (ds / "real_clips_dev.json").write_text(json.dumps([{
                "id": "dev-1",
                "clip": {"transcript": secret},
                "ground_truth": {"verified_sources": [{"url": "https://example.org/dev", "title": "D"}]},
            }]))
            (ds / "real_clips_heldout.json").write_text(json.dumps([{
                "id": "ho-1",
                "clip": {"transcript": secret},
                "ground_truth": {"verified_sources": [{"url": "https://example.org/ho", "title": "H"}]},
            }]))
            (ds / "public_proposals.json").write_text(json.dumps([{
                "video_id": "123",
                "sources": [{"url": "https://example.org/pub", "title": "P"}],
            }]))
            (ds / "v2_dev_evidence_urls.json").write_text(json.dumps({
                "creator_a": ["https://example.org/dev", "https://example.org/dev-extra"],
            }))
            (ds / "v2_heldout_evidence_urls.json").write_text(json.dumps({
                "creator_b": ["https://example.org/ho-extra"],
            }))
            (ds / "v2_dev_revisions.json").write_text(json.dumps([{
                "ids": ["r1"],
                "sources": [{"url": "https://example.org/dev-rev", "title": "DR"}],
            }]))
            (ds / "v2_heldout_revisions.json").write_text(json.dumps([{
                "ids": ["r2"],
                "sources": [{"url": "https://example.org/ho-rev", "title": "HR"}],
            }]))

            found = audit.collect_dataset_urls(ds)
            self.assertEqual(
                sorted(found.keys()),
                [
                    "https://example.org/dev",
                    "https://example.org/dev-extra",
                    "https://example.org/dev-rev",
                    "https://example.org/ho",
                    "https://example.org/ho-extra",
                    "https://example.org/ho-rev",
                    "https://example.org/pub",
                ],
            )
            self.assertEqual(sorted(found["https://example.org/dev"]), ["real_clips_dev.json", "v2_dev_evidence_urls.json"])
            self.assertNotIn(secret, json.dumps(found))

    def test_audit_openrouter_catalog_detects_price_drift_and_low_uptime(self) -> None:
        models_payload: dict[str, Any] = {"data": []}
        endpoints_by_model: dict[str, Any] = {}
        for idx, (alias, cand) in enumerate(CATALOG.items()):
            in_price = cand.input_rate / 1_000_000
            out_price = cand.output_rate / 1_000_000
            if alias == "@deepseek":
                in_price = (cand.input_rate * 2) / 1_000_000
            models_payload["data"].append({
                "id": cand.model,
                "supported_parameters": ["tools", "tool_choice"],
                "pricing": {"prompt": str(in_price), "completion": str(out_price)},
            })
            uptime = 0.80 if alias == "@mistral" else 0.99
            endpoints_by_model[cand.model] = {
                "data": {
                    "endpoints": [{
                        "name": f"provider-{idx}",
                        "supported_parameters": ["tools"],
                        "uptime_last_30m": uptime,
                    }]
                }
            }

        def fake_fetch(url: str) -> dict[str, Any]:
            if url.endswith("/models"):
                return models_payload
            for model_id, payload in endpoints_by_model.items():
                if f"/{model_id}/endpoints" in url:
                    return payload
            raise AssertionError(f"Unexpected URL: {url}")

        rows = audit.audit_openrouter_catalog(fetch_json_fn=fake_fetch)
        self.assertEqual(len(rows), len(CATALOG))
        by_alias = {r["alias"]: r for r in rows}
        self.assertTrue(by_alias["@deepseek"]["price_drift"])
        self.assertFalse(by_alias["@qwen"]["price_drift"])
        self.assertTrue(by_alias["@mistral"]["uptime_warning"])
        self.assertFalse(by_alias["@qwen"]["uptime_warning"])
        self.assertTrue(all(r["tool_support"] for r in rows))

    def test_audit_urls_classifies_ok_short_blocked_dead_error(self) -> None:
        responses = {
            "https://example.org/ok": {"ok": True, "http_status": 200, "text": "Anchor text here. " * 25},
            "https://example.org/short": {"ok": True, "http_status": 200, "text": "Tiny stub."},
            "https://example.org/blocked": {"ok": False, "http_status": 403, "error": "HTTP 403"},
            "https://example.org/dead": {"ok": False, "http_status": 404, "error": "HTTP 404"},
            "https://example.org/err": {"ok": False, "http_status": None, "error": "timed out"},
        }
        passages = {
            "https://example.org/ok": ["Anchor text here", "MISSING ANCHOR"],
        }

        report = audit.audit_source_urls(
            {u: ["manifest"] for u in responses},
            fetch_fn=lambda u: responses[u],
            passages=passages,
            workers=1,
        )
        counts = report["counts"]
        self.assertEqual(counts["ok"], 1)
        self.assertEqual(counts["short_text"], 1)
        self.assertEqual(counts["bot_blocked"], 1)
        self.assertEqual(counts["dead"], 1)
        self.assertEqual(counts["error"], 1)
        self.assertEqual(report["missing_anchors"], {
            "https://example.org/ok": ["MISSING ANCHOR"],
        })


if __name__ == "__main__":
    unittest.main()
