"""Unit tests for the local Python Stage 2 HTTP bridge (`mvp/server/app.py`)."""

from __future__ import annotations

import http.client
import json
import sys
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

_SERVER_DIR = Path(__file__).resolve().parents[1]
_PIPELINE_DIR = _SERVER_DIR.parents[1] / "spikes" / "claim-first-pipeline"
for _p in (str(_SERVER_DIR), str(_PIPELINE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import app as server_app  # noqa: E402
from mock_fixtures import MOCK_VERDICTS, lookup_mock_verdict  # noqa: E402
from schemas import Receipt, Stage1TriageOutput, Stage2Verdict  # noqa: E402
from validator import MANUAL_TAP_EMPTY_TAKEAWAY, validate_verdict  # noqa: E402


def _make_triage(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "should_investigate": True,
        "trigger_reason": "claim_detected",
        "trigger_time_sec": 0.9,
        "handle": "officialbenshapiro",
        "display_name": "Ben Shapiro",
        "is_ad": False,
        "in_post_brand": None,
        "domain": "politics_policy",
        "claim_query": "federal legislation commentary",
        "mentioned_entities": ["Congress"],
        "latency_ms": 1.2,
    }
    payload.update(overrides)
    return payload


class _LiveServerMixin:
    def start_server(self, **kwargs: Any) -> tuple[Any, int]:
        kwargs.setdefault("log_requests", False)
        server = server_app.create_server("127.0.0.1", 0, **kwargs)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self._stop_server, server, thread)
        return server, port

    @staticmethod
    def _stop_server(server: Any, thread: threading.Thread) -> None:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)

    @staticmethod
    def request_json(
        port: int,
        method: str,
        path: str,
        body: bytes | dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            req_headers = dict(headers or {})
            payload_bytes: bytes | None
            if isinstance(body, dict):
                payload_bytes = json.dumps(body).encode("utf-8")
                req_headers.setdefault("Content-Type", "application/json")
                req_headers.setdefault("Content-Length", str(len(payload_bytes)))
            elif isinstance(body, bytes):
                payload_bytes = body
                req_headers.setdefault("Content-Type", "application/json")
                req_headers.setdefault("Content-Length", str(len(payload_bytes)))
            else:
                payload_bytes = None
            conn.request(method, path, body=payload_bytes, headers=req_headers)
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw)
        finally:
            conn.close()


class TestMockFixtures(unittest.TestCase):
    def test_all_mock_fixtures_pass_validator(self) -> None:
        expected_handles = {
            "drinkag1",
            "officialbenshapiro",
            "loganpaul",
            "phrma",
            "heritagefoundation",
            "drdrewpinsky",
            "rudolph2mason",
            "small_bakery_mom",
        }
        self.assertEqual(set(MOCK_VERDICTS.keys()), expected_handles)
        for handle, verdict in MOCK_VERDICTS.items():
            with self.subTest(handle=handle):
                errs = validate_verdict(verdict, manual_tap=False)
                self.assertEqual(errs, [], f"{handle} failed validator: {errs}")
                for rcpt in verdict.receipts:
                    self.assertTrue(rcpt.url.startswith("https://"))
                    self.assertTrue(rcpt.date.strip())

    def test_lookup_returns_isolated_copy(self) -> None:
        triage = Stage1TriageOutput.model_validate(_make_triage(handle="@OfficialBenShapiro"))
        first = lookup_mock_verdict(triage)
        first.validation_errors.append("mutated")
        second = lookup_mock_verdict(triage)
        self.assertEqual(second.validation_errors, [])


