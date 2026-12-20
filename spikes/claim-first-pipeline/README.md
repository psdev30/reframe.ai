# Subthread #6 — Claim-First Two-Stage Pipeline Spike

Zero-spend evaluation harness validating Reframe's **Claim-First Two-Stage Pipeline** (`Stage 0` deterministic disclosure fast-path → `Stage 1` privacy-safe on-device claim triage → `Stage 2` parallel free registries + grounded web search → `Wording Rules v1` validator).

## Privacy Boundary
`Stage1TriageOutput` ([`schemas.py`](schemas.py)) is the locked payload contract allowed to leave the device. Raw Instagram Closed Caption transcripts never leave Stage 1.

## Prerequisites
- Python 3.12+ with `pydantic` (no extra `pip` packages required; all HTTP uses stdlib `urllib.request`).
- Optional for `--mode live`: `GEMINI_API_KEY` (Google AI Studio free tier, \$0 spend).
- Optional for higher OpenFEC rate limits: `FEC_API_KEY` (defaults to `DEMO_KEY`).

## Run Commands

```bash
# 1. Offline unit tests (privacy boundary, Stage 0, validator, disambiguation gates)
python3 -m unittest discover -s spikes/claim-first-pipeline/tests -v

# 2. Offline eval (Stage 0 + heuristic Stage 1 + live free official registries, $0)
python3 spikes/claim-first-pipeline/eval.py --mode offline --out spikes/claim-first-pipeline/results-offline.md

# 3. Cold-cache registry latency benchmark
python3 spikes/claim-first-pipeline/eval.py --mode offline --no-cache

# 4. Live eval (Gemini 2.5 Flash-Lite Stage 1 + Gemini 2.5 Flash Google Search grounding)
python3 spikes/claim-first-pipeline/eval.py --mode live --out spikes/claim-first-pipeline/results-live.md
```

## Files
- `schemas.py` — Pydantic v2 contract (`ReelCaptureInput`, `Stage1TriageOutput`, `Receipt`, `Stage2Verdict`).
- `stage1.py` — Stage 0 fast-path (`is_ad`, captions/CC disclosures, no-CC silence) + Stage 1 triage (`heuristic` / `gemini`).
- `registries.py` — Parallel live clients for Wikidata `P2003` + Wikipedia, NPPES NPI + CMS Open Payments (2024–2025), Senate LDA (`lda.gov`), OpenFEC (strict identity gate), and cached DOJ FARA.
- `validator.py` — Automated enforcement of [`docs/wording-rules.md`](../../docs/wording-rules.md) (banned phrases, 1–4 word badge, dates, gossip-domain blocklist, URL allowlist, manual-tap disclaimer).
- `stage2.py` — Orchestrates parallel retrieval + deterministic (`offline`) or Gemini (`live`) synthesis.
- `dataset.json` — 28 test Reels (14 real Reels from `spikes/ig-a11y-probe/cc-coverage-sample.md` + 14 targeted tie/guardrail cases).
- `eval.py` — CLI benchmark + Markdown report generator.
- `tests/test_pipeline.py` — Fast offline unit tests.
