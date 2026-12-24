# Reframe Stage 2 Local HTTP Bridge (`mvp/server`)

Pure-stdlib (`http.server.ThreadingHTTPServer`) + `pydantic` bridge wrapping `spikes/claim-first-pipeline/` for the Thin Android MVP (Subthread #7). Requires no extra pip packages.

## Quick Start

```bash
# Mock mode (instant deterministic L3/L2/L1/L0 fixtures, zero network/LLM keys)
python3 mvp/server/app.py --mode mock --allow-dev-stage1

# Offline mode (Stage 0 fast-path + free official registries, no LLM key needed)
python3 mvp/server/app.py --mode offline --no-cache

# Live mode (default). Needs EXA_API_KEY, and GEMINI_API_KEY or GROQ_API_KEY.
python3 mvp/server/app.py --mode live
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

- `GET /v1/services`: whether each model service with a key can be reached from this network, such as `{"gemini": "reachable", "groq": "network_refused"}`. Other values are `key_refused` and `no_answer`. It lists models, which uses no allowance. Empty unless the server runs live. `reachable` does not prove that a lookup will work, because a service can list its models without credits.
- `GET /health` — returns `{"ok": true, "mode", "llm_provider", "allow_dev_stage1"}`.
- `POST /v1/investigate` — accepts `Stage1TriageOutput` JSON (`<= 64 KB`), returns `Stage2Verdict` JSON.
  - Rejects HTTP `400 {"error": "raw_transcript_forbidden"}` if payload contains `cc_chunks`, `raw_cc`, `transcript`, or `caption_line_1`.
  - Runs a fail-closed wording gate (`validator.validate_verdict`) and downgrades any invalid verdict to `L0` while preserving `validation_errors` for diagnostics.
  - Does not wait when a free allowance runs out. It returns a silent `L0` with a `stage2_error`, and the app shows nothing. The server prints `lookup failed: QuotaError` (models) or `SearchError` (Exa).
  - Logs only method, path, status, and latency — never handles, queries, or watch history.
- `POST /v1/dev/triage` — dev-only endpoint accepting `ReelCaptureInput` and returning `Stage1TriageOutput`. Returns `403 {"error": "dev_stage1_disabled"}` unless `--allow-dev-stage1` is passed.

## CLI Flags

- `--host` (default `127.0.0.1`)
- `--port` (default `8765`)
- `--mode live|offline|mock` (default `live`)
- `--llm-provider gemini|groq` (default `gemini`): the model to try first. The other is the backup.
- `--no-cache` — disable Stage 2 registry disk cache
- `--allow-dev-stage1` — enable `POST /v1/dev/triage`

## Tests

```bash
python3 -m unittest discover -s mvp/server/tests -v
```