class TestBridgeServer(_LiveServerMixin, unittest.TestCase):
    def test_services_endpoint_checks_only_services_with_a_key(self) -> None:
        with patch.object(server_app.llm, "has_key", lambda provider: provider == "groq"), \
                patch.object(server_app.llm, "check_service", return_value="network_refused") as check:
            _, port = self.start_server(mode="live")
            self.assertEqual(self.request_json(port, "GET", "/v1/services"), (200, {"groq": "network_refused"}))
            check.assert_called_once_with("groq")

    def test_services_endpoint_asks_nobody_unless_live(self) -> None:
        with patch.object(server_app.llm, "has_key", return_value=True), patch.object(server_app.llm, "check_service") as check:
            _, port = self.start_server(mode="offline")
            self.assertEqual(self.request_json(port, "GET", "/v1/services"), (200, {}))
            check.assert_not_called()

    def test_health_endpoint(self) -> None:
        _, port = self.start_server(
            mode="mock",
            llm_provider="gemini",
            allow_dev_stage1=True,
        )
        status, data = self.request_json(port, "GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(
            data,
            {
                "ok": True,
                "mode": "mock",
                "llm_provider": "gemini",
                "allow_dev_stage1": True,
            },
        )

    def test_mock_mode_verdicts(self) -> None:
        _, port = self.start_server(mode="mock")

        cases = [
            (
                "benshapiro_l3",
                _make_triage(handle="@officialbenshapiro", domain="politics_policy"),
                3,
                "Daily Wire founder",
                "political_media",
                True,
            ),
            (
                "drinkag1_l3",
                _make_triage(
                    handle="drinkag1",
                    display_name="AG1",
                    is_ad=True,
                    trigger_reason="ig_ad",
                    in_post_brand="AG1",
                    domain="product_promo",
                ),
                3,
                "Paid promo",
                "in_post_ad",
                True,
            ),
            (
                "loganpaul_l3",
                _make_triage(handle="loganpaul", display_name="Logan Paul", domain="product_promo"),
                3,
                "Co-founder tie",
                "ownership_equity",
                True,
            ),
            (
                "phrma_l2",
                _make_triage(handle="phrma", display_name="PhRMA", domain="politics_policy"),
                2,
                "Lobbies Congress",
                "institutional_lobbying",
                True,
            ),
            (
                "heritage_l2",
                _make_triage(
                    handle="heritagefoundation",
                    display_name="Heritage Foundation",
                    domain="politics_policy",
                ),
                2,
                "Conservative think tank",
                "political_media",
                True,
            ),
            (
                "drdrew_health_l2",
                _make_triage(
                    handle="@drdrewpinsky and 1 others",
                    display_name="Dr. Drew Pinsky MD",
                    domain="health_pharma",
                ),
                2,
                "Pharma payments",
                "medical_pharma",
                True,
            ),
            (
                "rudolph_politics_l1",
                _make_triage(
                    handle="rudolph2mason",
                    display_name="Mason Rudolph",
                    domain="politics_policy",
                ),
                1,
                "Rally appearance",
                "political_media",
                True,
            ),
        ]

        for name, payload, exp_level, exp_badge, exp_cat, exp_rel in cases:
            with self.subTest(case=name):
                status, data = self.request_json(port, "POST", "/v1/investigate", payload)
                self.assertEqual(status, 200)
                verdict = Stage2Verdict.model_validate(data)
                self.assertEqual(verdict.level, exp_level)
                self.assertEqual(verdict.badge, exp_badge)
                self.assertEqual(verdict.tie_category, exp_cat)
                self.assertEqual(verdict.gate2_relevant, exp_rel)
                self.assertEqual(verdict.validation_errors, [])
                self.assertEqual(validate_verdict(verdict), [])

    def test_mock_mode_l0_cases(self) -> None:
        _, port = self.start_server(mode="mock")

        # Banter / should_investigate=False
        status, data = self.request_json(
            port,
            "POST",
            "/v1/investigate",
            _make_triage(
                should_investigate=False,
                trigger_reason="silent_banter",
                handle="espn",
                display_name="ESPN",
                domain="none",
                claim_query="",
                mentioned_entities=[],
            ),
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["level"], 0)
        self.assertIsNone(data["badge"])
        self.assertEqual(data["takeaway"], "")
        self.assertEqual(data["receipts"], [])
        self.assertFalse(data["gate2_relevant"])

        # Non-health claim on drdrewpinsky -> L0
        status, data = self.request_json(
            port,
            "POST",
            "/v1/investigate",
            _make_triage(
                handle="drdrewpinsky",
                display_name="Dr. Drew Pinsky MD",
                domain="sports_entertainment",
            ),
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["level"], 0)
        self.assertIsNone(data["badge"])
        self.assertEqual(data["takeaway"], "")
        self.assertEqual(data["receipts"], [])

        # Non-politics claim on rudolph2mason -> L0
        status, data = self.request_json(
            port,
            "POST",
            "/v1/investigate",
            _make_triage(
                handle="rudolph2mason",
                display_name="Mason Rudolph",
                domain="sports_entertainment",
            ),
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["level"], 0)
        self.assertIsNone(data["badge"])

        # Manual tap on small_bakery_mom -> exact disclaimer
        status, data = self.request_json(
            port,
            "POST",
            "/v1/investigate",
            _make_triage(
                handle="small_bakery_mom",
                display_name="Maya Patel",
                trigger_reason="manual_tap",
                domain="none",
                claim_query="manual creator context lookup",
                mentioned_entities=[],
            ),
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["level"], 0)
        self.assertIsNone(data["badge"])
        self.assertEqual(data["takeaway"], MANUAL_TAP_EMPTY_TAKEAWAY)
        self.assertEqual(data["receipts"], [])
        self.assertEqual(data["validation_errors"], [])

    def test_offline_mode_stage0_fast_paths(self) -> None:
        _, port = self.start_server(mode="offline", no_cache=True)

        for reason, is_ad, brand, expected_phrase in (
            ("ig_ad", True, "AG1", "Disclosed paid ad from AG1 in this post."),
            ("in_post_disclosure", False, "Acme", "Disclosed paid partnership with Acme in this post."),
        ):
            with self.subTest(trigger_reason=reason):
                status, data = self.request_json(
                    port,
                    "POST",
                    "/v1/investigate",
                    _make_triage(
                        handle="creator_example",
                        display_name="Creator",
                        trigger_reason=reason,
                        trigger_time_sec=0.0,
                        is_ad=is_ad,
                        in_post_brand=brand,
                        domain="product_promo",
                        claim_query="disclosed ad",
                        mentioned_entities=[brand],
                    ),
                )
                self.assertEqual(status, 200)
                self.assertEqual(data["level"], 3)
                self.assertEqual(data["badge"], "Paid promo")
                self.assertEqual(data["tie_category"], "in_post_ad")
                self.assertEqual(data["takeaway"], expected_phrase)
                self.assertEqual(data["validation_errors"], [])

    def test_privacy_guard_rejects_forbidden_keys(self) -> None:
        _, port = self.start_server(mode="mock")
        for key in ("cc_chunks", "raw_cc", "transcript", "caption_line_1"):
            with self.subTest(key=key):
                payload = _make_triage()
                payload[key] = [{"t_sec": 0.5, "text": "raw"}] if key == "cc_chunks" else "raw text"
                status, data = self.request_json(port, "POST", "/v1/investigate", payload)
                self.assertEqual(status, 400)
                self.assertEqual(data.get("error"), "raw_transcript_forbidden")

        # Nested occurrence should also be rejected.
        nested_payload = _make_triage(extra={"transcript": "hidden"})
        status, data = self.request_json(port, "POST", "/v1/investigate", nested_payload)
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "raw_transcript_forbidden")

    def test_request_validation_and_size_limit(self) -> None:
        _, port = self.start_server(mode="mock")

        # Body > 64 KB
        oversized = b" " * (server_app.MAX_BODY_BYTES + 1)
        status, data = self.request_json(port, "POST", "/v1/investigate", oversized)
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "payload_too_large")

        # Invalid JSON
        status, data = self.request_json(port, "POST", "/v1/investigate", b"{not json")
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "invalid_json")

        # Non-object JSON
        status, data = self.request_json(port, "POST", "/v1/investigate", b"[1, 2, 3]")
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "json_object_required")

        # Missing Content-Length header
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.putrequest("POST", "/v1/investigate")
            conn.putheader("Content-Type", "application/json")
            conn.endheaders()
            resp = conn.getresponse()
            body = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(resp.status, 400)
            self.assertEqual(body.get("error"), "missing_content_length")
        finally:
            conn.close()

        # Invalid Content-Length header
        status, data = self.request_json(
            port,
            "POST",
            "/v1/investigate",
            b"{}",
            headers={"Content-Length": "abc"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "invalid_content_length")

        # Schema validation error
        status, data = self.request_json(port, "POST", "/v1/investigate", {"handle": "x"})
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "invalid_payload")

    def test_fail_closed_wording_gate_and_exception_fallback(self) -> None:
        _, port = self.start_server(mode="live", no_cache=True)

        bad_verdict = Stage2Verdict(
            level=3,
            badge="Pharma shill",
            takeaway="Known shill pushing an agenda in 2025.",
            receipts=[
                Receipt(
                    title="Example",
                    source_type="wikidata",
                    url="https://en.wikipedia.org/wiki/Example",
                    date="2025",
                    detail="Detail",
                )
            ],
            tie_category="medical_pharma",
            gate2_relevant=True,
            identity_resolved=True,
            validation_errors=["receipt[0].hallucinated_url:https://en.wikipedia.org/wiki/Example"],
        )

        with patch.object(server_app, "run_stage2_with_meta", return_value=(bad_verdict, {})):
            # Normal claim trigger -> empty takeaway
            status, data = self.request_json(port, "POST", "/v1/investigate", _make_triage())
            self.assertEqual(status, 200)
            self.assertEqual(data["level"], 0)
            self.assertIsNone(data["badge"])
            self.assertEqual(data["receipts"], [])
            self.assertEqual(data["takeaway"], "")
            self.assertFalse(data["gate2_relevant"])
            self.assertIn(
                "receipt[0].hallucinated_url:https://en.wikipedia.org/wiki/Example",
                data["validation_errors"],
            )
            self.assertIn("banned_phrase:badge:shill", data["validation_errors"])
            self.assertIn("banned_phrase:takeaway:shill", data["validation_errors"])

            # Manual tap -> exact MANUAL_TAP_EMPTY_TAKEAWAY
            status, data = self.request_json(
                port,
                "POST",
                "/v1/investigate",
                _make_triage(trigger_reason="manual_tap"),
            )
            self.assertEqual(status, 200)
            self.assertEqual(data["level"], 0)
            self.assertIsNone(data["badge"])
            self.assertEqual(data["receipts"], [])
            self.assertEqual(data["takeaway"], MANUAL_TAP_EMPTY_TAKEAWAY)
            self.assertIn("banned_phrase:badge:shill", data["validation_errors"])

        # A failed lookup says why in the server log, without who was looked up.
        with patch.object(server_app, "run_stage2_with_meta", side_effect=RuntimeError("boom @secretcreator")), \
                patch("builtins.print") as log:
            self.request_json(port, "POST", "/v1/investigate", _make_triage(handle="secretcreator"))
        logged = " ".join(str(call.args[0]) for call in log.call_args_list)
        self.assertIn("lookup failed: RuntimeError", logged)
        self.assertNotIn("secretcreator", logged)

        # Unexpected runtime exception degrades to safe L0 (no HTTP 500)
        with patch.object(server_app, "run_stage2_with_meta", side_effect=RuntimeError("boom")):
            status, data = self.request_json(port, "POST", "/v1/investigate", _make_triage())
            self.assertEqual(status, 200)
            self.assertEqual(data["level"], 0)
            self.assertIsNone(data["badge"])
            self.assertEqual(data["receipts"], [])
            self.assertEqual(data["validation_errors"], ["stage2_error:RuntimeError"])

    def test_dev_triage_disabled_by_default(self) -> None:
        _, port = self.start_server(mode="offline", allow_dev_stage1=False)
        status, data = self.request_json(
            port,
            "POST",
            "/v1/dev/triage",
            {
                "reel_id": "r1",
                "handle": "drinkag1",
                "display_name": "AG1",
                "is_ad": True,
            },
        )
        self.assertEqual(status, 403)
        self.assertEqual(data.get("error"), "dev_stage1_disabled")

    def test_dev_triage_enabled_offline_and_live_mocked(self) -> None:
        # Offline mode uses heuristic Stage 1
        _, offline_port = self.start_server(mode="offline", allow_dev_stage1=True)
        status, data = self.request_json(
            offline_port,
            "POST",
            "/v1/dev/triage",
            {
                "reel_id": "r1",
                "handle": "@drinkag1",
                "display_name": "AG1",
                "is_ad": True,
                "caption_line_1": "Daily nutrition in one scoop",
                "cc_chunks": [],
            },
        )
        self.assertEqual(status, 200)
        triage = Stage1TriageOutput.model_validate(data)
        self.assertFalse(triage.should_investigate)
        self.assertEqual(triage.trigger_reason, "ig_ad")
        self.assertEqual(triage.handle, "drinkag1")

        # Live mode invokes run_stage1(reel, mode="llm", llm_provider=...)
        _, live_port = self.start_server(mode="live", llm_provider="groq", allow_dev_stage1=True)
        fake_triage = Stage1TriageOutput.model_validate(
            _make_triage(handle="drdrewpinsky", display_name="Dr. Drew", domain="health_pharma")
        )
        with patch.object(server_app, "run_stage1", return_value=fake_triage) as mock_run:
            status, data = self.request_json(
                live_port,
                "POST",
                "/v1/dev/triage",
                {
                    "reel_id": "r2",
                    "handle": "drdrewpinsky",
                    "display_name": "Dr. Drew",
                    "caption_line_1": "GLP-1 weight loss drugs explained",
                    "cc_chunks": [{"t_sec": 0.9, "text": "Here is what you need to know about Ozempic"}],
                },
            )
            self.assertEqual(status, 200)
            mock_run.assert_called_once()
            self.assertEqual(mock_run.call_args.kwargs["mode"], "llm")
            self.assertEqual(mock_run.call_args.kwargs["llm_provider"], "groq")
            self.assertEqual(Stage1TriageOutput.model_validate(data).domain, "health_pharma")


if __name__ == "__main__":
    unittest.main()
