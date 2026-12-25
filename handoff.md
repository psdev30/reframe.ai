# Reframe handoff · December 24, 2026

Continue on **`pra-56/verifier-fetch-url`** (commit `7caa6f7`, branched from `origin/codex/continue-handoff` @ `558db7b`). `main` is untouched. Leave `extension/` untouched.

Read [`AGENTS.md`](AGENTS.md), [`docs/context.md`](docs/context.md), [`docs/wording-rules.md`](docs/wording-rules.md), and [`docs/design-log.md`](docs/design-log.md) before changing code.

## Latest handoff (2026-12-24 · `pra-56/verifier-fetch-url` @ `7caa6f7`)

### Commits on this branch

1. **`4d93102` — `PRA-56: Clean slate — Option C + Verifier Agent, remove legacy code`**
   - Wired `mvp/server/app.py` directly to `option_c.run_stage2_verdict` (kept the `Stage2Verdict` JSON contract unchanged for Android and Mac).
   - Built `spikes/claim-first-pipeline/verifier.py` (accuracy-only LLM judge + SSRF-safe `fetch_url` with Exa-only fallback) and `spikes/claim-first-pipeline/option_c.py`.
   - Removed legacy Stage 1 keyword rules, old Stage 2 templates/regex quote-date-amount checks/word banlists (`validator.py`, `amounts.py`, `stage1.py`, `stage2.py`), dead probes (`spikes/ig-a11y-probe/`), `/v1/dev/triage`, and old eval scripts/logs (all still in git history at `558db7b`).
   - Kept `spikes/claim-first-pipeline/pra55-reels.json` (108 public Reel links) and `docs/design-log.md`.
   - Rewrote `docs/wording-rules.md` as plain-English principles (no vague templates, no regex banlists).
   - Removed the prior `handoff.md` during the clean slate; restored here with this update.

2. **`058dd1d` — `PRA-56: Wire registries as Researcher tool, fix Exa Bearer auth, trim fetches, add verifier failover`**
   - Deleted the separate upfront `choose_registries` LLM call; added `lookup_registry` (`wikidata`, `senate_lda`, `fara`, `openfec`, `cms_open_payments`, max 3 calls) directly to `research.run_research` and `option_c.dispatch_registry_tool`, caching both searches and registry calls across Gemini → Groq failover.
   - Switched `web_search.py` Exa auth from `x-api-key` to `Authorization: Bearer`.
   - Trimmed `verifier.py` (`MAX_FETCHES = 2`, `MAX_TURNS = 5`, `MAX_FETCH_CHARS = 2000`, `DEFAULT_TIMEOUT = 5.0`), stripped `<nav>`, `<header>`, `<footer>`, `<aside>`, `<form>`, `<menu>`, added Gemini → Groq (`openai/gpt-oss-20b`) failover with URL fetch caching, and added one general badge accuracy principle (accurate direction + past roles/deals marked former or dated).

3. **`7caa6f7` — `PRA-56: Add Ctrl+F excerpt search to Verifier fetch_url`**
   - Added optional `find` parameter to `fetch_url` and `FETCH_URL_TOOL` so the Verifier can jump to a term on a long page.
   - When `find` is omitted, `verify_finding` auto-focuses using IDF-ranked paragraphs from `badge + takeaway` while preserving the opening intro and staying within 2,000 chars.
   - Caches full cleaned page text per URL key inside `verify_finding` (no duplicate HTTP downloads) and applies `find`/excerpting uniformly to both live fetches and Exa fallback text.
   - When an explicit `find` term is absent from the full page, returns opening text plus a clear `note` saying there was no match.
   - Updated `spikes/claim-first-pipeline/tests/test_verifier.py`, `spikes/claim-first-pipeline/README.md`, and `docs/design-log.md`.

### Current architecture

| Step | Where | What it does |
|---|---|---|
| Stage 0 | Phone/Mac, fixed rules | Skips ads, disclosed promos, and Reels with no words |
| Stage 1 (speech) | Mac only, Parakeet | Transcribes Reel audio locally |
| Stage 1 (claim check) | Phone/Mac, Gemma 4 E2B | Decides whether the Reel makes a claim worth checking |
| Researcher | Server (`option_c.py` + `research.py`) | Calls `web_search` (Exa, max 3) and optional `lookup_registry` (max 3) in any order; Gemini 3.5 Flash-Lite → Groq `openai/gpt-oss-120b` failover |
| Verifier Agent | Server (`verifier.py`) | Isolated accuracy-only LLM judge (Gemini → Groq `openai/gpt-oss-20b` failover) with SSRF-safe `fetch_url` (max 2 fetches, 2,000 chars, `Ctrl+F` `find` + auto-focus, Exa-only fallback on bot-block/5xx/timeout/PDF, **never** on `404`/`410`) |
| Bridge API | Server (`mvp/server/app.py`) | `POST /v1/investigate` calls `option_c.run_stage2_verdict`; fails closed to silent `L0` on errors |

