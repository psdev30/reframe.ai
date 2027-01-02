"""Local Python Stage 2 HTTP bridge for Reframe.

Serves with Python stdlib (`http.server.ThreadingHTTPServer`) and `pydantic`,
running the Option C researcher and accuracy-only Verifier Agent from
`spikes/claim-first-pipeline/`.

Privacy boundary:
- `/v1/claim` and `/v1/investigate` receive a Reel's caption and speech, pass them to the
  models and forget them. They are never logged, stored here or searched for.
- Performs zero watch-history persistence and logs only method, path, status,
  and latency (never handles, display names, or queries).
- With Langfuse keys set, sends Langfuse every step of a check or lookup in full, with the caption,
  speech and every prompt. Never keys or error messages (see `monitoring.py`, D164).
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
import json
import select
import socket
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError

_SERVER_DIR = Path(__file__).resolve().parent
_PIPELINE_DIR = _SERVER_DIR.parents[1] / "spikes" / "claim-first-pipeline"
if str(_PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_DIR))

import llm  # noqa: E402
import monitoring  # noqa: E402
import sandbox  # noqa: E402
import stage1  # noqa: E402
import verifier  # noqa: E402
from llm import LLMProvider  # noqa: E402
from combined import run_stage2_combined  # noqa: E402
from option_c import add_claim_role_arguments, add_role_arguments, parse_role_args, run_stage2_verdict  # noqa: E402
from schemas import Stage1TriageOutput, Stage2Verdict  # noqa: E402

try:
    from .mock_fixtures import lookup_mock_verdict, make_empty_verdict
except ImportError:
    from mock_fixtures import lookup_mock_verdict, make_empty_verdict

ServerMode = Literal["live", "sandbox", "offline", "mock"]
LOOKS_UP = ("live", "sandbox")

MAX_BODY_BYTES = 65536


class Reel(BaseModel):
    """What the app sends for a claim check."""

    model_config = ConfigDict(extra="forbid")

    handle: StrictStr
    name: StrictStr
    caption: StrictStr
    speech: StrictStr
    visit: UUID | None = None  # A random ID for this viewing of the Reel. For monitoring only.
    seconds_in: int | None = Field(default=None, ge=0)  # Since the Reel appeared. For monitoring only.


FINDINGS_AS_THEY_COME = "application/x-ndjson"

SAMPLE_CLAIM = {"should_investigate": True, "why": "sample", "domain": "general_claim",
                "claim_query": "sample claim", "mentioned_entities": []}


@dataclass(frozen=True)
class ServerConfig:
    """Immutable runtime configuration attached to the HTTP server instance."""

    mode: ServerMode = "live"
    llm_provider: LLMProvider = "openrouter"
    no_cache: bool = False
    log_requests: bool = True
    research_provider: LLMProvider | None = None
    research_model: str | None = None
    verifier_provider: LLMProvider | None = None
    verifier_model: str | None = None
    allow_backup: bool = True
    verify: bool = False  # Kimi works alone (D148).
    claim_context: bool = True
    claim_research_provider: LLMProvider | None = None
    claim_research_model: str | None = None
    claim_verifier_provider: LLMProvider | None = None
    claim_verifier_model: str | None = None
    sample_everyone: bool = False

    def unverified(self) -> dict[str, Any]:
        return {} if self.verify else {"verify_fn": verifier.no_verifier}

    def claim_options(self) -> dict[str, Any]:
        return {
            "research_provider": self.claim_research_provider or self.research_provider or self.llm_provider,
            "research_model": self.claim_research_model,
            "verifier_provider": self.claim_verifier_provider or self.verifier_provider or self.llm_provider,
            "verifier_model": self.claim_verifier_model,
            **self.unverified(),
        }


class _ReframeHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        config: ServerConfig,
    ) -> None:
        self.config = config
        super().__init__(server_address, handler_cls)


def _format_validation_error(exc: ValidationError) -> str:
    """Format concise schema errors without echoing raw user input values."""
    parts: list[str] = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(x) for x in err.get("loc", ())) or "<root>"
        msg = str(err.get("msg", "invalid value"))
        parts.append(f"{loc}: {msg}")
    return "; ".join(parts) or "schema validation failed"


def _lookup_outcome(verdict: Stage2Verdict) -> str:
    if verdict.level > 0 or verdict.claim_context is not None:
        return "shown"
    return "failed" if any(e.startswith("stage2_error:") for e in verdict.validation_errors) else "nothing"


def _still_connected(connection: socket.socket) -> bool:
    """Whether the app is still waiting for the answer. It closes the connection when the viewer swipes away."""
    try:
        waiting, _, _ = select.select([connection], [], [], 0)
        return not waiting or connection.recv(1, socket.MSG_PEEK) != b""
    except (OSError, ValueError):  # Already closed on our side, so the answer has been sent.
        return False


_told: type[Exception] | None = None  # The last sandbox stop that was printed, so a stop is not repeated every few seconds.


def _admit(visit: UUID | None) -> None:
    """Raises if sandbox mode may not start work on this Reel. Does nothing in the other modes."""
    global _told
    try:
        sandbox.admit(visit)
    except sandbox.SandboxStop as exc:
        if _told is not type(exc):
            _told = type(exc)
            why = {
                sandbox.SandboxReelLimit: f"all {sandbox.MAX_REELS} Reels are used",
                sandbox.SandboxSearchLimit: f"all {sandbox.MAX_SEARCHES} web searches are used",
            }.get(type(exc), f"the count in {sandbox.COUNTS} cannot be read or saved")
            print(f"Sandbox stopped: {why}. To allow more, the owner runs: python3 mvp/server/more_sandbox.py", flush=True)
        raise
    _told = None


def _investigate(
    triage: Stage1TriageOutput, config: ServerConfig, viewer_is_there: Callable[[], bool] = lambda: True,
    on_first: Callable[[Stage2Verdict], None] | None = None,
) -> Stage2Verdict:
    if not triage.should_investigate:
        return make_empty_verdict(manual_tap=False, identity_resolved=False)

    manual_tap = triage.trigger_reason == "manual_tap"
    try:
        if config.mode == "mock":
            return lookup_mock_verdict(triage, config.sample_everyone)
        if config.mode == "offline":
            return make_empty_verdict(manual_tap=manual_tap, identity_resolved=False)
        _admit(triage.visit)
        lookup = run_stage2_verdict
        if config.claim_context:
            lookup = partial(run_stage2_combined, claim_options=config.claim_options(), viewer_is_there=viewer_is_there,
                             on_first=on_first)
        with monitoring.visit(triage.visit, triage.seconds_in), monitoring.step("chain", "lookup") as step:
            step.show(input={"handle": triage.handle, "name": triage.display_name, "topic": triage.domain,
                             "claims": list(triage.numbered_claims.values()), "names": triage.mentioned_entities,
                             "caption": triage.caption, "speech": triage.speech})
            verdict = lookup(
                triage,
                llm_provider=config.llm_provider,
                use_cache=not config.no_cache,
                wait_for_quota=False,  # Someone is watching the Reel right now.
                research_provider=config.research_provider,
                research_model=config.research_model,
                verifier_provider=config.verifier_provider,
                verifier_model=config.verifier_model,
                allow_backup=config.allow_backup,
                **config.unverified(),
            )
            step.show(output=verdict.model_dump(mode="json"))
            step.note(
                outcome=_lookup_outcome(verdict) if viewer_is_there() else "left",
                hit_deadline="yes" if any(e.endswith("_error:TimeoutError") for e in verdict.validation_errors) else "no",
            )
        if verdict.validation_errors:  # The kind of error only, never what was looked up.
            print("lookup failed: " + ", ".join(verdict.validation_errors), flush=True)
        return verdict
    except Exception as exc:  # Fail safe to L0 rather than 500 during live scrolling.
        # The type only: the message could contain what was looked up.
        print(f"lookup failed: {type(exc).__name__}", flush=True)
        safe = make_empty_verdict(manual_tap=manual_tap, identity_resolved=False)
        safe.validation_errors = [f"stage2_error:{type(exc).__name__}"]
        return safe


def _check_claim(reel: Reel, config: ServerConfig) -> tuple[int, dict[str, Any]]:
    if config.mode == "mock":
        return 200, SAMPLE_CLAIM
    if config.mode == "offline":
        return 503, {"error": "offline"}
    try:
        _admit(reel.visit)
        with monitoring.visit(reel.visit, reel.seconds_in):
            return 200, stage1.judge(
                **reel.model_dump(exclude={"visit", "seconds_in"}), allow_backup=config.allow_backup)
    except Exception as exc:
        # The type only: the message could contain what was said.
        print(f"claim check failed: {type(exc).__name__}", flush=True)
        return 503, {"error": type(exc).__name__}


def _check_services(config: ServerConfig) -> dict[str, str]:
    """Whether each model service we have a key for can be reached from this network."""
    if config.mode not in LOOKS_UP:
        return {}
    selected = [stage1.models()[0][0], config.research_provider or config.llm_provider, config.verifier_provider or config.llm_provider]
    if config.claim_context:
        options = config.claim_options()
        selected += [options["research_provider"], options["verifier_provider"]]
    candidates = dict.fromkeys(p for role in selected for p in llm.provider_order(role, config.allow_backup))
    providers = [p for p in candidates if llm.has_key(p)]
    with ThreadPoolExecutor() as pool:
        return dict(zip(providers, pool.map(llm.check_service, providers)))


def _from_a_website(headers: Any) -> bool:
    """Whether a web page sent this. Any site open in a browser can reach this computer, and lookups can cost money.

    Browsers say which site asks (Origin). Our apps never send that. A site can also point its own name at this computer,
    which makes the browser think that we are the site, so only a number address or localhost is accepted as our name."""
    if headers.get("Origin") is not None:
        return True
    try:
        name = urlsplit(f"//{headers.get('Host', '')}").hostname or ""
        return name != "localhost" and not ip_address(name)
    except ValueError:
        return True


class _BridgeHandler(BaseHTTPRequestHandler):
    server: _ReframeHTTPServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Suppress stdlib request logs; we emit minimal privacy-safe lines in _log_line.
        return

    def _log_line(self, method: str, path: str, status: int, start: float) -> None:
        if not self.server.config.log_requests:
            return
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        print(f"{method} {path} {status} {elapsed_ms:.1f}ms", flush=True)

    def _send_json(self, status: int, payload: dict[str, Any], *, close: bool = False) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if close:
            self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _refuse_website(self) -> int:
        self._send_json(403, {"error": "not_for_websites"}, close=True)
        return 403

    def _read_json_object(self) -> tuple[dict[str, Any] | None, tuple[int, dict[str, Any]] | None]:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            return None, (400, {"error": "missing_content_length"})
        try:
            content_length = int(raw_len.strip())
        except ValueError:
            return None, (400, {"error": "invalid_content_length"})
        if content_length < 0:
            return None, (400, {"error": "invalid_content_length"})
        if content_length > MAX_BODY_BYTES:
            return None, (400, {"error": "payload_too_large"})

        raw_body = self.rfile.read(content_length)
        if len(raw_body) != content_length:
            return None, (400, {"error": "incomplete_body"})

        try:
            data = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            return None, (400, {"error": "invalid_json"})

        if not isinstance(data, dict):
            return None, (400, {"error": "json_object_required"})
        return data, None

    def do_GET(self) -> None:  # noqa: N802
        start = time.perf_counter()
        path = urlsplit(self.path).path
        status = 404
        try:
            if _from_a_website(self.headers):
                status = self._refuse_website()
            elif path == "/health":
                cfg = self.server.config
                status = 200
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "mode": cfg.mode,
                        "llm_provider": cfg.llm_provider,
                    },
                )
            elif path == "/v1/services":
                status = 200
                self._send_json(200, _check_services(self.server.config))
            elif path in {"/v1/claim", "/v1/investigate"}:
                status = 405
                self._send_json(405, {"error": "method_not_allowed"})
            else:
                status = 404
                self._send_json(404, {"error": "not_found"})
        finally:
            self._log_line("GET", path, status, start)

    def do_POST(self) -> None:  # noqa: N802
        start = time.perf_counter()
        path = urlsplit(self.path).path
        status = 404
        try:
            if _from_a_website(self.headers):
                status = self._refuse_website()
            elif path == "/v1/investigate":
                status = self._handle_investigate()
            elif path == "/v1/claim":
                status = self._handle_claim()
            elif path == "/health":
                status = 405
                self._send_json(405, {"error": "method_not_allowed"})
            else:
                status = 404
                self._send_json(404, {"error": "not_found"})
        finally:
            self._log_line("POST", path, status, start)

    def _handle_claim(self) -> int:
        data, answer = self._read_json_object()
        if answer is None:
            try:
                answer = _check_claim(Reel.model_validate(data), self.server.config)
            except ValidationError as exc:
                answer = 400, {"error": "invalid_payload", "detail": _format_validation_error(exc)}
        status, payload = answer
        self._send_json(status, payload, close=payload.get("error") == "payload_too_large")
        return status

    def _handle_investigate(self) -> int:
        data, err = self._read_json_object()
        if err is not None:
            code, payload = err
            self._send_json(code, payload, close=(payload.get("error") == "payload_too_large"))
            return code
        assert data is not None

        try:
            triage = Stage1TriageOutput.model_validate(data)
        except ValidationError as exc:
            self._send_json(
                400,
                {"error": "invalid_payload", "detail": _format_validation_error(exc)},
            )
            return 400

        viewer_is_there = partial(_still_connected, self.connection)
        started = False

        def send_first(first: Stage2Verdict) -> None:
            """One finding on its own line. A line break means that another answer follows."""
            nonlocal started
            started = True
            try:
                self.send_response(200)
                self.send_header("Content-Type", f"{FINDINGS_AS_THEY_COME}; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")  # The end of the answer is the end of the connection.
                self.end_headers()
                self.wfile.write(json.dumps(first.model_dump(mode="json"), ensure_ascii=False).encode() + b"\n")
                self.wfile.flush()
            except OSError:
                pass  # They swiped away. viewer_is_there will say so.

        # Only an app that asks for it gets two answers.
        wants_first = FINDINGS_AS_THEY_COME in self.headers.get("Accept", "")
        verdict = _investigate(triage, self.server.config, viewer_is_there, send_first if wants_first else None)
        if not viewer_is_there():
            self.close_connection = True
            return 499  # Nobody is left to answer. The number nginx logs for this.
        if started:
            self.close_connection = True
            self.wfile.write(json.dumps(verdict.model_dump(mode="json"), ensure_ascii=False).encode())
        else:
            self._send_json(200, verdict.model_dump(mode="json"))
        return 200


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    mode: ServerMode = "live",
    llm_provider: LLMProvider = "openrouter",
    no_cache: bool = False,
    log_requests: bool = True,
    *,
    research_provider: LLMProvider | None = None,
    research_model: str | None = None,
    verifier_provider: LLMProvider | None = None,
    verifier_model: str | None = None,
    allow_backup: bool = True,
    **claim_settings: Any,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer ready to serve or test."""
    if claim_settings.get("sample_everyone") and mode != "mock":
        raise ValueError("Samples are only for mock mode")
    if mode == "sandbox":
        # Its models are fixed, so settings meant for live cannot lead to a paid one. The free models were only ever
        # tested with a verifier (D148).
        sandbox.start()
        llm_provider = "gemini"
        research_provider = research_model = verifier_provider = verifier_model = None
        claim_settings = {"verify": True, "claim_context": claim_settings.get("claim_context", True)}
    else:
        sandbox.stop()
    config = ServerConfig(
        mode=mode,
        llm_provider=llm_provider,
        no_cache=no_cache,
        log_requests=log_requests,
        research_provider=research_provider,
        research_model=research_model,
        verifier_provider=verifier_provider,
        verifier_model=verifier_model,
        allow_backup=allow_backup,
        **claim_settings,
    )
    return _ReframeHTTPServer((host, port), _BridgeHandler, config)


