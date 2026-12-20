# Subthread #6 — Claim-First Two-Stage Pipeline Spike

Zero-spend evaluation harness validating Reframe's **Claim-First Two-Stage Pipeline**:

1. **Stage 0 (0 ms, on-device):** Deterministic fast-path for IG Ad flags and caption/CC disclosures (`#ad`, `Paid partnership`, `Use code ...`).
2. **Stage 1 ("The Bouncer", on-device later):** Fast triage via `heuristic` rules or **`gemini-3.5-flash-lite`** (`thinkingLevel: "MINIMAL"`, Free Tier) deciding banter vs. claim and emitting ONLY `{handle, display_name, domain, claim_query, mentioned_entities}` (raw CC transcripts never leave Stage 1).
3. **Stage 2a ("The Researcher", parallel):** Free official registries (**Wikidata `P2003` + Wikipedia**, **NPPES NPI + CMS Open Payments 2024–2025**, **Senate LDA 2024–2025** with exact normalized client-name matching, **OpenFEC** identity-gated, cached **DOJ FARA**) **+** pluggable web search (`search.py`), filtering gossip domains *before* the LLM sees them.
4. **Stage 2b ("The Editor"):** **`gemini-helium`** (`thinkingLevel: "LOW"`, Free Tier, no billing needed because web search is decoupled from Gemini's `$14/1K` Search Grounding fee) synthesizes the L0–L3 badge + 1-line takeaway + dated primary receipts, enforced by `validator.py`.

## Search Providers (`--search-provider`)
- **`free` (default, `$0`, zero keys, zero CAPTCHAs):** **Google News RSS** + **Wikipedia Search API** in parallel. *(DuckDuckGo HTML/Lite is intentionally avoided because it serves CAPTCHAs from cloud VM IPs.)*
- **`serper`:** Google SERP JSON via Serper.dev (`SERPER_API_KEY`; 2,500 free, then `$0.30–$1.00 / 1K`).
- **`perplexity`:** Perplexity Search API Fast mode (`PERPLEXITY_API_KEY`; `$1.00 / 1K`).
- **`exa`:** Exa Search API (`EXA_API_KEY`; `$4.00 / 1K` Lite).
- **`none`:** Skip web search.

## Prerequisites
- Python 3.12+ with `pydantic` (zero extra `pip` packages; all HTTP uses stdlib `urllib.request`).
- Optional for `--mode live`: Free-tier **`GEMINI_API_KEY`** from Google AI Studio (**no billing card required**).
- Optional for higher OpenFEC rate limits: `FEC_API_KEY` (defaults to `DEMO_KEY`).

## Run Commands

```bash
# 1. Offline unit tests (privacy, Stage 0, validator, LDA exact match, RSS gossip filter, Gemini 3.5/Helium payloads)
python3 -m unittest discover -s spikes/claim-first-pipeline/tests -v

# 2. Offline eval (Stage 0 + heuristic Stage 1 + live free registries + free Google News RSS / Wikipedia Search, $0)
python3 spikes/claim-first-pipeline/eval.py --mode offline --search-provider free --out spikes/claim-first-pipeline/results-offline.md

# 3. Live eval (gemini-3.5-flash-lite Stage 1 + gemini-helium Stage 2 + pluggable search, strict $0 Free Tier)
python3 spikes/claim-first-pipeline/eval.py --mode live --search-provider free --out spikes/claim-first-pipeline/results-live.md

# 4. Swap search provider with one flag
python3 spikes/claim-first-pipeline/eval.py --mode live --search-provider serper
```

## Files
- `schemas.py` — Pydantic v2 contract (`ReelCaptureInput`, `Stage1TriageOutput`, `Receipt`, `Stage2Verdict`).
- `stage1.py` — Stage 0 fast-path + Stage 1 triage (`heuristic` / `gemini-3.5-flash-lite`).
- `search.py` — Pluggable Stage 2 web search adapter (`free`, `serper`, `perplexity`, `exa`, `none`) with pre-LLM gossip filtering.
- `registries.py` — Parallel live clients for Wikidata `P2003` + Wikipedia, NPPES NPI + CMS Open Payments, exact-match Senate LDA, gated OpenFEC, and cached DOJ FARA.
- `validator.py` — Automated enforcement of [`docs/wording-rules.md`](../../docs/wording-rules.md).
- `stage2.py` — Orchestrates parallel retrieval + deterministic (`offline`) or `gemini-helium` (`live`) synthesis.
- `dataset.json` — 28 test Reels (14 real Reels from `spikes/ig-a11y-probe/cc-coverage-sample.md` + 14 targeted tie/guardrail cases).
- `eval.py` — CLI benchmark + Markdown report generator.
- `tests/test_pipeline.py` — Offline deterministic unit tests.
