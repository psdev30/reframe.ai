"""Local Python Stage 2 HTTP bridge for Reframe Subthread #7 (Thin Android MVP).

Uses only Python stdlib (`http.server.ThreadingHTTPServer`) and `pydantic`,
reusing `spikes/claim-first-pipeline/` for Stage 0/1/2 execution and strict
`docs/wording-rules.md` validation.

Privacy boundary:
- Rejects `/v1/investigate` requests carrying raw transcript keys (`cc_chunks`,
  `raw_cc`, `transcript`, `caption_line_1`) with HTTP 400.
- Performs zero watch-history persistence and logs only method, path, status,
  and latency (never handles, display names, or queries).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import ValidationError

_SERVER_DIR = Path(__file__).resolve().parent
_PIPELINE_DIR = _SERVER_DIR.parents[1] / "spikes" / "claim-first-pipeline"
if str(_PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_DIR))

import llm  # noqa: E402
from llm import LLMProvider  # noqa: E402
from schemas import ReelCaptureInput, Stage1TriageOutput, Stage2Verdict  # noqa: E402
from stage1 import run_stage1  # noqa: E402
from stage2 import run_stage2_with_meta  # noqa: E402
from validator import MANUAL_TAP_EMPTY_TAKEAWAY, validate_verdict  # noqa: E402

try:
    from .mock_fixtures import lookup_mock_verdict, make_empty_verdict
except ImportError:
    from mock_fixtures import lookup_mock_verdict, make_empty_verdict

ServerMode = Literal["live", "offline", "mock"]

MAX_BODY_BYTES = 65536
FORBIDDEN_PRIVACY_KEYS: frozenset[str] = frozenset(
    {"cc_chunks", "raw_cc", "transcript", "caption_line_1"}
)


@dataclass(frozen=True)
class ServerConfig:
    """Immutable runtime configuration attached to the HTTP server instance."""

    mode: ServerMode = "live"
    llm_provider: LLMProvider = "gemini"
    no_cache: bool = False
    allow_dev_stage1: bool = False
    log_requests: bool = True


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


def _find_forbidden_key(obj: Any) -> str | None:
    """Return the first forbidden raw-transcript key anywhere in a JSON payload."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in FORBIDDEN_PRIVACY_KEYS:
                return key
            nested = _find_forbidden_key(value)
            if nested is not None:
                return nested
    elif isinstance(obj, list):
        for item in obj:
            nested = _find_forbidden_key(item)
            if nested is not None:
                return nested
    return None


def _format_validation_error(exc: ValidationError) -> str:
    """Format concise schema errors without echoing raw user input values."""
    parts: list[str] = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(x) for x in err.get("loc", ())) or "<root>"
        msg = str(err.get("msg", "invalid value"))
        parts.append(f"{loc}: {msg}")
    return "; ".join(parts) or "schema validation failed"


def _dedupe_errors(*groups: list[str]) -> list[str]:
    seen: set[str] = set()
    merged: list[str] = []
    for group in groups:
        for err in group:
            if err not in seen:
                seen.add(err)
                merged.append(err)
    return merged


def _apply_fail_closed_gate(verdict: Stage2Verdict, *, manual_tap: bool) -> Stage2Verdict:
    """Preserve prior validator errors, re-validate wording, and downgrade failures to L0."""
    extra_errors = validate_verdict(verdict, manual_tap=manual_tap)
    errors = _dedupe_errors(list(verdict.validation_errors), extra_errors)
    if not errors:
        return verdict.model_copy(update={"validation_errors": []})
    return Stage2Verdict(
        level=0,
        badge=None,
        takeaway=MANUAL_TAP_EMPTY_TAKEAWAY if manual_tap else "",
        receipts=[],
        tie_category="none",
        gate2_relevant=False,
        identity_resolved=verdict.identity_resolved,
        timing_ms=dict(verdict.timing_ms),
        validation_errors=errors,
    )


def _investigate(triage: Stage1TriageOutput, config: ServerConfig) -> Stage2Verdict:
    if not triage.should_investigate:
        return make_empty_verdict(manual_tap=False, identity_resolved=False)

    manual_tap = triage.trigger_reason == "manual_tap"
    try:
        if config.mode == "mock":
            verdict = lookup_mock_verdict(triage)
        else:
            verdict, _meta = run_stage2_with_meta(
                triage,
                mode=config.mode,
                use_cache=not config.no_cache,
                llm_provider=config.llm_provider,
                wait_for_quota=False,  # Someone is watching the Reel right now.
            )
    except Exception as exc:  # Fail safe to L0 rather than 500 during live scrolling.
        # The type only: the message could contain what was looked up.
        print(f"lookup failed: {type(exc).__name__}", flush=True)
        safe = make_empty_verdict(manual_tap=manual_tap, identity_resolved=False)
        safe.validation_errors = [f"stage2_error:{type(exc).__name__}"]
        return safe

    return _apply_fail_closed_gate(verdict, manual_tap=manual_tap)