def env_flag(parser: argparse.ArgumentParser, name: str, default: str) -> bool:
    value = os.getenv(name, default).strip().lower()
    if value not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
        parser.error(f"Set {name} to true or false")
    return value in {"true", "1", "yes", "on"}


def start_monitoring(mode: ServerMode) -> bool:
    """Records are labelled `live` or `sandbox` in Langfuse, so that the two are never mixed.

    LANGFUSE_TRACING_ENVIRONMENT can relabel a live server, to keep a test run out of the real use."""
    by_hand = os.getenv("LANGFUSE_TRACING_ENVIRONMENT", "").strip()
    return mode in LOOKS_UP and monitoring.start(by_hand or "live" if mode == "live" else mode)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Local Stage 2 HTTP bridge for Reframe (Option C + Verifier Agent)."
    )
    setting = os.getenv("REFRAME_MODE", "").strip() or "live"
    if setting not in LOOKS_UP:
        parser.error("Set REFRAME_MODE to live or sandbox")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument(
        "--mode",
        choices=("live", "sandbox", "offline", "mock"),
        default=setting,
        help="live (paid models), sandbox (free models only, with caps), offline (silent L0), or mock. "
             "Default: REFRAME_MODE, or live",
    )
    parser.add_argument(
        "--llm-provider",
        choices=llm.PROVIDERS,
        default="openrouter",
        help="Default provider for roles without an override (default: openrouter, which is Kimi and paid)",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable registry disk cache",
    )
    add_role_arguments(parser)
    add_claim_role_arguments(parser)
    parser.add_argument("--no-claim-context", dest="claim_context", action="store_false",
                        default=env_flag(parser, "REFRAME_CLAIM_CONTEXT", "true"),
                        help="Only look for creator ties, which uses about half the free allowance")
    parser.add_argument("--verify", action="store_true", default=env_flag(parser, "REFRAME_VERIFY", "false"),
                        help="Have a second model check each draft against its sources")
    parser.add_argument("--sample-everyone", action="store_true",
                        help="With --mode mock: show a made-up sample for every creator, not only the few it knows")
    parser.add_argument("--no-backup", dest="allow_backup", action="store_false",
                        help="Disable provider failover for controlled comparisons")
    args = parse_role_args(parser, argv)
    if args.allow_backup:
        args.allow_backup = env_flag(parser, "REFRAME_ALLOW_BACKUP", "true")
    return args


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    monitored = start_monitoring(args.mode)
    server = create_server(**vars(args))
    config = server.config
    bind_host, bind_port = server.server_address[:2]
    print(
        f"Reframe Stage 2 bridge listening on http://{bind_host}:{bind_port} "
        f"(mode={args.mode}, research={config.research_provider or config.llm_provider}, "
        f"verifier={(config.verifier_provider or config.llm_provider) if config.verify else 'none'}, backup={args.allow_backup}, claim_context={args.claim_context}, monitoring={monitored})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
