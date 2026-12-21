# Reframe Stage 2 Local HTTP Bridge (`mvp/server`)

Pure-stdlib (`http.server.ThreadingHTTPServer`) + `pydantic` bridge wrapping `spikes/claim-first-pipeline/` for the Thin Android MVP (Subthread #7). Requires no extra pip packages.

## Quick Start

```bash
# Mock mode (instant deterministic L3/L2/L1/L0 fixtures, zero network/LLM keys)
python3 mvp/server/app.py --mode mock --allow-dev-stage1

# Offline mode (Stage 0 fast-path + free official registries, no LLM key needed)
python3 mvp/server/app.py --mode offline --no-cache

# Live mode (default; uses GROQ_API_KEY for groq or GEMINI_API_KEY for gemini)
python3 mvp/server/app.py --mode live --llm-provider groq --search-provider free
```

## Connecting from Android

- **Android Emulator:** bind default `--host 127.0.0.1 --port 8765` and point the app to `http://10.0.2.2:8765`.
- **USB Phone (recommended for physical devices):**
  ```bash
  adb reverse tcp:8765 tcp:8765
  ```
  Keep `--host 127.0.0.1 --port 8765` and point the app to `http://127.0.0.1:8765`.
- **LAN Wi-Fi:** start with `--host 0.0.0.0 --port 8765` and point the app to `http://<your-computer-lan-ip>:8765` on the same Wi-Fi network.

## Endpoints

- `GET /health` — returns `{"ok": true, "mode", "llm_provider", "search_provider", "allow_dev_stage1"}`.
- `POST /v1/investigate` — accepts `Stage1TriageOutput` JSON (`<= 64 KB`), returns `Stage2Verdict` JSON.
  - Rejects HTTP `400 {"error": "raw_transcript_forbidden"}` if payload contains `cc_chunks`, `raw_cc`, `transcript`, or `caption_line_1`.
  - Runs a fail-closed wording gate (`validator.validate_verdict`) and downgrades any invalid verdict to `L0` while preserving `validation_errors` for diagnostics.
  - Logs only method, path, status, and latency — never handles, queries, or watch history.
- `POST /v1/dev/triage` — dev-only endpoint accepting `ReelCaptureInput` and returning `Stage1TriageOutput`. Returns `403 {"error": "dev_stage1_disabled"}` unless `--allow-dev-stage1` is passed.

## CLI Flags

- `--host` (default `127.0.0.1`)
- `--port` (default `8765`)
- `--mode live|offline|mock` (default `live`)
- `--llm-provider groq|gemini` (default `groq`)
- `--search-provider free|serper|perplexity|exa|none` (default `free`)
- `--no-cache` — disable Stage 2 registry/search disk cache
- `--allow-dev-stage1` — enable `POST /v1/dev/triage`

## Tests

```bash
python3 -m unittest discover -s mvp/server/tests -v
```