def _check_services(config: ServerConfig) -> dict[str, str]:
    """Whether each model service we have a key for can be reached from this network."""
    if config.mode != "live":
        return {}
    providers = [provider for provider in llm.DEFAULT_MODELS if llm.has_key(provider)]
    with ThreadPoolExecutor() as pool:
        return dict(zip(providers, pool.map(llm.check_service, providers)))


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
            if path == "/health":
                cfg = self.server.config
                status = 200
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "mode": cfg.mode,
                        "llm_provider": cfg.llm_provider,
                        "allow_dev_stage1": cfg.allow_dev_stage1,
                    },
                )
            elif path == "/v1/services":
                status = 200
                self._send_json(200, _check_services(self.server.config))
            elif path in {"/v1/investigate", "/v1/dev/triage"}:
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
            if path == "/v1/investigate":
                status = self._handle_investigate()
            elif path == "/v1/dev/triage":
                status = self._handle_dev_triage()
            elif path == "/health":
                status = 405
                self._send_json(405, {"error": "method_not_allowed"})
            else:
                status = 404
                self._send_json(404, {"error": "not_found"})
        finally:
            self._log_line("POST", path, status, start)

    def _handle_investigate(self) -> int:
        data, err = self._read_json_object()
        if err is not None:
            code, payload = err
            self._send_json(code, payload, close=(payload.get("error") == "payload_too_large"))
            return code
        assert data is not None

        if _find_forbidden_key(data) is not None:
            self._send_json(400, {"error": "raw_transcript_forbidden"})
            return 400

        try:
            triage = Stage1TriageOutput.model_validate(data)
        except ValidationError as exc:
            self._send_json(
                400,
                {"error": "invalid_payload", "detail": _format_validation_error(exc)},
            )
            return 400

        verdict = _investigate(triage, self.server.config)
        self._send_json(200, verdict.model_dump(mode="json"))
        return 200

    def _handle_dev_triage(self) -> int:
        cfg = self.server.config
        if not cfg.allow_dev_stage1:
            self._send_json(403, {"error": "dev_stage1_disabled"})
            return 403

        data, err = self._read_json_object()
        if err is not None:
            code, payload = err
            self._send_json(code, payload, close=(payload.get("error") == "payload_too_large"))
            return code
        assert data is not None

        try:
            reel = ReelCaptureInput.model_validate(data)
        except ValidationError as exc:
            self._send_json(
                400,
                {"error": "invalid_payload", "detail": _format_validation_error(exc)},
            )
            return 400

        try:
            if cfg.mode == "live":
                triage = run_stage1(reel, mode="llm", llm_provider=cfg.llm_provider)
            else:
                triage = run_stage1(reel, mode="heuristic")
        except Exception as exc:
            self._send_json(502, {"error": "stage1_error", "detail": type(exc).__name__})
            return 502

        self._send_json(200, triage.model_dump(mode="json"))
        return 200


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    mode: ServerMode = "live",
    llm_provider: LLMProvider = "gemini",
    no_cache: bool = False,
    allow_dev_stage1: bool = False,
    log_requests: bool = True,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer ready to serve or test."""
    config = ServerConfig(
        mode=mode,
        llm_provider=llm_provider,
        no_cache=no_cache,
        allow_dev_stage1=allow_dev_stage1,
        log_requests=log_requests,
    )
    return _ReframeHTTPServer((host, port), _BridgeHandler, config)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Local Stage 2 HTTP bridge for Reframe Thin Android MVP."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument(
        "--mode",
        choices=("live", "offline", "mock"),
        default="live",
        help="Stage 2 execution mode (default: live)",
    )
    parser.add_argument(
        "--llm-provider",
        choices=("gemini", "groq"),
        default="gemini",
        help="Model to try first in live mode; the other is the backup (default: gemini)",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable Stage 2 registry/search disk cache",
    )
    parser.add_argument(
        "--allow-dev-stage1",
        action="store_true",
        default=False,
        help="Enable POST /v1/dev/triage for local development testing",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    server = create_server(
        host=args.host,
        port=args.port,
        mode=args.mode,
        llm_provider=args.llm_provider,
        no_cache=args.no_cache,
        allow_dev_stage1=args.allow_dev_stage1,
    )
    bind_host, bind_port = server.server_address[:2]
    print(
        f"Reframe Stage 2 bridge listening on http://{bind_host}:{bind_port} "
        f"(mode={args.mode}, llm_provider={args.llm_provider}, "
        f"allow_dev_stage1={args.allow_dev_stage1})",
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
