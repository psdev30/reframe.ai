# Subthread #6 — Claim-First Two-Stage Pipeline Spike

Zero-spend evaluation harness validating Reframe's **Claim-First Two-Stage Pipeline**:

1. **Stage 0 (0 ms, on-device):** Deterministic fast-path for IG Ad flags and caption/CC disclosures (`#ad`, `Paid partnership`, `Use code ...`).
2. **Stage 1 ("The Bouncer", on-device later):** Fast triage via `heuristic` rules or pluggable LLM (`llm.py`: **`openai/gpt-oss-20b`** on **Groq** Free Tier by default, or `gemini-3.5-flash-lite` on Gemini). Decides banter vs. claim and emits ONLY `{handle, display_name, domain, claim_query, mentioned_entities}` (raw CC transcripts never leave Stage 1).
3. **Stage 2, registries:** Free official registries (**Wikidata `P2003` + Wikipedia**, **NPPES NPI + CMS Open Payments 2024–2025**, **Senate LDA 2024–2025** with exact normalized client-name matching, **OpenFEC** identity-gated, cached **DOJ FARA**).
4. **Stage 2, research:** One request to **`openai/gpt-oss-120b`** on Groq with its built-in `browser_search` tool. The model writes its own searches, opens pages, and submits an L0–L3 finding. There are no search keywords in our code.
5. **Checks (`research.py`, `validator.py`):** The model invents links, quotes and years, so nothing it says is trusted. See below.

## What a web receipt must pass

- The model actually opened that page, and it is not a gossip or social site.
- The quote is at least 5 words and appears word for word on that page.
- The quote names the organization, unless the page is the organization's own site. The takeaway names it too.
- Any year in the takeaway appears in the quote. Invented years are cut out, and the server adds "as of" this year if none is left.

Official filings from the registries need no quote, but their years must match the filing. If no receipt is left, the result is silence. Not checked: whether the exact role in the badge ("owner", "founder") matches the quote.

## LLM Providers (`--llm-provider`)
- **`groq` (default, `$0`, no credit card):** `GROQ_API_KEY` from [console.groq.com/keys](https://console.groq.com/keys). Defaults: `openai/gpt-oss-20b` (Stage 1) + `openai/gpt-oss-120b` (Stage 2), `reasoning_effort="low"`.
- **`gemini`:** `GEMINI_LIVE_API_KEY` or `GEMINI_API_KEY` from Google AI Studio (note: requires a non-depleted Free Tier or postpay/prepay project). Defaults: `gemini-3.5-flash-lite` + `gemini-helium`. It cannot search the web here, only use the registries.

## Prerequisites
- Python 3.12+ with `pydantic` (zero extra `pip` packages; all HTTP uses stdlib `urllib.request`).
- Optional for `--mode live`: **`GROQ_API_KEY`** (free, no card) or **`GEMINI_API_KEY`**.
- Optional for higher OpenFEC rate limits: `FEC_API_KEY` (defaults to `DEMO_KEY`).

## Run Commands

```bash
# 1. Offline unit tests
python3 -m unittest discover -s spikes/claim-first-pipeline/tests -v

# 2. Offline eval (Stage 0 + heuristic Stage 1 + live free registries, no web search, $0)
python3 spikes/claim-first-pipeline/eval.py --mode offline --out spikes/claim-first-pipeline/results-offline.md

# 3. Live eval on Groq Free Tier ($0, no card)
python3 spikes/claim-first-pipeline/eval.py --mode live --llm-provider groq --out spikes/claim-first-pipeline/results-live.md

# 4. Swap the LLM
python3 spikes/claim-first-pipeline/eval.py --mode live --llm-provider gemini
```

## Files
- `schemas.py` — Pydantic v2 contract (`ReelCaptureInput`, `Stage1TriageOutput`, `Receipt`, `Stage2Verdict`).
- `llm.py` — Shared Groq / Gemini JSON client with HTTP 429/503 retry/backoff and markdown fence stripping.
- `stage1.py` — Stage 0 fast-path + Stage 1 triage (`heuristic` / `llm` / `groq` / `gemini`).
- `research.py` — The answer format for Groq, and the checks on what it cites.
- `registries.py` — Parallel live clients for Wikidata `P2003` + Wikipedia, NPPES NPI + CMS Open Payments, exact-match Senate LDA, gated OpenFEC, and cached DOJ FARA.
- `validator.py` — Automated enforcement of [`docs/wording-rules.md`](../../docs/wording-rules.md).
- `stage2.py` — Runs the registries, then fixed rules (`offline`) or Groq research (`live`).
- `dataset.json` — 28 test Reels (14 real Reels from `spikes/ig-a11y-probe/cc-coverage-sample.md` + 14 targeted tie/guardrail cases). Set `expected_level_min` ≥ 1 when a tie is known; a 0-to-N band means "answer unknown" and is not scored.
- `eval.py` — CLI benchmark + Markdown report generator.
- `tests/` — Offline unit tests.

`results-live.md` was measured on 2026-12-20 with the old keyword search. It has not been rerun: the 28 Reels need more than one day of the free Groq allowance.
