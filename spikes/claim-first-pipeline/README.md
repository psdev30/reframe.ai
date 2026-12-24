# Subthread #6 — Claim-First Two-Stage Pipeline Spike

Zero-spend evaluation harness validating Reframe's **Claim-First Two-Stage Pipeline**:

1. **Stage 0 (0 ms, on-device):** Deterministic fast-path for IG Ad flags and caption/CC disclosures (`#ad`, `Paid partnership`, `Use code ...`).
2. **Stage 1 ("The Bouncer", on-device later):** Fast triage via `heuristic` rules or pluggable LLM (`llm.py`: **`openai/gpt-oss-20b`** on **Groq** Free Tier by default, or `gemini-3.5-flash-lite` on Gemini). Decides banter vs. claim and emits ONLY `{handle, display_name, domain, claim_query, mentioned_entities}` (raw CC transcripts never leave Stage 1).
3. **Stage 2, registries:** Free official registries (**Wikidata `P2003` + Wikipedia**, **NPPES NPI + CMS Open Payments 2024–2025**, **Senate LDA 2024–2025** with exact normalized client-name matching, **OpenFEC** identity-gated, cached **DOJ FARA**).
4. **Stage 2, research:** The model asks for a web search, our code runs it through **Exa** and hands back the matching passages, and the model searches again (3 at most) or submits an L0–L3 finding. There are no search keywords in our code. Gemini goes first; if it fails, Groq starts over, reusing the searches already made.
5. **Checks (`research.py`, `validator.py`):** The model invents links, quotes and years, so nothing it says is trusted. See below.

## What a web receipt must pass

- The page was in the search results we showed the model, and it is not a gossip or social site.
- The quote is at least 5 words and appears word for word in the passages we showed. On 2026-12-22, all 31 Exa passages we compared matched the live pages.
- The quote names the organization, unless the page is the organization's own site. The takeaway names it too.
- Any sum of money or large number appears in the quote or a cited filing, allowing for rounding ([`amounts.py`](amounts.py)). Only dollars prove dollars.
- Any year in the badge or the takeaway appears in the quote, this year included. A takeaway without a year gets "(checked in 2026)", which says when we looked and not that the tie is current. Invented years are cut out where that leaves a whole sentence. Otherwise the finding is dropped.

Official filings from the registries need no quote, but their years must match the filing. A web receipt's title is the page's own title, or its web address or "Web page" if that breaks a wording rule, never the model's. For Senate lobbying filings, the receipt text comes from the registry data, not the model. A sentence written from the filing shows a topic only if the filing lists it. If no receipt is left, the result is silence. If the model gives no badge, or one over four words, it is asked for one once more. Not checked: whether the exact role in the badge ("owner", "founder") matches the quote.

## Services

| Service | Key | Used for | Free allowance |
|---|---|---|---|
| Gemini (`--llm-provider gemini`) | `GEMINI_API_KEY` | Stage 2: `gemini-3.5-flash-lite` | Shown in AI Studio. The key must come from a Google project **without billing**; one with used-up prepaid credits returns HTTP 402. Google may use free-plan requests to improve its products. |
| Groq (`--llm-provider groq`) | `GROQ_API_KEY` | Stage 2 backup: `openai/gpt-oss-120b` | 200,000 tokens a day, 8,000 a minute |
| Exa | `EXA_API_KEY` | Web search, "lite" type | $10 of credit a month, about 2,500 searches |

## Prerequisites
- Python 3.12+ with `pydantic` (zero extra `pip` packages; all HTTP uses stdlib `urllib.request`).
- Optional for `--mode live`: **`GROQ_API_KEY`** (free, no card) or **`GEMINI_API_KEY`**.
- Optional for higher OpenFEC rate limits: `FEC_API_KEY` (defaults to `DEMO_KEY`).

## Compare Stage 2 providers (PRA-43)

Run `python3 compare_stage2.py` here only with free allowance on Groq and Exa and a Gemini project without billing. Set all three keys from the table above. If set, `GEMINI_LIVE_API_KEY` takes priority over `GEMINI_API_KEY`. Google may use free requests to improve its products.

The script sends each model the same two sample claim summaries about real creators outside both datasets. These are test topics, not quotes from Reels. Each model chooses its own searches. A full run uses four lookups and up to twelve Exa searches. A provider failure stops the run with a nonzero exit code. The app still uses its normal backup.

Compare the JSON lines by handle. Check the sources for the exact role and its relevance to the topic. For blood testing, check whether the model finds Function Health. Level 0 means silence. A rejected result failed validation. The time in `research_ms` excludes registry work.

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
- `research.py` — The search loop, the answer format, and the checks on what the model cites.
- `web_search.py` — Exa search.
- `registries.py` — Parallel live clients for Wikidata `P2003` + Wikipedia, NPPES NPI + CMS Open Payments, exact-match Senate LDA, gated OpenFEC, and cached DOJ FARA.
- `validator.py` — Automated enforcement of [`docs/wording-rules.md`](../../docs/wording-rules.md).
- `stage2.py` — Runs the registries, then fixed rules (`offline`) or web research (`live`).
- `dataset.json` — 28 test Reels (14 real Reels from `spikes/ig-a11y-probe/cc-coverage-sample.md` + 14 targeted tie/guardrail cases). Set `expected_level_min` ≥ 1 when a tie is known; a 0-to-N band means "answer unknown" and is not scored.
- `eval.py` — CLI benchmark + Markdown report generator.
- `tests/` — Offline unit tests.

`results-live.md` was measured on 2026-12-20 with the old keyword search. It has not been rerun: the 28 Reels need more than one day of the free Groq allowance.