### Owner decisions & hard constraints (do not undo)

- **No Python regex/keyword policing of model English.** Quote matchers, amount/date regexes, and word banlists were deleted (`PRA-57` resolved by deletion). Keep fixed rules only for Stage 0 and safety invariants (privacy, SSRF/HTTPS, fail-closed parsing).
- **No upfront `choose_registries` LLM step.** Public registries stay wired directly as the Researcher's optional `lookup_registry` tool.
- **Verifier fallback is Exa-only.** Never fall back to registry records, and never fall back on `404`/`410`.
- **Verifier is strictly accuracy-only.** Never pass the Reel topic or Researcher quotes to the Verifier (`test_verifier_prompt_omits_topic_and_researcher_quote` enforces omitting `"topic"` and `"quote"` from the initial Verifier messages and tool/system prompt).
- **No per-case prompt hardcoding.** Keep model instructions general.
- **No multi-model voting council for live Reels.** Adds scroll delay and burns 2–3× free quota; reserve multi-model voting for offline eval batches. Prefer lightweight cross-model checking (different provider for Researcher vs. Verifier) instead.
- **Privacy & zero spend.** Captions and speech stay local and unlogged. Never print/log/commit API keys. Free tiers only; ask before anything paid.
- **No Instagram automation.** The owner scrolls by hand during test runs.
- **Communication style.** Reply to the owner in short, plain sentences (avoid long paragraphs and internal variable names).

### Verification & test results

#### Offline test suites (all pass, 0 failures)

```sh
python3 -m unittest discover -s spikes/claim-first-pipeline/tests -v   # 61 passed
python3 -m unittest discover -s mvp/server/tests -v                     # 11 passed
bash mvp/android/test.sh                                                # 30 core + 11 script passed
bash mvp/mac/build_engine.sh && (cd mvp/mac && npm test)                # 44 passed
```

#### Live Smoke Test v2 (after `058dd1d`, via Groq failover)

- `@daveramsey` (budgeting apps): **shown** — `Founder of Ramsey Solutions` (`res=1.3s`, `ver=1.4s`, `total=2.7s`, 2× HTTP `200` live).
- `@aclu_nationwide` (surveillance): **silent** (no backwards `Google donor` badge; `ver=0.0s`, `res=75.0s` w/ Groq TPM wait).
- `@trevorwallace` (comedy skit): **silent** (no stale 2019 `BrüMate` badge; `total=1.0s`).
- `@daveramsey` (chair blooper): **silent** (`ver=0.0s`, `res=41.6s` w/ Groq TPM wait).
- `@drmarkhyman` (blood tests): **rejected** (`res=1.6s`, `ver=1.5s`; Wikipedia `200` top 2,000 chars missed Function Health; `functionhealth.com` `403`→Exa).
- `@paulsaladinomd` (organ meats): **rejected** (`res=28.7s`, `ver=2.8s`; top 2,000 chars missed founder proof).
- Live `POST /v1/investigate` HTTP check: returned clean HTTP `200` with `level=0` and `validation_errors=["stage2_error:QuotaError"]`, logged `lookup failed: QuotaError` with no handle leaked.

#### Live Verifier `Ctrl+F` replay (after `7caa6f7`)

- Full end-to-end live run hit Groq's daily free limit on the Researcher model (`openai/gpt-oss-120b`: 100/100 RPD used). Gemini keys in the previous cloud VM returned `400`/`401`/`402`.
- Replaying the two saved Smoke Test v2 drafts through `verifier.verify_finding(..., provider="groq", allow_backup=False, wait_for_quota=False)` (`openai/gpt-oss-20b`, **no `cached_pages` passed**):
  - **`@paulsaladinomd`:** flipped `rejected` → **approved** (`1.7s`). Verifier auto-focused `heartandsoil.co` and passed `find="Heart & Soil"` on `paulsaladinomd.com`.
  - **`@drmarkhyman`:** stayed **rejected** (`1.7s`). Verifier passed `find="co-founder"` instead of `"Function Health"`, so `_query_tokens` matched `"founder"` in an earlier Wikipedia section (`co-` was dropped for length < 3), and `functionhealth.com` returned `403` without Exa fallback in the replay.
- Direct no-LLM check on `https://en.wikipedia.org/wiki/Mark_Hyman_(doctor)` confirmed both `find="Function Health"` (1,899 chars) and auto-focus using `badge + takeaway` (1,914 chars) return `2021`, `co-founded Function Health`, and `chief medical officer`.

