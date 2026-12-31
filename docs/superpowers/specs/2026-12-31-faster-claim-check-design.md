# Faster Claim Check Architecture — Design (PRA-143)

**Date:** 2026-12-31  
**Branch:** `pra-143-speed`  
**Status:** Implemented (Option B — D138, [PR #109](https://github.com/psdev30/reframe.ai/pull/109); Stage 1 `claim_queries` dropped after A/B miss)

> **D138 Outcome:** Section 2 (*Stage 1 writes one search query per claim*) and Phase 2 Java `claim_queries` wiring were tested in Phase 1 A/B (v2 & v3, 3.2 cents, DeepSeek V4.1 Flash) and dropped after missing clip 14 in 4/4 runs and clip 83 in 3/4 runs. Sections 1 (`MAX_CLAIMS = 4`), 3 (streamed lead-first verification), and 4 (live-page fetch cache + in-flight deduplication) shipped in [PR #109](https://github.com/psdev30/reframe.ai/pull/109).

## Intent & Why

Claim checks in [`claim_context.py`](../../../spikes/claim-first-pipeline/claim_context.py) currently take **6 to 12 seconds** — long enough for a viewer to scroll past two or three Reels.

An earlier trial ([`decide_first.py`](../../../spikes/claim-first-pipeline/decide_first.py), D137) cut time-to-first-note to 5–7 seconds by splitting the Researcher into separate "decide" and "write" calls, capping each finding to 12 words, and removing follow-up searches. That added a 5th sequential AI call and caused it to miss clip 14 (migraines) in both runs.

Instead of patching `decide_first.py` and chasing the regressions it introduced, this design reorganizes the pipeline at a higher level to remove redundant work and overlap waiting — **without** weakening the Researcher's reasoning, **without** speculative wasted downloads, and **without** live-updating the claim badge after it appears.

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Cut Stage 2 claim-check latency from **6–12s** down toward **~4–5.5s** (with DeepSeek V4.1 Flash) while keeping **one final, non-flipping claim badge**.
  - Catch every misleading claim the current pipeline catches (including clip 14) with equal or better note quality.
  - Reduce Exa search usage and prompt bloat per Reel.
  - Avoid downloading the same live web page twice during a lookup or across nearby Reels.
- **Non-Goals:**
  - Benchmarking or switching Stage 2 models (owned by PRA-58 in another thread).
  - Changing the creator-ties track ([`option_c.py`](../../../spikes/claim-first-pipeline/option_c.py)) or starting lookups before Stage 1 finishes.
  - Changing UI layouts, badge wording rules, or the D135 rule that a misleading claim always takes the badge over a tie.
- **Anti-Goals (would make this a failure even if faster):**
  - Missing a misleading claim that the current pipeline catches.
  - Pre-fetching uncited search result URLs that get thrown away when no note is needed.
  - Flipping a claim badge from one claim to `"Several claims need context"` after it is already on screen.
  - Tuning prompts on held-out clips `162–242`, or logging/storing/searching raw captions or speech.

## Constraints

- **Independent live-page verification stays:** every shown badge and takeaway must still be verified against live fetched pages (with Exa fallback only on bot-block/slow/PDF/empty, never 404/410), failing closed to silence.
- **Privacy boundary:** captions and speech go only to our server and models; never logged, stored, cached, or sent into web searches (5-consecutive-word verbatim check enforced in both Java and Python).
- **Backward compatibility:** older Android/Mac apps that do not send `claim_queries` must continue working without HTTP 400 or broken claim checks.
- **Zero spend without approval:** ask the owner with expected cost before every paid live run.
- **Quality gate before wiring into the app:** do not replace the live app's claim check unless the reorganized version shows a good note wherever the current one does.

## Approaches Considered

1. **Patch `decide_first.py` (rejected):** Lift its 12-word cap or re-add follow-up searches to recover clip 14. Rejected because splitting decide and write adds a 5th sequential AI call, hits a 5–6s floor, and relies on fragile prompt shortcuts.
2. **Collapse the chain with speculative page pre-fetching + live-updating claim badge (revised):** Move search queries into Stage 1, pre-fetch top Exa URLs while the Researcher thinks, and show the lead note early before updating to `"Several claims need context"`. Owner rejected speculative pre-fetching (wastes ~90% of HTTP fetches when no note is needed or only 1–2 URLs are cited) and preferred not to live-update the claim badge.
3. **Collapse the chain + streamed lead-first pipelining + live-page fetch cache (chosen):** Keep one full-context Researcher and one final claim badge; eliminate duplicate work and pipeline the lead note's verification cleanly with zero wasted downloads.

## The Design

### 1. Cap claims per Reel at 4 (owner decision)
- Lower `MAX_CLAIMS` from `8` (in [`schemas.py`](../../../spikes/claim-first-pipeline/schemas.py) / [`stage1.py`](../../../spikes/claim-first-pipeline/stage1.py)) and `6` (in [`claim_context.py`](../../../spikes/claim-first-pipeline/claim_context.py)) to **4**, keeping the instruction to order them **strongest/boldest first**.
- `MAX_SEARCHES = MAX_CLAIMS + 2` in `claim_context.py` automatically drops from **8 to 6** (up to 4 upfront searches + up to 2 targeted follow-up searches when a first search doesn't clearly answer a claim).
- Cuts upfront Exa calls and Researcher search-result context by a third, trims both Stage 1 and Researcher output length, and gives Groq's 8k TPM backup more breathing room.

### 2. Stage 1 writes one search query per claim
- **Skipped Reels:** unchanged — when Stage 1 returns `should_investigate: false` (joke, ad, common sense, plain news), no queries are generated (zero extra tokens or delay).
- **Flagged Reels:** Stage 1 already reads the whole caption and speech and lists up to 4 claims. Update [`stage1.py`](../../../spikes/claim-first-pipeline/stage1.py)'s `PROMPT` so each claim comes with a clean web search query for the best evidence on it (in the model's own words, never copying 5+ consecutive words from the Reel).
- **Wire contract (backward-compatible):**
  - Stage 1's response continues returning `claims: list[str]` and `claim_query: str`, and adds an optional parallel list `claim_queries: list[str]` (1-to-1 with `claims`, capped at 4).
  - [`Stage1TriageOutput`](../../../spikes/claim-first-pipeline/schemas.py) (Python) and [`Stage1TriageOutput.java`](../../../mvp/android/src/com/reframe/app/core/Stage1TriageOutput.java) / [`ModelStage1Classifier.java`](../../../mvp/android/src/com/reframe/app/core/ModelStage1Classifier.java) / [`ContractJson.java`](../../../mvp/android/src/com/reframe/app/core/ContractJson.java) carry `claim_queries`, applying the exact same 5-word verbatim leak check (`copiesTranscript` in Java, `research.guarded` on the server).
  - In [`claim_context.py`](../../../spikes/claim-first-pipeline/claim_context.py): when `triage.claim_queries` is present and aligned with `triage.claims`, Stage 2 skips the `list_claims` LLM call (~1–1.5s saved) and launches all upfront Exa searches immediately at `t = 0`, seeding the Researcher conversation with the listed claims and their search results. When `claim_queries` is absent (e.g. older apps or if all queries were stripped), Stage 2 falls back cleanly to the existing `list_claims` turn.
- *(Agent call: keep `claims` as `list[str]` + add sibling `claim_queries: list[str]` instead of changing `claims` into objects, so existing callers, tests, tie-rating code, and older apps don't break.)*

### 3. Streamed Lead-First Researcher (pipelining without badge flipping)
- Keep the **exact same full-context Researcher prompt and schema** (no 12-word cap, no `decide_first` split, follow-up `web_search` still available).
- Add a streaming tool-call helper in [`llm.py`](../../../spikes/claim-first-pipeline/llm.py) using the existing `openai.OpenAI` client (`stream=True`, `stream_options={"include_usage": True}`), passing an optional incremental callback `on_tool_args(tool_name, partial_args)` as argument chunks arrive.
- In [`SUBMIT_TOOL`](../../../spikes/claim-first-pipeline/claim_context.py#L212-L283), the lead note fields (`decision`, `still_stands`, `correction`, `wrong_impression`, `badge`, `takeaway`, `receipts`) already come **before** `other_notes`.
- As `submit_claim_context` streams in:
  1. An incremental parser watches for the lead-note fields to complete (triggered as soon as `"other_notes"` begins or all required lead fields are parsed).
  2. Before starting any work, it applies the exact same guardrails as `objection()` and `run_claim_context()`:
     - `decision` is in `NOTES` (`write_note`, `defensible`, `evidence_split`)
     - Not overruled (`write_note` with `still_stands == "yes"`, or `defensible` with `still_stands != "yes"` or `correction == "arguable"`)
     - Non-empty `wrong_impression` (for `write_note`), valid 1–4 word `badge`, non-empty `takeaway`, and at least one cited HTTPS URL that appeared in `pages`.
  3. Only if all checks pass, a background thread **immediately** fetches those 1–2 cited URLs and runs `verify_claim` (plus `badge_repeats_claim` for `write_note`) **while the Researcher continues streaming `other_notes`**.
  4. Once the Researcher call finishes, if the draft passes `objection()` without needing a retry, the pre-started lead verification future is reused directly (no duplicate call!), and any `other_notes` are verified in parallel. If `objection()` sends the Researcher back for a retry, the stale early future is simply discarded and final verification runs on the revised draft.
  5. Wait for all note verifications to complete, then build and return **one final `ClaimContext`** — the claim badge never flips after appearing.
- **Fallback:** If a provider or test mock returns a non-streamed reply, or if a model outputs JSON keys out of order (so lead fields only finish at the end), verification simply runs after the reply completes — identical to today.

### 4. Live-Page Fetch Cache (Verifier Step B)
- Add a small, thread-safe live-page fetch cache in [`verifier.py`](../../../spikes/claim-first-pipeline/verifier.py):
  - **Per-lookup in-flight deduplication:** When multiple notes on the same Reel cite the same URL concurrently, they share one in-flight `Future` so only a single HTTP GET runs.
  - **Short-TTL cross-Reel memory cache:** Bounded LRU (**128 entries, 1-hour TTL** — *agent call*, configurable/clearable for tests) keyed by canonical page URL (`_same_page_key`).
  - **What is cached:** **Only** successful live public HTTPS fetches (`ok=True`, `source="live_fetch"`).
  - **What is NEVER cached:** Exa fallback snippets, HTTP errors, bot-blocks, 404/410 dead links, timeouts, redirects to blocked hosts, or anything derived from a Reel's caption/speech.
- Both Claim Context notes and Creator Tie verifications benefit automatically when they cite the same public page (e.g., an NIH/CDC page or an About page).

## End-to-End Flow

```text
Stage 1 (/v1/claim):
  Read caption + speech once
    → Skip? → stop (unchanged)
    → Flag? → up to 4 claims + 1 search query each

Stage 2 (/v1/investigate, Claim Check):
  1. Exa searches (up to 4 in parallel, starts at t = 0)            ~0.5s
  2. Researcher (full context, streamed):
     ├── evaluates claims + writes LEAD note                        ~1.8–2.4s
     │     └─► on valid lead note: fetch ONLY cited URLs (cached/
     │         deduped) + verify lead note in background ───────┐
     └── finishes any other_notes (0–2)                         │   ~0.8–1.0s
  3. Verifier: lead note already in progress / done ◄───────────┘
     verifies any other_notes in parallel (sharing fetch cache),
     returns ONE final claim badge                                  ~0.5–1.5s
                                                            Total:  ~3.8–5.5s
```

## Rollout & Validation Plan (Two Phases)

1. **Phase 1 — Build & Validate Offline + Small Paid A/B (before touching the live app's Stage 1/Java):**
   - Write failing offline unit tests first for every component (4-claim cap, Stage 1 query parsing/sanitization, streaming lead-note early verification trigger + guardrails + retry discard, live-page fetch cache + in-flight dedup + never-cache-errors).
   - **Ask owner for explicit spend approval** before running any paid check:
     - Check Stage 1 accuracy & latency on labelled dev clips (never clips `162–242`) with `MAX_CLAIMS = 4` + `claim_queries`.
     - Run side-by-side live comparison on dev clips `14, 21, 28, 83` (twice each) against the current pipeline (`claim_context.py`), comparing both **note quality** (must catch clip 14 and all other clips cleanly) and **end-to-end latency**.
2. **Phase 2 — Wire into Apps & Server (only if Phase 1 passes):**
   - Update shared Java core (`Stage1TriageOutput.java`, `ModelStage1Classifier.java`, `ContractJson.java`), rebuild Mac engine, and run all 4 offline test suites (pipeline, server, Android, Mac).
   - Update [`docs/design-log.md`](../../design-log.md) and **PRA-143** on Linear with measured timings, note comparison, and cost.
