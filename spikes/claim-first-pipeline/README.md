# Reframe Stage 2 Pipeline (`spikes/claim-first-pipeline/`)

The live Stage 2 code imported by `mvp/server/app.py`. Runs **Option C + accuracy-only Verifier Agent** with zero regex policing of quotes, amounts, dates, or wording.

## Flow

1. **Optional registry picker (`option_c.choose_registries`)** — asks the model which free public registries (`wikidata`, `senate_lda`, `fara`, `openfec`, `cms_open_payments`) are worth querying for this claim, or returns `[]` to skip them all.
2. **Researcher (`option_c._research_with_backup` + `research.run_research`)** — runs up to 3 Exa web searches (skipping gossip/social domains) and drafts a specific 2–4 word badge, a 1-sentence factual takeaway, and cited HTTPS URLs. Gemini goes first; Groq is backup when enabled.
3. **Verifier Agent (`verifier.verify_finding`)** — runs only when the researcher proposes a finding (`level > 0`). It sees only the creator, badge, takeaway, and cited URLs (no Reel topic, no researcher quotes). It calls `fetch_url` to confirm each link loads and read clean text (falling back to Exa text only on bot-blocks, 5xx, timeouts, or PDFs — never on `404`/`410`). Rejections and errors fail closed to silence.

## Active Files

- `schemas.py` — Pydantic v2 contract (`Stage1TriageOutput`, `Receipt`, `Stage2Verdict`), `MANUAL_TAP_EMPTY_TAKEAWAY`, and `normalize_handle`.
- `llm.py` — Gemini (`gemini-3.5-flash-lite`) and Groq (`openai/gpt-oss-120b`) client with quota handling, retry, and `/v1/services` reachability check.
- `registries.py` — Free official registry clients (Wikidata/Wikipedia, NPPES + CMS Open Payments, Senate LDA, gated OpenFEC, cached DOJ FARA).
- `web_search.py` — Exa web search (`lite` type) plus `BANNED_DOMAINS` / `is_banned_domain`.
- `research.py` — Tool-calling loop (`web_search` / `submit_finding`), badge retry helper, and `_same_page_key`.
- `verifier.py` — Accuracy-only LLM judge with safe SSRF-checked `fetch_url` tool and Exa-only fallback.
- `option_c.py` — Self-contained Option C pipeline, backup failover, CLI, and `run_stage2_verdict` adapter for `mvp/server/app.py`.
- `pra55-reels.json` — Saved list of 108 public Instagram Reel links collected from `@reframe_ai_test`.
- `tests/` — Offline unit tests (no keys, no network).

## Tests

```bash
python3 -m unittest discover -s spikes/claim-first-pipeline/tests -v
```
