# Reframe Local HTTP Bridge (`mvp/server`)

A small server (Python's own `http.server`) running the claim check and lookups from `spikes/claim-first-pipeline/`. Needs Python 3.10 or newer and the packages in [`requirements.txt`](requirements.txt):

```bash
python3 -m pip install -r mvp/server/requirements.txt
```

## Quick Start

```bash
# Mock mode (default. What the apps call sample mode: deterministic L3/L2/L1/L0 fixtures, zero network/LLM keys)
python3 mvp/server/app.py --mode mock

# Offline mode (silent L0 when API keys are missing)
python3 mvp/server/app.py --mode offline

# Live mode. Paid: needs Exa and OpenRouter keys.
python3 mvp/server/app.py --mode live

# Sandbox mode. Free models only, with caps: needs Exa, and Gemini or Groq keys.
python3 mvp/server/app.py --mode sandbox
```

## Sample, sandbox or live

All the launchers take one of three options: the [Mac app](../mac/README.md), the [browser extension](../extension/README.md) and the [Android emulator](../android/README.md).

| Option | Findings | Cost |
|---|---|---|
| `--sample` (the default) | Made up. Each says so | Free |
| `--sandbox` | Real, from free models | Uses Exa credit. Has caps |
| `--live` | Real, from the best models | Costs money |

You pick one each time. Nothing is saved. All apps share one server, so a launcher stops if one is already running in another mode. `REFRAME_MODE` is no longer used. If an old line in `~/.reframe.env` still says sandbox, `--live` stops and says so, because that used to be free.

How sandbox and live differ:

| | Live | Sandbox |
|---|---|---|
| Claim check | DeepSeek, then Qwen, on OpenRouter | Gemini 3.5 Flash-Lite, then GPT-OSS Safeguard 20B on Groq |
| Lookups | Kimi on OpenRouter | Gemini 3.5 Flash-Lite, then GPT-OSS on Groq, with the verifier on |
| Caps | None | 50 Reels and 200 Exa searches |
| In Langfuse | Environment `live` | Environment `sandbox` |

- **Model settings are ignored in sandbox,** so one meant for live cannot lead to a paid model. Every model call is checked against a short list of free models in [`sandbox.py`](../../spikes/claim-first-pipeline/sandbox.py).
- **A Reel counts once per viewing,** at its first claim check or lookup. Coming back to it later counts again. Instagram's own ads, approved news and Reels without words never reach the server, so they do not count.
- **At a cap, nothing new starts.** The Mac strip says why. For both apps, so does the server's Terminal window. After 50 Reels the one on screen can still finish, and after 200 searches nothing can.
- **To allow another 50 Reels and 200 searches,** the owner runs `python3 mvp/server/more_sandbox.py` and types the phrase. No restart is needed. The count is in `~/.reframe-sandbox.json`, which holds two numbers and nothing about the Reels. Restarting does not reset it.
- **Privacy:** captions and speech go to Google, which may use them to improve its products, and to Groq, which may keep them for up to 30 days.
- **"Free" depends on your keys.** The Gemini key must be from a Google project without billing. If `GEMINI_LIVE_API_KEY` is set, it is used before `GEMINI_API_KEY`. Exa searches are free only within its $10 a month, which live uses too.
- **Free allowances can run out before the caps do.** We have hit 500 requests a day on Gemini and 100 a day per model on Groq.

## Connecting from Android

- **Android Emulator:** bind default `--host 127.0.0.1 --port 8765` and point the app to `http://10.0.2.2:8765`.
- **USB Phone:** run `adb reverse tcp:8765 tcp:8765`, keep `--host 127.0.0.1 --port 8765`, and point the app to `http://127.0.0.1:8765`.
- **LAN Wi-Fi:** start with `--host 0.0.0.0 --port 8765` and point the app to `http://<your-computer-lan-ip>:8765`.

## Websites are refused

A website open in your browser can send requests to this computer, and a lookup costs money. So any request that says it comes from a web page (an `Origin` header), or that uses a name instead of a number address or `localhost`, gets `403 {"error": "not_for_websites"}`. The apps and the extension's helper send neither.

## Endpoints

- `GET /health` — returns `{"ok": true, "mode", "llm_provider"}`.
- `GET /v1/services` — checks whether each model service with a key is reachable (no allowance used; empty in `offline` and `mock`).
- `POST /v1/claim` — accepts `{"handle", "name", "caption", "speech"}` and says whether the Reel is worth looking up, and why. The caption and speech are never logged or stored. The questions and the models tried are in [`stage1.py`](../../spikes/claim-first-pipeline/stage1.py). If no model answers, returns HTTP `503 {"error": "<Type>"}`, never "no claim".
- `POST /v1/investigate` — accepts `Stage1TriageOutput` JSON (`<= 64 KB`), returns `Stage2Verdict` JSON.
  - With `Accept: application/x-ndjson`, a first finding is sent as soon as it is ready, on its own line. The full verdict follows and replaces it (D133).
  - `caption` and `speech` hold the Reel's own words. They go to the models only, and are never logged, stored, monitored or searched for.
  - In `live` and `sandbox` modes, runs `combined.run_stage2_combined`: creator ties and the claim check at the same time, each with Exa searches, then joined in plain code. With `--verify`, a Verifier Agent then checks the drafts. It is handed every cited page (Exa fallback on bot-blocks, slow pages, PDFs and nearly empty pages, never on 404/410).
  - Fails closed to `L0` on a service error, or a verifier rejection with `--verify` (`stage2_error:<Type>`), never waiting out rate limits while someone is scrolling.
  - Logs only method, path, status, latency, and exception type — never handles, queries, or watch history.

## CLI Flags

- `--host` (default `127.0.0.1`)
- `--port` (default `8765`)
- `--mode live|sandbox|offline|mock` (default: `mock`)
- `--llm-provider gemini|groq|openrouter` (default `openrouter`, which is Kimi): shared default when a role has no provider override.
- `--sample-everyone`: with `--mode mock`, show a made-up sample for every creator, not only the few it knows. The apps use it in sample mode.
- `--verify` (or `REFRAME_VERIFY=true`): have a second model check each draft against its sources. Off by default (D148).
- `--no-claim-context` (or `REFRAME_CLAIM_CONTEXT=false`): look up creator ties only.
- `--no-cache` — disable registry disk cache.

## Choosing models

The server and `option_c.py` accept the same four role settings. A flag overrides the corresponding environment variable. Restart the server after changing the environment.

| Flag | Environment variable |
|---|---|
| `--research-provider` | `REFRAME_RESEARCH_PROVIDER` |
| `--research-model` | `REFRAME_RESEARCH_MODEL` |
| `--verifier-provider` | `REFRAME_VERIFIER_PROVIDER` |
| `--verifier-model` | `REFRAME_VERIFIER_MODEL` |

Claim Context takes the same four settings with `claim` in the name: `--claim-research-provider` or `REFRAME_CLAIM_RESEARCH_PROVIDER`, and so on. Left unset, it uses the ties settings.

For example, use free Gemini for research and Groq's 120B model for verification.

```bash
python3 mvp/server/app.py --mode live --verify --research-provider gemini \
  --verifier-provider groq --verifier-model openai/gpt-oss-120b
```

Each role defaults to Kimi K3.2 Flash on OpenRouter, which has no backup: if it fails, nothing shows (D148). With `--llm-provider gemini` or `groq`, each role uses the free models and can retry with the other one. Use `--verify` with those, because their drafts were only tested with a verifier. The verifier settings also choose the model for the small questions, such as how strong a tie is. A model ID applies only to the primary provider. Set the matching provider when overriding a model. Pass `--no-backup` to keep a comparison on the selected models. The standalone evaluation CLI disables failover unless given `--allow-backup`.

The legacy `/health` field `llm_provider` reports the shared default. The startup line shows the primary providers for both roles.

## OpenRouter

**The claim check (Stage 1) needs `OPENROUTER_API_KEY`, and is always paid.** It runs DeepSeek V4.1 Flash, at about $0.07 per 1,000 Reels. If that fails or takes over 2.5 seconds, it tries the same model at another company, then Qwen4 35B. Without the key or credit it fails, and never uses a free model (D117). [Sandbox mode](#live-or-sandbox) never uses OpenRouter. **Lookups need it too, and are paid.** Kimi does every step, at about half a cent a lookup (D161). Each also uses about 4 Exa searches, which cost $4 per 1,000 after the free $10 a month (D119).

Store `OPENROUTER_API_KEY` privately in `~/.reframe.env` alongside `EXA_API_KEY`. Keep credentials out of Git and command-line arguments. The Mac launcher loads this file. For a direct server or emulator launch, export the variables in your shell first.

To try another [tool-capable model](https://openrouter.ai/models), set the following in the same environment, with exact catalog IDs.

```bash
export REFRAME_RESEARCH_PROVIDER=openrouter
export REFRAME_RESEARCH_MODEL="vendor/research-model"
export REFRAME_VERIFIER_PROVIDER=openrouter
export REFRAME_VERIFIER_MODEL="vendor/verification-model"
```

Restart the lookup server after any change. OpenRouter never runs as an automatic backup for the free models. For isolated comparisons, use `python3 mvp/server/app.py --mode live --no-backup` or the standalone evaluation CLI. The service probe uses [GET /api/v1/key](https://openrouter.ai/docs/api/reference/limits) to check access without requesting a completion. It does not test the model's tool support.

## Monitoring with Langfuse

Off by default. It shows every step of a lookup: what it was given, what it found, how it ended, how long it took, how many tokens each model used and what it cost. The free plan needs no card and covers 50,000 units a month. A claim check uses about 3 and happens on almost every Reel. A lookup uses about 20. If one Reel in four needs a lookup, that is roughly 6,000 Reels a month.

1. Sign up at [langfuse.com](https://langfuse.com) on the Hobby plan and create a project.
2. In the project's settings, create an API key. Add the three lines it gives you to `~/.reframe.env`, each starting with `export`: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL`. The last one says which region your account is in, and Europe is assumed without it.
3. Install the packages again with the command at the top of this page, then restart the server in live mode. The Mac app loads the file itself; for the emulator, run `source ~/.reframe.env` first. The startup line should say `monitoring=True`.
4. Do a lookup, then open Tracing in Langfuse.

**Sent (D164):** everything, in full: the creator, the Reel's caption and speech, every prompt and answer, searches, pages, drafts, badges and reasons. So your Langfuse project holds a record of what you watched and what was looked up. **Never sent:** keys and error messages, which could quote a key. Do not import `langfuse.openai`: it copies error messages too.

**To see only your own Reels,** filter by environment in Langfuse:

| Environment | What is in it |
|---|---|
| `live` | Real use of the apps |
| `sandbox` | Sandbox mode |
| `sdk-experiment` | Benchmarks. Langfuse adds this label itself |
| `default` | Live use from before D165, and early tests |

In a benchmark, each clip is one `experiment-item-task`, which holds the summary and the grades. It starts with a `claim check` step: what Stage 1 read, its answer and the claims it picked. `answer_from` says if the answer was `saved earlier`. Then it took no time in that run. Benchmarks from before D166 do not have this step. Those from before D168 have three more records for each clip: `whole lookup`, `experiment-item-evaluation` and `_grade_clip`, which only repeated the rest.

Before running the live server only as a test, set `LANGFUSE_TRACING_ENVIRONMENT=test` to keep it out of `live`.

**To see how its mind changed during one Reel, open Sessions in Langfuse.** A session is one viewing: every claim check in order, with its time and reason, then the lookup if there was one. `seconds_in`, in the metadata, says how long the Reel had been on screen by then. Every check is recorded, even when the answer stays the same. The app makes the session's ID at random, and coming back to a Reel starts a new one. Reels skipped on the device (Instagram's own ads, approved news, no words) never reach the server, so they are not there.

**To see what a Reel cost,** open its session and look at the total cost. Open a claim check or lookup to see it step by step (D167).

- Model calls show what OpenRouter says it charged. Sandbox calls show $0.
- Searches show Exa's own estimate at its normal price. **It does not take off Exa's free $10 a month,** so your real bill is lower until that is used up.
- A model call that was cut off shows no cost, because its reply never came. OpenRouter may still charge for it, so its own usage page has the final number.
- Costs from before D167 are Langfuse's guesses, and far too low. Searches had none.
- Searches are recorded as type `generation`, like model calls, because Langfuse keeps costs on no other useful type. To count only model calls, filter by the name `model call`.

**To find out why a badge was wrong,** open the lookup and read down its steps. Each shows its input and output, so you can see where the right answer got lost. Every trace has the code version (`release`), and every model call has a short code for its instructions (`prompt`), which changes when the wording does.

Three steps to know when reading it:

| Step | What it says |
|---|---|
| `claim check` | Ends in `yes` (worth looking up) or `no`. `reason` says why, such as `common-sense advice`, and `unserious`, `only_an_ad`, `pushing` and `matters` are the answers behind it. An error means no model gave a usable answer |
| `tie rating` | `direct` is a strong tie and `background` a loose one. `invalid` and `failed` count as loose. `tie_claim` says if it fits the `first` (strongest) claim or a `later` one |
| `lookup` | `tie` says where a tie we found went: `badge`, `in_note` or `held_back`. It is missing if no tie was found in time |

## Tests

```bash
python3 -m unittest discover -s mvp/server/tests -v
```

## Model aliases and offline comparisons

With the matching role provider set to `openrouter`, use an exact ID or an alias from the [catalog](../../spikes/claim-first-pipeline/model_catalog.py). The nine aliases are `@qwen`, `@luna`, `@haiku`, `@mistral`, `@glm`, `@deepseek`, `@oss120b`, `@oss20b` and `@gemini`. The last three use OpenRouter for GPT-OSS 120B, GPT-OSS 20B and Gemini 3.5 Flash-Lite respectively. Direct Google and Groq defaults stay unchanged. Set the provider and model together. Changing the role provider on the command line discards a different provider's environment model. Set `REFRAME_ALLOW_BACKUP=false` before starting either launcher to disable server failover. The evaluation CLI still requires explicit `--allow-backup` to enable it.

Run these offline from the repo root. The price command uses total tokens across all turns in one verification.

```bash
cd spikes/claim-first-pipeline
python3 compare_verifiers.py --input-tokens 10000 --output-tokens 500
python3 compare_verifiers.py --replay saved.json
```

For replay, supply a JSON object with an `alias` and a `cases` object keyed by every URL in [verifier_cases.json](../../spikes/claim-first-pipeline/verifier_cases.json). Each entry has total recorded latency in `ms` and ordered `turns`. A turn includes the assistant `message` in OpenAI format and optional `usage` with `prompt_tokens`, `completion_tokens` and USD `cost`. Use `{"error":true}` for a failed turn and `retries` for a list of usage objects from prior attempts, including `{}` for missing reports. Keep only synthetic data.

The replay runs the verifier tool loop with saved pages only. Rows give expected support, status and elapsed milliseconds. Precision and recall use approvals and rejections only. Review errors and invalid decisions separately. Median and nearest-rank p95 include failures. Incomplete totals are null, with reported subtotals and missing counts alongside.

Only `--live-verifier` with a single alias requests inference in this script. It can spend credits and requires prior approval. It disables backup routes and uses the same synthetic pages. The gateway can still choose different underlying hosts. Check current rates and endpoint availability before any approved run.
