"""Unit tests for the local Python Stage 2 HTTP bridge (`mvp/server/app.py`)."""

from __future__ import annotations

import http.client
import json
import sys
import threading
import time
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
from schemas import MANUAL_TAP_EMPTY_TAKEAWAY, Receipt, Stage1TriageOutput, Stage2Verdict  # noqa: E402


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



class WebsitesAreRefusedTests(_LiveServerMixin, unittest.TestCase):
    """Any website open in a browser on this computer can send requests to it. Ours can cost money (PRA-136)."""

    PATHS = (("GET", "/health", None), ("GET", "/v1/services", None),
             ("POST", "/v1/claim", {"handle": "a", "name": "", "caption": "c", "speech": ""}),
             ("POST", "/v1/investigate", _make_triage()))

    def test_a_browser_page_cannot_use_it(self) -> None:
        _, port = self.start_server(mode="mock")
        for origin in ("https://evil.example", "https://www.instagram.com", "null", "chrome-extension://abc",
                       f"http://127.0.0.1:{port}"):
            for method, path, body in self.PATHS:
                # text/plain is what a page can send without asking first.
                status, answer = self.request_json(port, method, path, body, {"Origin": origin, "Content-Type": "text/plain"})
                self.assertEqual((status, answer), (403, {"error": "not_for_websites"}), (origin, path))

    def test_a_website_name_that_points_here_cannot_use_it(self) -> None:
        _, port = self.start_server(mode="mock")
        for host, fine in (("evil.example", False), (f"evil.example:{port}", False), ("127.0.0.1.evil.example", False), ("", False),
                           (f"127.0.0.1:{port}", True), (f"localhost:{port}", True), ("10.0.2.2:8765", True), ("[::1]:8765", True)):
            for method, path, body in self.PATHS:
                status, _ = self.request_json(port, method, path, body, {"Host": host})
                self.assertEqual(status, 200 if fine else 403, (host, path))


class TestClaimContextOverHttp(_LiveServerMixin, unittest.TestCase):
    def test_mock_fixtures_carry_the_claim(self) -> None:
        _, port = self.start_server(mode="mock")
        for handle, level in (("demo_claim_only", 0), ("demo_tie_and_claim", 3)):
            status, body = self.request_json(port, "POST", "/v1/investigate", _make_triage(handle=handle))
            self.assertEqual((status, body["level"]), (200, level))
            self.assertTrue(body["claim_context"]["badge"])
        _, body = self.request_json(port, "POST", "/v1/investigate", _make_triage())
        self.assertIsNone(body["claim_context"])

    def test_a_lookup_gets_the_transcript_and_prints_none_of_it(self) -> None:
        _, port = self.start_server(mode="live", log_requests=True)
        said = {"caption": "secret caption", "speech": "secret speech"}
        for effect in (server_app.llm.QuotaError("secret speech"), None):
            with patch.object(server_app, "run_stage2_combined", side_effect=effect,
                              return_value=server_app.make_empty_verdict(manual_tap=False, identity_resolved=False)) as lookup, \
                    patch("builtins.print") as printed:
                status, body = self.request_json(port, "POST", "/v1/investigate", _make_triage(**said))
            self.assertEqual(status, 200)
            triage = lookup.call_args.args[0]
            self.assertEqual((triage.caption, triage.speech), ("secret caption", "secret speech"))
            self.assertNotIn("secret", str(printed.call_args_list) + json.dumps(body))


    def test_the_first_finding_arrives_before_the_lookup_ends(self) -> None:
        _, port = self.start_server(mode="live")
        tie, both = (server_app.Stage2Verdict(level=2, badge=badge, takeaway="t") for badge in ("Tie", "Both"))
        go_on = threading.Event()
        self.addCleanup(go_on.set)

        def lookup(*_: Any, on_first: Any = None, **__: Any) -> Any:
            if on_first:
                on_first(tie)
                go_on.wait(5)
            return both

        with patch.object(server_app, "run_stage2_combined", side_effect=lookup):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            self.addCleanup(conn.close)
            conn.request("POST", "/v1/investigate", json.dumps(_make_triage()), {"Accept": "application/x-ndjson, application/json"})
            response = conn.getresponse()
            self.assertEqual(json.loads(response.readline())["badge"], "Tie")  # The lookup is still running.
            go_on.set()
            self.assertEqual(json.loads(response.readline())["badge"], "Both")
            self.assertEqual(response.read(), b"")
            # An app from before this gets one answer, as it always did.
            status, body = self.request_json(port, "POST", "/v1/investigate", _make_triage())
        self.assertEqual((status, body["badge"]), (200, "Both"))

    def test_the_lookup_can_tell_when_the_viewer_has_left(self) -> None:
        _, port = self.start_server(mode="live", log_requests=True)
        seen: list[bool] = []
        started, left, finished = threading.Event(), threading.Event(), threading.Event()

        def lookup(*_: Any, viewer_is_there: Any, **__: Any) -> Any:
            seen.append(viewer_is_there())
            started.set()
            left.wait(5)
            for _ in range(100):
                if not viewer_is_there():
                    break
                time.sleep(0.02)
            seen.append(viewer_is_there())
            return server_app.make_empty_verdict(manual_tap=False, identity_resolved=False)

        with patch.object(server_app, "run_stage2_combined", side_effect=lookup), \
                patch("builtins.print", side_effect=lambda *_, **__: finished.set()) as printed:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("POST", "/v1/investigate", json.dumps(_make_triage()), {"Content-Type": "application/json"})
            self.assertTrue(started.wait(5))
            conn.close()
            left.set()
            self.assertTrue(finished.wait(5))
        self.assertEqual(seen, [True, False])
        self.assertIn("/v1/investigate 499", str(printed.call_args_list))


