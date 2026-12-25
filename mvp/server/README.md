# Reframe Local HTTP Bridge (`mvp/server`)

Pure-stdlib (`http.server.ThreadingHTTPServer`) + `pydantic` bridge running the Option C researcher and accuracy-only Verifier Agent from `spikes/claim-first-pipeline/`. Requires no extra pip packages.

## Quick Start

```bash
# Mock mode (deterministic L3/L2/L1/L0 fixtures, zero network/LLM keys)
python3 mvp/server/app.py --mode mock

# Offline mode (silent L0 when API keys are missing)
python3 mvp/server/app.py --mode offline

# Live mode (default). Needs EXA_API_KEY, and GEMINI_API_KEY or GROQ_API_KEY.
python3 mvp/server/app.py --mode live
```

## Connecting from Android

- **Android Emulator:** bind default `--host 127.0.0.1 --port 8765` and point the app to `http://10.0.2.2:8765`.
- **USB Phone:** run `adb reverse tcp:8765 tcp:8765`, keep `--host 127.0.0.1 --port 8765`, and point the app to `http://127.0.0.1:8765`.
- **LAN Wi-Fi:** start with `--host 0.0.0.0 --port 8765` and point the app to `http://<your-computer-lan-ip>:8765`.

## Endpoints

- `GET /health` — returns `{"ok": true, "mode", "llm_provider"}`.
- `GET /v1/services` — checks whether each model service with a key is reachable (no allowance used; empty unless `--mode live`).
- `POST /v1/investigate` — accepts `Stage1TriageOutput` JSON (`<= 64 KB`), returns `Stage2Verdict` JSON.
  - Rejects HTTP `400 {"error": "raw_transcript_forbidden"}` if the payload contains `cc_chunks`, `raw_cc`, `transcript`, or `caption_line_1`.
  - In `live` mode, runs `option_c.run_stage2_verdict`: optional registry selection → Exa web research → accuracy-only Verifier Agent with `fetch_url` (Exa fallback only on bot-blocks/timeouts/PDFs, never on 404/410).
  - Fails closed to `L0` on verifier rejection or service error (`stage2_error:<Type>`), never waiting out rate limits while someone is scrolling.
  - Logs only method, path, status, latency, and exception type — never handles, queries, or watch history.

## CLI Flags

- `--host` (default `127.0.0.1`)
- `--port` (default `8765`)
- `--mode live|offline|mock` (default `live`)
- `--llm-provider gemini|groq` (default `gemini`): provider to try first; the other is the backup.
- `--no-cache` — disable registry disk cache.

## Tests

```bash
python3 -m unittest discover -s mvp/server/tests -v
```
