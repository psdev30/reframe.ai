"""Sandbox mode (PRA-161): free models only, and both caps hold. Nothing here uses a network."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

_SERVER_DIR = Path(__file__).resolve().parents[1]
_PIPELINE_DIR = _SERVER_DIR.parents[1] / "spikes" / "claim-first-pipeline"
for _p in (str(_SERVER_DIR), str(_SERVER_DIR / "tests"), str(_PIPELINE_DIR), str(_PIPELINE_DIR / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import httpx2  # noqa: E402

import app as server_app  # noqa: E402
import llm  # noqa: E402
import more_sandbox  # noqa: E402
import sandbox  # noqa: E402
import web_search  # noqa: E402
from fake_http import answering  # noqa: E402
from test_server import _LiveServerMixin, _make_triage  # noqa: E402

KEYS = {"OPENROUTER_API_KEY": "paid", "GEMINI_API_KEY": "g", "GROQ_API_KEY": "q", "EXA_API_KEY": "e"}
REEL = {"handle": "a", "name": "A", "caption": "secret caption", "speech": "secret speech"}
NO_CLAIM = {"unserious": "no", "only_an_ad": "no", "claims": [], "pushing": "neither", "matters": "no"}


def reply(message: dict) -> httpx2.Response:
    return httpx2.Response(200, json={
        "id": "1", "object": "chat.completion", "created": 1, "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", **message}}]})


def a_call(name: str, arguments: dict) -> httpx2.Response:
    return reply({"content": "", "tool_calls": [
        {"id": "1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}]})


class _SandboxTest(_LiveServerMixin, unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.counts = Path(folder.name) / "counts.json"
        for started in (patch.object(sandbox, "COUNTS", self.counts), patch.object(sandbox, "session", None),
                        patch.dict(os.environ, KEYS)):
            started.start()
            self.addCleanup(started.stop)
        for name in [n for n in os.environ if n.startswith("REFRAME_") or n == "GEMINI_LIVE_API_KEY"]:
            del os.environ[name]

    def claim(self, port: int, visit: uuid.UUID | None) -> tuple[int, dict]:
        return self.request_json(port, "POST", "/v1/claim", {**REEL, **({"visit": str(visit)} if visit else {})})


class NeverPaid(_SandboxTest):
    def test_no_request_reaches_openrouter_even_when_every_free_model_fails(self) -> None:
        for status in (429, 500):
            asked: list[str] = []

            def refuse(request: httpx2.Request) -> httpx2.Response:
                asked.append(request.url.host)
                return httpx2.Response(status, json={"error": {"message": "no"}})

            _, port = self.start_server(mode="sandbox")
            with answering(refuse):
                self.assertEqual(self.claim(port, uuid.uuid4())[0], 503)
                _, verdict = self.request_json(port, "POST", "/v1/investigate", _make_triage(visit=str(uuid.uuid4())))
                self.request_json(port, "GET", "/v1/services")
            self.assertTrue(verdict["validation_errors"])
            self.assertEqual(set(asked), {"generativelanguage.googleapis.com", "api.groq.com"})

    def test_a_whole_lookup_uses_only_free_models_and_the_verifier(self) -> None:
        asked: list[tuple[str, str]] = []
        tools_offered: set[str] = set()

        def model(request: httpx2.Request) -> httpx2.Response:
            body = json.loads(request.content)
            asked.append((request.url.host, body["model"]))
            tools = {t["function"]["name"] for t in body.get("tools", [])}
            tools_offered.update(tools)
            if not tools:
                return reply({"content": json.dumps({"claim": 1, "strength": "direct"})})
            if "submit_verification" in tools:
                return a_call("submit_verification", {"supported": False, "reason": "no", "details": [], "verified_urls": []})
            if not any(m["role"] == "tool" for m in body["messages"]):
                return a_call("web_search", {"query": "Acme founder"})
            if "submit_claim_context" in tools:
                return a_call("submit_claim_context", {"decision": "no_note_needed"})
            return a_call("submit_finding", {
                "level": 2, "badge": "Acme founder", "takeaway": "They founded Acme.", "identity_resolved": True,
                "gate2_relevant": True, "tie_category": "paid_sponsorship",
                "receipts": [{"url": "https://example.org/a", "title": "A"}]})

        page = SimpleNamespace(url="https://example.org/a", title="A", highlights=["They founded Acme."])
        _, port = self.start_server(mode="sandbox", llm_provider="openrouter", research_provider="openrouter",
                                    research_model=llm.KIMI, verifier_provider="openrouter", claim_research_provider="openrouter")
        opened = {"ok": True, "url": page.url, "status": 200, "source": "live_fetch", "title": "A", "text": "They founded Acme."}
        with answering(model), patch.object(web_search, "Exa") as exa, \
                patch.object(server_app.verifier, "fetch_url", return_value=opened):
            exa.return_value.search.return_value = SimpleNamespace(results=[page])
            self.request_json(port, "POST", "/v1/investigate", _make_triage(visit=str(uuid.uuid4())))
        self.assertTrue(asked)
        self.assertEqual({host for host, _ in asked}, {"generativelanguage.googleapis.com"})
        self.assertEqual({name for _, name in asked}, {"gemini-3.5-flash-lite"})
        self.assertIn("submit_verification", tools_offered)

    def test_every_model_call_is_blocked_at_the_last_step(self) -> None:
        sandbox.start()
        with answering(AssertionError("sent")):
            for provider, model in (("openrouter", llm.KIMI), ("openrouter", "deepseek/deepseek-v4.1-flash-1214"),
                                    ("gemini", "gemini-3.5-pro"), ("groq", "some/paid-model")):
                with self.assertRaises(llm.PaidModelError):
                    llm.chat_json(provider, model, [])
                with self.assertRaises(RuntimeError):
                    llm.chat_with_tools(provider, model, [], [])

    def test_live_still_uses_openrouter_and_counts_nothing(self) -> None:
        asked: list[str] = []

        def model(request: httpx2.Request) -> httpx2.Response:
            asked.append(f"{request.url.host} {json.loads(request.content)['model']}")
            return reply({"content": json.dumps(NO_CLAIM)})

        _, port = self.start_server(mode="live")
        with answering(model):
            for _ in range(sandbox.MAX_REELS + 5):
                self.assertEqual(self.claim(port, uuid.uuid4())[0], 200)
        self.assertEqual(set(asked), {"openrouter.ai deepseek/deepseek-v4.1-flash-1214"})
        self.assertFalse(self.counts.exists())


class Caps(_SandboxTest):
    def serve(self) -> int:
        _, port = self.start_server(mode="sandbox")
        judge = patch.object(server_app.stage1, "judge", return_value={"should_investigate": False, "why": "no claim"})
        self.judge = judge.start()
        self.addCleanup(judge.stop)
        return port

    def test_it_stops_at_50_reels_and_repeat_checks_are_free(self) -> None:
        port = self.serve()
        reels = [uuid.uuid4() for _ in range(50)]
        for visit in reels:
            for _ in range(2):
                self.assertEqual(self.claim(port, visit)[0], 200)
        calls = self.judge.call_count
        with redirect_stdout(io.StringIO()) as printed:
            for visit in (uuid.uuid4(), None):
                self.assertEqual(self.claim(port, visit), (503, {"error": "SandboxReelLimit"}))
        self.assertEqual(printed.getvalue().count("more_sandbox.py"), 1)
        self.assertEqual(self.judge.call_count, calls)
        self.assertEqual(self.claim(port, reels[-1])[0], 200)  # The Reel they are still on.
        with patch.object(server_app, "run_stage2_combined") as lookup:
            _, verdict = self.request_json(port, "POST", "/v1/investigate", _make_triage(visit=str(uuid.uuid4())))
            lookup.assert_not_called()
        self.assertEqual(verdict["validation_errors"], ["stage2_error:SandboxReelLimit"])

    def test_a_restart_does_not_reset_the_count(self) -> None:
        port = self.serve()
        for _ in range(50):
            self.claim(port, uuid.uuid4())
        _, second = self.start_server(mode="sandbox")
        self.assertEqual(self.claim(second, uuid.uuid4())[0], 503)

    def test_it_stops_at_200_searches_and_then_starts_nothing(self) -> None:
        port = self.serve()
        visit = uuid.uuid4()
        self.claim(port, visit)
        with patch.object(web_search, "Exa") as exa:
            exa.return_value.search.side_effect = OSError  # A failed search may still be billed, so it counts.
            for _ in range(200):
                with self.assertRaises(web_search.SearchError):
                    web_search.search("q")
            with self.assertRaises(sandbox.SandboxSearchLimit):
                web_search.search("q")
            self.assertEqual(exa.return_value.search.call_count, 200)
        for reel in (visit, uuid.uuid4()):
            self.assertEqual(self.claim(port, reel), (503, {"error": "SandboxSearchLimit"}))

    def test_a_lookup_that_runs_out_of_searches_stops_and_says_so(self) -> None:
        port = self.serve()
        self.counts.write_text('{"reels": 1, "searches": 199}')

        def model(request: httpx2.Request) -> httpx2.Response:
            body = json.loads(request.content)
            turn = sum(m["role"] == "tool" for m in body["messages"])
            return a_call("web_search", {"query": f"Acme {turn}"})

        with answering(model), patch.object(web_search, "Exa") as exa:
            exa.return_value.search.return_value = SimpleNamespace(results=[])
            _, verdict = self.request_json(port, "POST", "/v1/investigate", _make_triage(visit=str(uuid.uuid4())))
        self.assertEqual(exa.return_value.search.call_count, 1)
        self.assertIn("stage2_error:SandboxSearchLimit", verdict["validation_errors"])
        self.assertEqual(verdict["level"], 0)

    def test_searches_at_the_same_time_cannot_pass_the_cap(self) -> None:
        sandbox.start()
        self.counts.write_text('{"reels": 1, "searches": 190}')
        taken = []

        def take() -> None:
            try:
                sandbox.take_search()
                taken.append(1)
            except sandbox.SandboxSearchLimit:
                pass

        threads = [threading.Thread(target=take) for _ in range(30)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(taken), 10)

    def test_a_damaged_count_stops_everything(self) -> None:
        port = self.serve()
        for text in ("{", "[]", '{"reels": "1", "searches": 0}', '{"reels": -5, "searches": 0}', '{"reels": 1}'):
            self.counts.write_text(text)
            self.assertEqual(self.claim(port, uuid.uuid4()), (503, {"error": "SandboxCountError"}), text)

    def test_the_count_holds_nothing_about_the_reels(self) -> None:
        self.claim(self.serve(), uuid.uuid4())
        self.assertEqual(json.loads(self.counts.read_text()), {"reels": 1, "searches": 0})


class Approval(_SandboxTest):
    def run_it(self, typed: str, terminal: bool = True) -> int:
        with patch.object(sys, "stdin", SimpleNamespace(isatty=lambda: terminal)), \
                patch("builtins.input", return_value=typed), redirect_stdout(io.StringIO()) as self.printed, \
                redirect_stderr(io.StringIO()):
            return more_sandbox.main()

    def test_only_the_typed_phrase_in_a_terminal_gives_more(self) -> None:
        used = '{"reels": 50, "searches": 120}'
        self.counts.write_text(used)
        for typed, terminal in (("yes", True), ("", True), (more_sandbox.PHRASE, False)):
            self.assertEqual(self.run_it(typed, terminal), 1)
            self.assertEqual(self.counts.read_text(), used)
        self.assertEqual(self.run_it(more_sandbox.PHRASE), 0)
        self.assertIn("50 of 50", self.printed.getvalue())
        self.assertEqual(json.loads(self.counts.read_text()), {"reels": 0, "searches": 0})

    def test_a_running_server_carries_on_after_approval(self) -> None:
        _, port = self.start_server(mode="sandbox")
        self.counts.write_text('{"reels": 50, "searches": 0}')
        with patch.object(server_app.stage1, "judge", return_value={"should_investigate": False, "why": "no claim"}):
            self.assertEqual(self.claim(port, uuid.uuid4())[0], 503)
            self.run_it(more_sandbox.PHRASE)
            self.assertEqual(self.claim(port, uuid.uuid4())[0], 200)


class Setting(_SandboxTest):
    def test_the_server_is_free_unless_told_otherwise(self) -> None:
        for old_setting in ("", "live", "sandbox"):
            with patch.dict(os.environ, REFRAME_MODE=old_setting):
                self.assertEqual(server_app.parse_args([]).mode, "mock")
                self.assertEqual(server_app.parse_args(["--mode", "live"]).mode, "live")

    def test_each_mode_has_its_own_label_in_langfuse(self) -> None:
        import langfuse
        for mode, by_hand, label in (("sandbox", "", "sandbox"), ("live", "", "live"), ("live", "test", "test"), ("sandbox", "test", "sandbox")):
            with patch.object(server_app.monitoring, "_langfuse", None), patch.object(langfuse, "Langfuse") as client, \
                    patch("opentelemetry.instrumentation.threading.ThreadingInstrumentor"), \
                    patch.dict(os.environ, LANGFUSE_PUBLIC_KEY="p", LANGFUSE_SECRET_KEY="s", LANGFUSE_TRACING_ENVIRONMENT=by_hand):
                self.assertTrue(server_app.start_monitoring(mode))
            self.assertEqual(client.call_args.kwargs.get("environment"), label)

    def bash(self, script: str, home: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", "-c", f'set -euo pipefail; source "{_SERVER_DIR}/mode.sh"; {script}'],
                              env={"PATH": os.environ["PATH"], "HOME": home, **env}, capture_output=True, text=True, timeout=30)

    def test_one_option_picks_the_mode_and_sample_is_the_default(self) -> None:
        for options, expected in (
                ("", "sample"), ("--sample", "sample"), ("--sandbox", "sandbox"), ("--live", "live"), ("--live --live", "live"),
                ("--live --sandbox", None), ("--sample --live", None), ("--mock", None)):
            ran = self.bash(f'for option in {options}; do mode_option "$option"; done; asked_mode', "/nonexistent")
            with self.subTest(options=options):
                self.assertEqual((ran.returncode == 0, ran.stdout.strip()), (expected is not None, expected or ""))
                self.assertTrue(expected or "Nothing was started" in ran.stderr)
        self.assertNotEqual(self.bash("mode_option --log", "/nonexistent").returncode, 0)

    def test_an_old_sandbox_setting_never_turns_into_paid_lookups(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            settings = Path(home) / ".reframe.env"
            for in_file, in_shell, option, fine in (
                    ("sandbox", None, "--live", False), (None, "sandbox", "--live", False), ("live", None, "--live", True),
                    (None, None, "--live", True), ("sandbox", None, "--sandbox", True), ("sandbox", None, "--sample", True)):
                settings.write_text(f"export REFRAME_MODE={in_file}\n" if in_file else "")
                ran = self.bash(f"mode_option {option}; asked_mode", home, **({"REFRAME_MODE": in_shell} if in_shell else {}))
                with self.subTest(in_file=in_file, in_shell=in_shell, option=option):
                    self.assertEqual(ran.returncode == 0, fine, ran.stderr)
                    self.assertTrue(fine or "REFRAME_MODE" in ran.stderr)

    def test_each_mode_needs_its_own_keys(self) -> None:
        for mode, keys, expected in (
                ("sample", set(), "mock"),
                ("live", {"EXA_API_KEY", "OPENROUTER_API_KEY"}, "live"), ("live", {"EXA_API_KEY", "GEMINI_API_KEY"}, "offline"),
                ("sandbox", {"EXA_API_KEY", "GROQ_API_KEY"}, "sandbox"), ("sandbox", {"EXA_API_KEY", "GEMINI_API_KEY"}, "sandbox"),
                ("sandbox", {"EXA_API_KEY", "OPENROUTER_API_KEY"}, "offline"), ("sandbox", {"GROQ_API_KEY"}, "offline")):
            ran = self.bash(f"server_mode {mode}", "/nonexistent", **dict.fromkeys(keys, "k"))
            self.assertEqual(ran.stdout.strip(), expected, (mode, keys, ran.stderr))

    def test_a_server_already_running_in_the_other_mode_stops_the_launch(self) -> None:
        class Health(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                body = json.dumps({"ok": True, "mode": self.server.mode}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: object) -> None:
                pass

        running = HTTPServer(("127.0.0.1", 0), Health)
        threading.Thread(target=running.serve_forever, daemon=True).start()
        self.addCleanup(running.server_close)
        self.addCleanup(running.shutdown)
        url = f"http://127.0.0.1:{running.server_address[1]}"
        for asked, found, fine in (("sandbox", "live", False), ("live", "sandbox", False), ("sandbox", "sandbox", True),
                                   ("live", "live", True), ("live", "mock", False), ("sandbox", "mock", False),
                                   ("sample", "mock", True), ("sample", "offline", True),
                                   ("sample", "live", False), ("sample", "sandbox", False)):
            running.mode = found
            self.assertEqual(self.bash(f"no_other_mode {asked} {url}", "/nonexistent").returncode == 0, fine, (asked, found))
        self.assertEqual(self.bash("no_other_mode sandbox http://127.0.0.1:9", "/nonexistent").returncode, 0)


if __name__ == "__main__":
    unittest.main()