class TestClaimCheckOverHttp(_LiveServerMixin, unittest.TestCase):
    REEL = {"handle": "maker", "name": "Maker", "caption": "secret caption", "speech": "secret speech"}

    def test_live_mode_asks_the_model_and_prints_nothing_private(self) -> None:
        _, port = self.start_server(mode="live", log_requests=True)
        answer = {"should_investigate": False, "why": "a joke"}
        with patch.object(server_app.stage1, "judge", return_value=answer) as judge, \
                patch("builtins.print") as printed:
            result = self.request_json(port, "POST", "/v1/claim", self.REEL)
        self.assertEqual(result, (200, answer))
        judge.assert_called_once_with(**self.REEL, allow_backup=True)
        self.assertNotIn("secret", str(printed.call_args_list))
        self.assertNotIn("maker", str(printed.call_args_list))

    def test_the_viewing_and_time_go_to_monitoring_and_not_to_the_model(self) -> None:
        _, port = self.start_server(mode="live")
        visit = "5f0c8a52-3f0e-4c0b-9b8e-0d5a4c1f7e21"
        with patch.object(server_app.stage1, "judge", return_value={"should_investigate": False}) as judge, \
                patch.object(server_app.monitoring, "visit") as grouped:
            self.assertEqual(self.request_json(port, "POST", "/v1/claim", {**self.REEL, "visit": visit, "seconds_in": 15})[0], 200)
            self.assertEqual(self.request_json(port, "POST", "/v1/claim", {**self.REEL, "visit": "@maker"})[0], 400)
            self.assertEqual(self.request_json(port, "POST", "/v1/claim", {**self.REEL, "seconds_in": "@maker"})[0], 400)
        judge.assert_called_once_with(**self.REEL, allow_backup=True)
        self.assertEqual((str(grouped.call_args.args[0]), grouped.call_args.args[1]), (visit, 15))

    def test_a_failure_names_only_its_kind(self) -> None:
        _, port = self.start_server(mode="live")
        with patch.object(server_app.stage1, "judge", side_effect=server_app.llm.QuotaError("secret speech")), \
                patch("builtins.print") as printed:
            result = self.request_json(port, "POST", "/v1/claim", self.REEL)
        self.assertEqual(result, (503, {"error": "QuotaError"}))
        self.assertNotIn("secret", str(printed.call_args_list))

    def test_other_modes_never_call_a_model(self) -> None:
        with patch.object(server_app.stage1, "judge") as judge:
            _, port = self.start_server(mode="offline")
            self.assertEqual(self.request_json(port, "POST", "/v1/claim", self.REEL), (503, {"error": "offline"}))
            _, port = self.start_server(mode="mock")
            status, body = self.request_json(port, "POST", "/v1/claim", self.REEL)
        self.assertEqual((status, body["should_investigate"]), (200, True))
        judge.assert_not_called()

    def test_bad_requests_are_refused_without_repeating_them(self) -> None:
        _, port = self.start_server(mode="live")
        for body in ({"handle": "maker"}, {**self.REEL, "speech": 5}, {**self.REEL, "secret": "x"}):
            status, reply = self.request_json(port, "POST", "/v1/claim", body)
            self.assertEqual((status, reply["error"]), (400, "invalid_payload"))
            self.assertNotIn("secret speech", str(reply))
        self.assertEqual(self.request_json(port, "GET", "/v1/claim")[0], 405)


