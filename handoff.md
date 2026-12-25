# Reframe handoff · December 25, 2026

Continue on **`pra-58/real-video-benchmark-dataset`** (branched from `main` @ `136f1df`, which includes merged `PRA-56` and `PRA-43`). Leave `extension/` untouched.

Read [`AGENTS.md`](AGENTS.md), [`docs/context.md`](docs/context.md), [`docs/wording-rules.md`](docs/wording-rules.md), and [`docs/design-log.md`](docs/design-log.md) before changing code.

## Latest handoff (2026-12-25 · PRA-58 · `pra-58/real-video-benchmark-dataset`)

### Resume here · PRA-58 in progress

**Shofo checkpoint** · First 17 screened. 13 excluded, 2 held (crime narration and sulfur skincare), 2 proposed. Three more public dataset examples bring the [review additions](spikes/claim-first-pipeline/README.md#review-the-shofo-additions) to five provisional silence controls. The local review page with Shofo enabled validated 177 records. 101 pipeline tests passed. The original 172 and scoring inputs are unchanged. No human approvals yet.

**Public sourcing checkpoint** · 102 English subtitle tracks from 28 additional handles recovered from public TikTok embeds. See [recovery instructions](spikes/claim-first-pipeline/README.md#recover-public-v2-candidates). All 102 local records matched their digests and two independent re-downloads matched. This pool is unscored. Check speakers, disclosure, timeline, relevance and sources before proposing labels. No paid calls. The paired runner also supports blinded draft grading and separate factual support and relevance judgments.

**Paired development checkpoint** · [PRA-58 runner](spikes/claim-first-pipeline/README.md#paired-development-evaluation) and seven offline tests added. 93 pipeline tests passed. The freeze step fetched 31 pages for 18 creators and covered all 45 v1 development claim cases. Snapshot SHA-256 of canonical JSON was `2c8f61950247aad55a5cf892b0c4b7ce9a1e5b946ed9c14036aeab859186ebc6`. Recreate from the manifest and check for drift if the local cache is gone. This is a coverage check only. No model scores, live retrieval comparison or paid inference yet.

**Checkpoint `7af311a`** added the offline review interface, tests and 17 unlabeled candidates. V1 still has 172 provisional clips, 66 eligible for Stage 2 and zero human approvals. No paired OpenRouter run has started. Spend remains $0. All 86 pipeline tests passed. Browser checks covered save, reload, flag, export and import at mobile width.

**Next task** is screening the 102 public candidate records and checking evidence. Screening is separate from the paired runner. See the targets below. For the later paired comparison, reuse each Researcher draft across both arms. Start with fixed evidence before full retrieval.

On a fresh checkout, use the latest remote branch tip, run `python3 -m unittest discover -s spikes/claim-first-pipeline/tests` from the repo root, then change into `spikes/claim-first-pipeline/`. Regenerate the local review page with `python3 review_clips.py`. Review decisions live in browser storage or the owner's private export. Never commit those files.

To recover the candidate source on a new machine, download [the pinned Shofo metadata](https://huggingface.co/datasets/Shofo/shofo-tiktok-general-small/resolve/93625fe8042be012276b2d88fd27860c4ee68200/metadata.parquet) to `/tmp/shofo_metadata.parquet`. SHA-256 is `ffeaafb1a8e27181d1869eab09c5ff0d6f371b4c5e2b9aa9f14b9e9977b59809`. This DuckDB check returned 17 matches and 17 distinct IDs without printing any clip text.

```sql
SELECT count(*), count(distinct c.video_id)
FROM read_json_auto('datasets/v2_candidates.json') c
JOIN read_parquet('/tmp/shofo_metadata.parquet') s
ON CAST(s.video_id AS VARCHAR) = c.video_id AND s.creator = c.creator AND s.web_url = c.url
WHERE length(s.transcript) >= 120
```

**At each milestone** update this section with completed work, tests, blockers and the next action. Commit and push to `origin/pra-58/real-video-benchmark-dataset` and verify the remote SHA. Keep partial progress recoverable without this VM.

### V1 checkpoint

1. **`222252c` — `PRA-58: add creator-disjoint real-video benchmark dataset` (v1 checkpoint)**
   - Added [`spikes/claim-first-pipeline/datasets/real_clips_dev.json`](spikes/claim-first-pipeline/datasets/real_clips_dev.json): **121 clips / 48 creators / 33 positives (`show`) / 45 Stage 2 clips (`should_investigate=True`)**.
   - Added [`spikes/claim-first-pipeline/datasets/real_clips_heldout.json`](spikes/claim-first-pipeline/datasets/real_clips_heldout.json): **51 clips / 28 creators / 14 positives (`show`) / 21 Stage 2 clips (`should_investigate=True`)**.
   - Total v1: **172 kept real English spoken clips** (50 Instagram Reels + 122 TikToks), **76 unique creators**, zero creator overlap between `dev` and `heldout`.
   - Added [`spikes/claim-first-pipeline/real_clips_dataset.py`](spikes/claim-first-pipeline/real_clips_dataset.py) (Pydantic schema, `load_split`, `load_stage2_cases`, `has_verbatim_overlap`, `validate_dataset_splits`) and 7 offline TDD unit tests in [`spikes/claim-first-pipeline/tests/test_real_clips_dataset.py`](spikes/claim-first-pipeline/tests/test_real_clips_dataset.py).
   - Updated [`docs/design-log.md`](docs/design-log.md) with Decision **D34** and a `2026-12-25` log entry.
   - Offline tests passing on `222252c`: **82 pipeline**, **17 server**, **30 Java core + 11 Android script**. (Mac tests were not run because shared core was untouched.)
   - **Spend so far:** \$0.

### Label accuracy status

- All v1 labels were created after reading full clip transcripts and checking live HTTPS primary/official/Wikipedia/government/press URLs.
- All v1 records are marked `human_reviewed: false` pending full owner review in [PRA-59](https://linear.app/prateekjukalkar/issue/PRA-59).
- `validate_dataset_splits` enforces creator disjointness, unique IDs/URLs, real `instagram.com`/`tiktok.com` URLs, `>= 120` char transcripts, zero 5-consecutive-word overlap between `claim_query` and raw `caption`/`transcript`, and non-empty `verified_sources` on every `show` record.

### Currently in progress: v2 dataset expansion (Phase 1)

- Goal: expand from 19 positive creators / 66 Stage 2 clips to roughly **35–42 positive creators / ~120–150 Stage 2 clips**, preserving 100% of v1's creator split assignments.
- Planned additions (~31 verified public TikTok creators, up to 3 usable EN clips each + 16 ordinary claim-making clips from `shofo_metadata.parquet`):
  - 8 CMS Open Payments pharma doctors (`dermguru`, `rubin_allergy`, `drdendy`, `dermatologysurgeon`, `shereeneidriss`, `doctoryoun`, `drspencer`, `drkarlnadolsky`)
  - 4 mid-tier wellness founders (`biolayne`, `flavcity`, `docamen`, `drgabriellelyon`)
  - 5 mid-tier finance/crypto founders & former-tie creators (`kevinolearytv`, `herfirst100k`, `yourrichbff`, `raoulpal`, `humphreytalks`)
  - 7 lobbying / think-tank / former-tie political media accounts (`nra`, `humanrightscampaign`, `greenpeaceusa`, `catoinstitute`, `theyoungturks`, `tuckercarlson`, `breakingpoints`)
  - 7 clean-doctor / straight-news hard negative controls (`doctormike`, `drdrayzday`, `mamadoctorjones`, `drjengunter`, `npr`, `apnews`, `cnbc`)
  - 16 ordinary claim-making clips from `shofo_metadata.parquet`
- All 40 v1 URLs returned HTTP 200. Evidence quality remains open. The Gundry MD about page yielded only a heading and store promotion. See D35.

### Next steps

0. Screen the public pool and resolve holds in the [Shofo shortlist](spikes/claim-first-pipeline/datasets/v2_candidates.json). Keep them out of scoring until checked. Preserve all existing creator assignments.

1. After expansion, complete [PRA-59](https://linear.app/prateekjukalkar/issue/PRA-59) using the [offline review page](spikes/claim-first-pipeline/README.md#human-review). Review every clip, resolve flags, regenerate and reapprove any changed records before final scoring.
2. Build and run the Thread 1 (`PRA-58`) Researcher-only vs. Researcher+Verifier benchmark script on the dataset (**ask owner before any paid OpenRouter spend**).
3. Thread 2 (`PRA-39`, tiny custom-trained on-device Stage 1 claim detector) stays **deferred** until Thread 1 finishes.
4. Linear is reachable. Mention `PRA-58` in PR title/description once ready to open a PR.

---

## Previous handoff (2026-12-24 · `pra-56/verifier-fetch-url` @ `7caa6f7`)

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