### Proposed changes & next steps (in priority order)

1. **Proposed `Ctrl+F` refinement in `spikes/claim-first-pipeline/verifier.py`:**
   - Blend explicit `find` terms with `badge + takeaway` tokens (or keep organization/entity names in focus and guide the Verifier to search the org name rather than a generic role word like `"co-founder"`), so searching `"co-founder"` on a long bio still surfaces the `"Function Health"` section.
   - Once a working free-tier Gemini key is active, consider raising `max_chars` for Gemini (e.g., 4,000–6,000 chars) while keeping `2,000` for Groq's 8K TPM cap.
   - Write a failing test first in `tests/test_verifier.py` before modifying behavior.
2. **Proposed cross-model checking (alternative to an LLM council):**
   - Consider defaulting Researcher and Verifier to different providers (e.g., Gemini researches, Groq `20b` verifies, with failover if either is unavailable) so a model does not grade its own work.
   - Keep multi-model voting councils strictly for offline evaluation runs.
3. **Real-Reel end-to-end test on the owner's Mac (`PRA-41`, `PRA-56`):**
   - Refresh a free-tier Gemini key in `~/.reframe.env` if needed.
   - Pull `pra-56/verifier-fetch-url` on the Mac, confirm the strip shows `Lookups: live`, and run `bash mvp/mac/run.sh --log`.
   - Owner scrolls 15–20+ Reels by hand (never automate scrolling).
   - Hand-verify every `Finding` and cited URL in `~/Library/Application Support/Reframe/results.log` and log results in `docs/design-log.md` before merging to `main`.
4. **Expand `@reframe_ai_test` follows (owner / signed-in session):**
   - Follow more varied public accounts (bold-claim creators in health/finance/politics plus harmless/comedy accounts).
5. **Linear updates (Linear was unreachable from the cloud VM):**
   - `PRA-56`: In Progress — link PR once opened and note cloud live-test caveats (`120b` RPD + Gemini `402`).
   - `PRA-57`: Ready to close once merged — old `"clean"` wording filter deleted.
   - `PRA-41`: Keep open until real-Reel badges are hand-verified on the Mac.

### Environment & API caveats

- **Gemini keys:** Previous cloud VM's `GEMINI_LIVE_API_KEY` returned HTTP `402` (credits depleted) and `GEMINI_API_KEY` returned `400`/`401` (invalid). Live tests there relied on Groq failover.
- **Groq free tier:** `openai/gpt-oss-120b` hit 100/100 RPD; free TPM is 8,000, so back-to-back calls with `wait_for_quota=True` sleep 12–55s. `openai/gpt-oss-20b` still had allowance during the replay.
- **Exa (`web_search.py`):** Uses `Authorization: Bearer <key>` (required by the cloud VM's Bearer proxy; works directly with Exa too).
- **Instagram `@reframe_ai_test`:** No saved session in the cloud VM; interactive login is unavailable in remote browser panes.

---

## Previous handoff summary (2026-12-24 · PRA-55, `codex/continue-handoff` @ `558db7b`)

Prior evaluation by Astra compared three Stage 2 research arms using Gemini 3.5 Flash-Lite + Exa (up to 3 searches) and tested narrower verification. The old eval scripts and JSONL outputs (`review_eval.py`, `cover_eval.py`, `evidence_eval.py`, `pra55-*.jsonl`) were removed during the `4d93102` clean slate and remain retrievable from git history at `558db7b`; `spikes/claim-first-pipeline/pra55-reels.json` (108 public Reel links across 9 followed profiles) remains in the tree.

- **Gemma gate replay:** 36 invented scripts passed 18 substantive topics and skipped 18 casual clips (easy paired fixtures).
- **Matched synthetic comparison (18 creator pairs, 36 topics):** Passage selector surfaced 13/18 (A), 12/18 (B), 12/18 (C) on substantive topics and 10/18 on casual controls in forced Stage 2. C requested at least one registry on all 18 topics and 13 controls.
- **Instagram cover sample (34 matched covers across 9 accounts; 104 Exa searches):** Findings shown — A: 14 (11 approved by evidence-only judge), B: 14 (10 approved), C: 18 (15 approved). C skipped all registries on 15/34 covers, took longest (13.9s median vs 9.2s A / 6.5s B), and repeated one ACLU Senate filing on four topics.
- **Key takeaway:** Asking one judge to score relevance and evidence together rejected almost everything (A: 1, B: 0, C: 0 on covers). Scoping the verifier strictly to factual evidence accepted 6/6 supported paraphrases and rejected 6/6 unsupported variations on a controlled diagnostic — motivating `pra-56/verifier-fetch-url` above.