class TestMockFixtures(unittest.TestCase):
    def test_all_mock_fixtures_have_valid_shape(self) -> None:
        expected_handles = {
            "drinkag1",
            "officialbenshapiro",
            "loganpaul",
            "phrma",
            "heritagefoundation",
            "drdrewpinsky",
            "rudolph2mason",
            "small_bakery_mom",
            "demo_claim_only",
            "demo_tie_and_claim",
            "demo_defensible",
            "demo_half_and_half",
        }
        self.assertEqual(set(MOCK_VERDICTS.keys()), expected_handles)
        for handle, verdict in MOCK_VERDICTS.items():
            with self.subTest(handle=handle):
                for rcpt in verdict.receipts:
                    self.assertTrue(rcpt.url.startswith("https://"))
                    self.assertTrue(rcpt.date.strip())

    def test_lookup_returns_isolated_copy(self) -> None:
        triage = Stage1TriageOutput.model_validate(_make_triage(handle="@OfficialBenShapiro"))
        first = lookup_mock_verdict(triage)
        first.validation_errors.append("mutated")
        second = lookup_mock_verdict(triage)
        self.assertEqual(second.validation_errors, [])


class TestClaimContextConfig(unittest.TestCase):
    """On by default, and it can be turned off to save free allowance."""

    def options(self, argv, env=None, **triage):
        with patch.dict("os.environ", env or {}, clear=True), \
             patch.object(server_app, "_ReframeHTTPServer", side_effect=lambda addr, handler, cfg: cfg), \
             patch("option_c.run_option_c", return_value={"shown": False}), \
             patch("claim_context.run_claim_context",
                   return_value={"outcome": "no_note_needed", "claim_context": None}) as claim:
            cfg = server_app.create_server(**vars(server_app.parse_args(["--mode", "live", *argv])))
            server_app._investigate(Stage1TriageOutput(**_make_triage(**triage)), cfg)
            return claim.call_args.kwargs if claim.called else None

    def test_it_runs_unless_turned_off(self):
        self.assertIsNotNone(self.options([]))
        self.assertIsNone(self.options(["--no-claim-context"]))
        self.assertIsNone(self.options([], {"REFRAME_CLAIM_CONTEXT": "false"}))

    def test_roles_follow_the_tie_roles_unless_set(self):
        args = ["--llm-provider", "gemini", "--research-provider", "groq", "--research-model", "tie-model"]
        options = self.options(args)
        self.assertEqual((options["research_provider"], options["research_model"]), ("groq", "tie-model"))
        self.assertEqual((options["verifier_provider"], options["verifier_model"]), ("gemini", None))
        options = self.options([*args, "--claim-research-provider", "gemini", "--claim-verifier-model", "v"])
        self.assertEqual((options["research_provider"], options["research_model"]), ("gemini", None))
        self.assertEqual((options["verifier_provider"], options["verifier_model"]), ("gemini", "v"))

    def test_roles_can_come_from_the_environment(self):
        options = self.options([], {
            "REFRAME_CLAIM_RESEARCH_PROVIDER": "groq", "REFRAME_CLAIM_RESEARCH_MODEL": "m"})
        self.assertEqual((options["research_provider"], options["research_model"]), ("groq", "m"))


class TestRoleConfig(unittest.TestCase):
    def route(self, argv, env=None):
        # Exercise the full server configuration path without binding a port.
        with patch.dict("os.environ", env or {}, clear=True), \
             patch.object(server_app, "_ReframeHTTPServer", side_effect=lambda addr, handler, cfg: cfg), \
             patch("option_c.run_option_c", return_value={"shown": False}) as runner:
            cfg = server_app.create_server(**vars(server_app.parse_args(["--mode", "live", *argv])))
            server_app._investigate(Stage1TriageOutput(**_make_triage()), cfg)
            runner.assert_called_once()
            return runner.call_args.kwargs

    def test_kimi_does_every_step_without_a_verifier_unless_asked(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(server_app, "run_stage2_combined") as lookup, \
                patch.object(server_app, "_ReframeHTTPServer", side_effect=lambda addr, handler, cfg: cfg):
            for args, checked in (([], False), (["--verify"], True)):
                config = server_app.create_server(**vars(server_app.parse_args(["--mode", "live", *args])))
                server_app._investigate(Stage1TriageOutput(**_make_triage()), config)
                ties, claims = lookup.call_args.kwargs, lookup.call_args.kwargs["claim_options"]
                self.assertEqual({ties["llm_provider"], claims["research_provider"], claims["verifier_provider"]}, {"openrouter"})
                for options in (ties, claims):
                    self.assertEqual(options["research_model"] or server_app.llm.default_model_for("openrouter", "stage2"), server_app.llm.KIMI)
                    self.assertEqual("verify_fn" in options, not checked)

    def test_shared_default_and_legacy_flag(self):
        for args, provider in [([], "openrouter"), (["--llm-provider", "groq"], "groq")]:
            result = self.route(args)
            self.assertEqual(result["research_provider"], provider)
            self.assertEqual(result["verifier_provider"], provider)
            self.assertTrue(result["allow_backup"])

    def test_independent_overrides_and_no_backup(self):
        result = self.route([
            "--research-provider", "groq", "--research-model", "research-id",
            "--verifier-model", "verify-id", "--no-backup",
        ])
        self.assertEqual(result["research_provider"], "groq")
        self.assertEqual(result["research_model"], "research-id")
        self.assertEqual(result["verifier_provider"], "openrouter")
        self.assertEqual(result["verifier_model"], "verify-id")
        self.assertFalse(result["allow_backup"])

    def test_role_flags_override_environment(self):
        result = self.route(["--verifier-model", "override"], {
            "REFRAME_VERIFIER_PROVIDER": "groq", "REFRAME_VERIFIER_MODEL": "old",
        })
        self.assertEqual(result["research_provider"], "openrouter")
        self.assertIsNone(result["research_model"])
        self.assertEqual(result["verifier_provider"], "groq")
        self.assertEqual(result["verifier_model"], "override")

    def test_server_no_cache_flag_bypasses_stage2_cache(self):
        import option_c
        option_c.clear_stage2_cache()
        self.addCleanup(option_c.clear_stage2_cache)
        with patch.dict("os.environ", {}, clear=True), \
             patch.object(server_app, "_ReframeHTTPServer", side_effect=lambda addr, handler, cfg: cfg), \
             patch("option_c.run_option_c", return_value={"shown": False}) as runner:
            cfg = server_app.create_server(**vars(server_app.parse_args(["--mode", "live", "--no-cache"])))
            triage = Stage1TriageOutput(**_make_triage())
            server_app._investigate(triage, cfg)
            server_app._investigate(triage, cfg)
            self.assertEqual(runner.call_count, 2)
            self.assertFalse(runner.call_args.kwargs["use_cache"])

    def test_openrouter_can_run_either_role_with_explicit_model(self):
        for role in ("research", "verifier"):
            flags = [f"--{role}-provider", "openrouter"]
            result = self.route(flags + [f"--{role}-model", "vendor/model"])
            self.assertEqual(result[role + "_provider"], "openrouter")
            self.assertEqual(result[role + "_model"], "vendor/model")

    def test_invalid_environment_provider_rejected(self):
        with patch.dict("os.environ", {"REFRAME_RESEARCH_PROVIDER": "unknown"}), \
             patch("sys.stderr"), self.assertRaises(SystemExit):
            server_app.parse_args([])


class TestBridgeServer(_LiveServerMixin, unittest.TestCase):
    def test_services_endpoint_checks_only_services_with_a_key(self) -> None:
        with patch.object(server_app.llm, "has_key", lambda provider: provider == "groq"), \
                patch.object(server_app.llm, "check_service", return_value="network_refused") as check:
            _, port = self.start_server(mode="live", llm_provider="groq")
            self.assertEqual(self.request_json(port, "GET", "/v1/services"), (200, {"groq": "network_refused"}))
            check.assert_called_once_with("groq")

    def test_services_endpoint_asks_nobody_unless_live(self) -> None:
        with patch.object(server_app.llm, "has_key", return_value=True), patch.object(server_app.llm, "check_service") as check:
            _, port = self.start_server(mode="offline")
            self.assertEqual(self.request_json(port, "GET", "/v1/services"), (200, {}))
            check.assert_not_called()

    def test_health_endpoint(self) -> None:
        _, port = self.start_server(mode="mock", llm_provider="gemini")
        status, data = self.request_json(port, "GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(
            data,
            {
                "ok": True,
                "mode": "mock",
                "llm_provider": "gemini",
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
                "Prime Hydration co-founder",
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
                "Paid by Novo Nordisk",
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

    def test_samples_for_everyone_are_plainly_made_up(self) -> None:
        _, port = self.start_server(mode="mock", sample_everyone=True)
        looks = set()
        for n in range(40):
            _, answer = self.request_json(port, "POST", "/v1/investigate", _make_triage(handle=f"someone_real_{n}"))
            self.assertEqual(answer, self.request_json(port, "POST", "/v1/investigate", _make_triage(handle=f"someone_real_{n}"))[1])
            context = answer["claim_context"]
            shown = [part for part in (answer if answer["level"] else None, context) if part]
            self.assertTrue(shown)
            for part in shown:  # It is next to a real person's name, so nothing may read as a fact about them.
                self.assertRegex(part["badge"], r"^Sample\b")
                self.assertIn("made-up", part["takeaway"])
                self.assertTrue(all(r["url"].startswith("https://example.com/") for r in part["receipts"]))
            looks.add((answer["level"], context and context["finding"]))
        self.assertEqual(len(looks), 4)  # Orange, gray, violet, and orange with violet.
        _, known = self.request_json(port, "POST", "/v1/investigate", _make_triage(handle="demo_claim_only"))
        self.assertEqual(known["claim_context"]["badge"], "Little detox research")
        with self.assertRaises(ValueError):
            server_app.create_server("127.0.0.1", 0, mode="live", sample_everyone=True)

    def test_mock_mode_l0_cases(self) -> None:
        _, port = self.start_server(mode="mock")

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

    def test_offline_mode_returns_clean_l0(self) -> None:
        _, port = self.start_server(mode="offline", no_cache=True)

        status, data = self.request_json(port, "POST", "/v1/investigate", _make_triage())
        self.assertEqual(status, 200)
        self.assertEqual(data["level"], 0)
        self.assertIsNone(data["badge"])
        self.assertEqual(data["takeaway"], "")
        self.assertEqual(data["validation_errors"], [])

        status, data = self.request_json(
            port,
            "POST",
            "/v1/investigate",
            _make_triage(trigger_reason="manual_tap"),
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["level"], 0)
        self.assertEqual(data["takeaway"], MANUAL_TAP_EMPTY_TAKEAWAY)
        self.assertEqual(data["validation_errors"], [])

    def test_both_lookups_failing_is_logged_without_saying_who(self) -> None:
        _, port = self.start_server(mode="live", no_cache=True)
        boom = RuntimeError("boom @secretcreator")
        with patch("option_c.run_option_c", side_effect=boom), \
                patch("claim_context.run_claim_context", side_effect=boom), patch("builtins.print") as log:
            _, data = self.request_json(port, "POST", "/v1/investigate", _make_triage(handle="secretcreator"))
        self.assertIn("stage2_error:RuntimeError", data["validation_errors"])
        logged = " ".join(str(call.args[0]) for call in log.call_args_list)
        self.assertIn("claim_context_error:RuntimeError", logged)
        self.assertNotIn("secretcreator", logged)

    def test_live_mode_uses_option_c_and_handles_errors_safely(self) -> None:
        _, port = self.start_server(mode="live", no_cache=True, llm_provider="gemini", claim_context=False)

        approved = Stage2Verdict(
            level=3,
            badge="Clean energy funder",
            takeaway="Example Org funded clean energy research in 2025.",
            receipts=[
                Receipt(
                    title="Example Org",
                    source_type="web",
                    url="https://example.org/report",
                    date="2025",
                    detail="Verified on page.",
                )
            ],
            tie_category="ownership_equity",
            gate2_relevant=True,
            identity_resolved=True,
            validation_errors=[],
        )

        with patch.object(server_app, "run_stage2_verdict", return_value=approved) as mock_run:
            status, data = self.request_json(port, "POST", "/v1/investigate", _make_triage())
            self.assertEqual(status, 200)
            mock_run.assert_called_once()
            self.assertEqual(data["level"], 3)
            self.assertEqual(data["badge"], "Clean energy funder")
            self.assertEqual(data["validation_errors"], [])

        # A failed lookup logs only exception type, never the creator handle.
        with patch.object(server_app, "run_stage2_verdict", side_effect=RuntimeError("boom @secretcreator")), \
                patch("builtins.print") as log:
            status, data = self.request_json(port, "POST", "/v1/investigate", _make_triage(handle="secretcreator"))
        self.assertEqual(status, 200)
        self.assertEqual(data["level"], 0)
        self.assertIsNone(data["badge"])
        self.assertEqual(data["validation_errors"], ["stage2_error:RuntimeError"])
        logged = " ".join(str(call.args[0]) for call in log.call_args_list)
        self.assertIn("lookup failed: RuntimeError", logged)
        self.assertNotIn("secretcreator", logged)

        # Manual tap failure still preserves the disclaimer with stage2_error marker.
        with patch.object(server_app, "run_stage2_verdict", side_effect=RuntimeError("boom")):
            status, data = self.request_json(
                port,
                "POST",
                "/v1/investigate",
                _make_triage(trigger_reason="manual_tap"),
            )
            self.assertEqual(status, 200)
            self.assertEqual(data["level"], 0)
            self.assertEqual(data["takeaway"], MANUAL_TAP_EMPTY_TAKEAWAY)
            self.assertEqual(data["validation_errors"], ["stage2_error:RuntimeError"])

    def test_android_may_still_send_a_summary(self) -> None:
        _, port = self.start_server(mode="mock")
        with_summary = _make_triage(transcript_summary="Speaker promotes routine blood tests.")
        status, data = self.request_json(port, "POST", "/v1/investigate", with_summary)
        self.assertEqual(status, 200)

        too_long = _make_triage(transcript_summary="x" * 601)
        status, data = self.request_json(port, "POST", "/v1/investigate", too_long)
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "invalid_payload")

    def test_request_validation_and_size_limit(self) -> None:
        _, port = self.start_server(mode="mock")

        oversized = b" " * (server_app.MAX_BODY_BYTES + 1)
        status, data = self.request_json(port, "POST", "/v1/investigate", oversized)
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "payload_too_large")

        status, data = self.request_json(port, "POST", "/v1/investigate", b"{not json")
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "invalid_json")

        status, data = self.request_json(port, "POST", "/v1/investigate", b"[1, 2, 3]")
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "json_object_required")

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

        status, data = self.request_json(
            port,
            "POST",
            "/v1/investigate",
            b"{}",
            headers={"Content-Length": "abc"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "invalid_content_length")

        status, data = self.request_json(port, "POST", "/v1/investigate", {"handle": "x"})
        self.assertEqual(status, 400)
        self.assertEqual(data.get("error"), "invalid_payload")


class CatalogTests(unittest.TestCase):
    def test_environment(self):
        with patch.dict("os.environ", {
            "REFRAME_VERIFIER_PROVIDER": "openrouter",
            "REFRAME_VERIFIER_MODEL": "@qwen",
            "REFRAME_ALLOW_BACKUP": "0",
        }, clear=True):
            args = server_app.parse_args([])
            self.assertEqual(args.verifier_model, "qwen/qwen3.5-flash-02-23")
            self.assertFalse(args.allow_backup)
            self.assertIsNone(server_app.parse_args(["--verifier-provider", "groq"]).verifier_model)
            with self.assertRaises(SystemExit):
                server_app.parse_args(["--verifier-model", "@typo"])


if __name__ == "__main__":
    unittest.main()
