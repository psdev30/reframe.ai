# Faster Claim Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cut Stage 2 claim-check latency from 6–12s toward ~4–5.5s without losing accuracy on misleading claims, without speculative uncited page fetches, and without live-updating the claim badge.

**Architecture:** Cap claims at 4 (`MAX_CLAIMS = 4`, `MAX_SEARCHES = 6`), move initial search-query generation into Stage 1 (skipping the duplicate `list_claims` turn in Stage 2), stream the full-context Researcher tool call so lead-note verification starts while `other_notes` finishes generating, and add a thread-safe live-page fetch cache with in-flight deduplication in `verifier.py`. Phase 1 validates the reorganized pipeline offline and in a small paid A/B on dev clips `14, 21, 28, 83` before Phase 2 wires `claim_queries` through the shared Android/Mac Java core.

**Tech Stack:** Python 3.12 (`pydantic`, `openai`, `httpx2`, `unittest`), Java 21 (shared Android/Mac engine), Node.js 22 (Mac tests).

**Spec:** [`docs/superpowers/specs/2026-12-31-faster-claim-check-design.md`](../specs/2026-12-31-faster-claim-check-design.md)

## Global Constraints

- **Zero spend without approval:** Ask the owner with expected cost before every paid call (including OpenRouter). Offline unit tests must make zero network calls.
- **No regressions on misleading claims:** Do not wire the faster pipeline into the live apps unless Phase 1 shows a good note wherever the current pipeline does (including clip 14).
- **One final claim badge:** Never live-update a claim badge from one claim to `"Several claims need context"` after it appears.
- **Zero wasted speculative fetches:** Download only URLs the Researcher actually cites in a valid note.
- **Privacy boundary:** Never log, store, cache, or send raw captions or speech into web searches (enforce 5-consecutive-word verbatim check in both Java and Python).
- **Do not tune on held-out clips `162–242`** and **do not start the Stage 2 benchmark (`PRA-58`)**.
- **TDD first:** Write a failing test before changing behavior.
- **All 4 offline test suites must pass** before merging (`spikes/claim-first-pipeline/tests`, `mvp/server/tests`, `mvp/android/test.sh`, `mvp/mac` tests).

## Review Focus

- **Failed or bot-blocked fetches must never poison the live-page cache:** HTTP 403/404/410/500, timeouts, or Exa fallbacks must never be cached, and an in-flight failure must clean up its slot so later callers retry cleanly (pinned in Task 1).
- **Mismatched or transcript-leaking `claim_queries`:** If Stage 1 returns fewer/more `claim_queries` than `claims`, or a query copies 5+ consecutive words from the Reel, Python and Java must fall back cleanly without crashing or leaking speech into Exa (pinned in Tasks 2, 3, and 6).
- **Overruled or retried lead notes during streaming:** A streamed `write_note` with `still_stands="yes"` must never launch early verification, and if `objection()` sends the Researcher back for a retry, any pre-started verification future must be discarded (pinned in Task 4).
- **Out-of-order JSON keys, escaped strings, or non-streaming providers/mocks:** The incremental parser must handle partial JSON safely without crashing, and `run_claim_context` must fall back to normal post-turn verification when streaming isn't available or keys arrive out of order (pinned in Task 4).
- **Backward compatibility with older apps:** A `Stage1TriageOutput` without `claim_queries` must parse cleanly and fall back to the `list_claims` turn in `claim_context.py` (pinned in Tasks 2 and 3).

---

### Task 1: Live-Page Fetch Cache & In-Flight Deduplication in `verifier.py`

**Files:**
- Modify: `spikes/claim-first-pipeline/verifier.py:568-623`
- Test: `spikes/claim-first-pipeline/tests/test_verifier.py`

**Interfaces:**
- Consumes: `research._same_page_key(url: str) -> str`, existing `fetch_url` in `verifier.py`
- Produces:
  - `PAGE_CACHE_MAX = 128`, `PAGE_CACHE_TTL_SEC = 3600.0` in `verifier.py`
  - `clear_page_cache() -> None` in `verifier.py`
  - `fetch_url(..., use_cache: bool = True)` caching successful `live_fetch` results (`ok=True`, `source="live_fetch"`) and deduplicating concurrent in-flight fetches for the same canonical URL

- [ ] **Step 1: Ensure Python dependencies are installed in the test environment**

Run: `python3 -m pip install -r mvp/server/requirements.txt`
Expected: Packages install cleanly and `python3 -m unittest discover -s spikes/claim-first-pipeline/tests -p "test_verifier.py"` passes.

- [ ] **Step 2: Write failing tests for live-page caching, in-flight dedup, and never-caching errors**

In `spikes/claim-first-pipeline/tests/test_verifier.py`, add tests:
- `test_fetch_url_caches_successful_live_fetch_by_canonical_url`: Calling `fetch_url("https://example.gov/page#top")` then `fetch_url("https://example.gov/page")` invokes `_read_page` only once; calling `verifier.clear_page_cache()` causes a fresh fetch.
- `test_fetch_url_deduplicates_concurrent_in_flight_fetches`: Two threads calling `fetch_url("https://example.gov/shared")` simultaneously (coordinated via a `threading.Event` inside mocked `_read_page`) result in exactly 1 `_read_page` call and both threads receive `ok=True` with the full text.
- `test_fetch_url_never_caches_errors_bot_blocks_or_exa_fallbacks`: Calling `fetch_url` on a 403 (Exa fallback), 404 (dead link), and `OSError` (timeout) followed by a 200 live fetch invokes `_read_page` on the second call and returns `source="live_fetch"` (nothing failed/fallback was cached or stuck in-flight).
- `test_fetch_url_cache_respects_ttl_and_lru_bound`: Expired entries (simulated by advancing monotonic clock) re-fetch, and inserting `PAGE_CACHE_MAX + 1` distinct URLs evicts the least-recently-used entry.

- [ ] **Step 3: Run the new tests to verify they fail**

Run: `python3 -m unittest spikes.claim-first-pipeline.tests.test_verifier -k "fetch_url_caches or deduplicates_concurrent or never_caches_errors or respects_ttl" -v` (from repo root, or `python3 -m unittest discover -s spikes/claim-first-pipeline/tests -p "test_verifier.py" -k ...`)
Expected: FAIL (`AttributeError: module 'verifier' has no attribute 'clear_page_cache'`).

- [ ] **Step 4: Implement thread-safe live-page cache & in-flight deduplication in `verifier.py`**

In `spikes/claim-first-pipeline/verifier.py`:
- Add `PAGE_CACHE_MAX = 128`, `PAGE_CACHE_TTL_SEC = 3600.0`, an `OrderedDict[str, tuple[float, dict[str, Any]]]` cache, an in-flight `dict[str, tuple[threading.Event, dict[str, Any] | None]]`, a `threading.Lock`, and `clear_page_cache() -> None`.
- In `fetch_url(..., use_cache: bool = True)`:
  - Key by `research._same_page_key(url.strip())` (skip caching if key is empty or `not use_cache`).
  - Before calling `_read_page`: check cache under lock (evict if expired, move_to_end on hit, format cached raw `{ok, url, final_url, source, http_status, text}` with caller's `find` and `max_chars`). Note: re-check the Exa length guard `len(cached["text"]) < len(_lookup_fallback(url, cached_pages) or "")` so a caller with a longer Exa passage still gets fallback behavior if needed.
  - If another thread is currently fetching the same key, wait on its `threading.Event` outside the lock, then use the resulting raw `live_fetch` dict if `ok=True` (otherwise fall through to a fresh fetch so errors are never shared/cached).
  - On successful `live_fetch`, store a copy of the unformatted raw page dict in the LRU cache (evicting oldest if `len > PAGE_CACHE_MAX`). Always remove the in-flight slot and set its `Event` in a `finally` block.
- Ensure existing tests that mock `_read_page` across multiple calls don't collide (call `verifier.clear_page_cache()` in `TestCase.setUp` if needed, or isolate cache per test).

- [ ] **Step 5: Run verifier tests to verify they pass**

Run: `python3 -m unittest discover -s spikes/claim-first-pipeline/tests -p "test_verifier.py" -v`
Expected: PASS (all existing and new tests).

- [ ] **Step 6: Commit**

```bash
git add spikes/claim-first-pipeline/verifier.py spikes/claim-first-pipeline/tests/test_verifier.py
git commit -m "PRA-143: Cache successful live page fetches and deduplicate concurrent downloads"
```

---

### Task 2: Cap `MAX_CLAIMS = 4` and Add `claim_queries` to Stage 1 & Schema

**Files:**
- Modify: `spikes/claim-first-pipeline/schemas.py:18-22, 88-112`
- Modify: `spikes/claim-first-pipeline/stage1.py:39-103`
- Modify: `spikes/claim-first-pipeline/claim_context.py:26-27`
- Test: `spikes/claim-first-pipeline/tests/test_stage1.py`, `spikes/claim-first-pipeline/tests/test_pipeline.py`

**Interfaces:**
- Consumes: `research.has_verbatim_overlap` (for privacy filtering of queries)
- Produces:
  - `schemas.MAX_CLAIMS = 4`, `claim_context.MAX_CLAIMS = 4`, `claim_context.MAX_SEARCHES = 6`
  - `Stage1TriageOutput.claim_queries: list[str] = Field(default_factory=list)`
  - `stage1.judge(...)` returns `"claim_queries": list[str]` on flagged Reels (same length as `"claims"`, or `[]` when omitted/unusable; omitted on skipped Reels)

- [ ] **Step 1: Write failing tests for 4-claim cap and `claim_queries` in Stage 1 and `Stage1TriageOutput`**

In `spikes/claim-first-pipeline/tests/test_stage1.py`:
- `test_caps_claims_and_queries_at_four`: A Stage 1 reply with 6 claims and 6 `claim_queries` returns only the first 4 claims and 4 `claim_queries`, and `stage1.PROMPT` says `up to 4`.
- `test_returns_claim_queries_for_flagged_reels_and_omits_for_skipped`: Flagged reply with `claim_queries` returns aligned `claim_queries`; skipped reply (`unserious="yes"`) returns only `{"should_investigate": False, "why": "not serious"}` (no `claim_queries`).
- `test_mismatched_or_missing_claim_queries_falls_back_to_empty_list`: Older reply without `claim_queries`, or a reply with wrong length (`len(claim_queries) != len(claims)`), or non-string entries returns `claim_queries: []` without failing Stage 1.
- `test_claim_queries_with_five_verbatim_words_are_dropped`: If any `claim_queries` entry copies 5+ consecutive words from the Reel's caption/speech, `stage1.judge` drops `claim_queries` (returns `[]`) so Stage 2 writes fresh queries safely.

In `spikes/claim-first-pipeline/tests/test_pipeline.py` (or `test_stage1.py`):
- `test_stage1_triage_output_accepts_optional_claim_queries_and_caps_at_4`: `Stage1TriageOutput` without `claim_queries` defaults to `[]`; with 6 `claim_queries` caps at `MAX_CLAIMS` (`4`).

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest discover -s spikes/claim-first-pipeline/tests -p "test_stage1.py" -v`
Expected: FAIL.

- [ ] **Step 3: Implement 4-claim cap and `claim_queries` in `schemas.py`, `stage1.py`, and `claim_context.py`**

- In `spikes/claim-first-pipeline/schemas.py`:
  - Change `MAX_CLAIMS = 4`.
  - Add `claim_queries: list[str] = Field(default_factory=list)` to `Stage1TriageOutput` with a validator trimming whitespace, capping each string at `MAX_CLAIM_CHARS`, and slicing to `[:MAX_CLAIMS]`.
- In `spikes/claim-first-pipeline/claim_context.py`:
  - Change `MAX_CLAIMS = 4` (`MAX_SEARCHES = MAX_CLAIMS + 2` becomes `6`).
- In `spikes/claim-first-pipeline/stage1.py`:
  - Update `PROMPT`: change `up to 8` to `up to 4`, and add `- claim_queries: one short neutral web search query for each claim in claims (same order and length), searching for the best primary evidence on it in your own words (never copy 5 or more consecutive words from the caption or speech). Use [] if claims is empty.` Include `claim_queries` in the JSON key order list.
  - Update `_read(text: str, said: str = "") -> dict[str, Any]`: parse optional `claim_queries` aligned 1-to-1 with `claims` (sliced to `[:MAX_CLAIMS]`). If `claim_queries` is missing, wrong length, has empty/non-string items, or any query has `research.has_verbatim_overlap(q, said, 5)`, return `"claim_queries": []`.
  - Pass `f"{caption}\n{speech}".strip()` into `_read(...)` from `judge(...)`.
  - Also include `"claim_queries"` in `monitoring.traced(..., gives=...)` (safe because verbatim check already strips any leak, and queries are already sent to Langfuse in Stage 2).
- Update any existing unit tests that asserted `MAX_CLAIMS == 6` or `8` (check `test_claim_context.py`, `test_stage1.py`, `test_pipeline.py`).

- [ ] **Step 4: Run pipeline and server test suites**

Run:
`python3 -m unittest discover -s spikes/claim-first-pipeline/tests`
`python3 -m unittest discover -s mvp/server/tests`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spikes/claim-first-pipeline/schemas.py spikes/claim-first-pipeline/stage1.py spikes/claim-first-pipeline/claim_context.py spikes/claim-first-pipeline/tests/
git commit -m "PRA-143: Cap claims at 4 and emit aligned claim_queries from Stage 1"
```

---

### Task 3: Skip `list_claims` in `claim_context.py` When Stage 1 Supplies `claim_queries`

**Files:**
- Modify: `spikes/claim-first-pipeline/claim_context.py:352-481, 605-630`
- Test: `spikes/claim-first-pipeline/tests/test_claim_context.py`

**Interfaces:**
- Consumes: `Stage1TriageOutput.claims`, `Stage1TriageOutput.claim_queries` (Task 2)
- Produces:
  - `_research(ask, search, user_prompt, *, prelisted: list[dict[str, str]] | None = None)` in `claim_context.py`
  - `run_claim_context(...)` builds `prelisted` from `triage.claims` + `triage.claim_queries` when both are non-empty and equal length (up to `MAX_CLAIMS`), skipping the `list_claims` LLM turn and running Exa searches immediately at `t = 0`.

- [ ] **Step 1: Write failing tests for skipping `list_claims` and falling back when absent**

In `spikes/claim-first-pipeline/tests/test_claim_context.py`:
- `test_skips_list_claims_turn_when_stage1_provides_claim_queries`: Given a `Stage1TriageOutput` with 2 `claims` and 2 `claim_queries`, `run_claim_context` calls `search` immediately for both queries before any `ask` call; the very first `ask` call receives `[research.SEARCH_TOOL, claim_context.SUBMIT_TOOL]` (not `[LIST_TOOL]`), with the numbered search results already in `messages`; follow-up `web_search` still works up to `MAX_SEARCHES`.
- `test_falls_back_to_list_claims_when_claim_queries_missing_or_mismatched`: Given `claim_queries=[]` or mismatched length (`len(claim_queries) != len(claims)`), `run_claim_context` runs the normal `list_claims` first turn (`tools == [LIST_TOOL]`).
- `test_prelisted_queries_still_pass_through_guarded_privacy_filter`: Even with `prelisted` queries, `search_once` runs through `research.guarded(..., triage.said)` so 5-word verbatim overlap is still blocked.

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `python3 -m unittest discover -s spikes/claim-first-pipeline/tests -p "test_claim_context.py" -k "prelisted or skips_list_claims or falls_back_to_list_claims" -v`
Expected: FAIL.

- [ ] **Step 3: Implement `prelisted` fast path in `claim_context.py`**

In `spikes/claim-first-pipeline/claim_context.py`:
- Add helper `_prelisted_claims(triage: Stage1TriageOutput) -> list[dict[str, str]]`: returns `[{"claim": c, "query": q}, ...][:MAX_CLAIMS]` if `triage.claims` and `triage.claim_queries` are non-empty and have the same length (all non-empty strings); otherwise `[]`.
- In `_research(..., prelisted: list[dict[str, str]] | None = None)`:
  - When `prelisted` is non-empty: set `claims = list(prelisted)[:MAX_CLAIMS]`, call `look_up([c["query"] for c in claims][:MAX_SEARCHES])` immediately, and append the synthetic `assistant` tool call (`list_claims`) + `tool` response (numbered claims + search results) to `messages` before entering the `for turn in range(MAX_TURNS):` loop.
  - Inside the loop, pass `[LIST_TOOL]` only when `turn == 0 and not claims`; otherwise pass `[research.SEARCH_TOOL, SUBMIT_TOOL]`.
- In `run_claim_context(...)`: pass `prelisted=_prelisted_claims(triage)` to `_research(...)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest discover -s spikes/claim-first-pipeline/tests -p "test_claim_context.py" -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spikes/claim-first-pipeline/claim_context.py spikes/claim-first-pipeline/tests/test_claim_context.py
git commit -m "PRA-143: Skip list_claims turn in Stage 2 when Stage 1 provides claim_queries"
```

---

### Task 4: Streaming Tool-Call Support in `llm.py` + Lead-First Early Verification in `claim_context.py`

**Files:**
- Modify: `spikes/claim-first-pipeline/llm.py:132-192, 235-266`
- Modify: `spikes/claim-first-pipeline/claim_context.py:352-481, 613-710`
- Test: `spikes/claim-first-pipeline/tests/test_model_client.py`, `spikes/claim-first-pipeline/tests/test_claim_context.py`

**Interfaces:**
- Consumes: `verifier.fetch_url` cache (Task 1), `claim_context._research` (Task 3)
- Produces:
  - `llm.chat_with_tools(..., on_tool_args: Callable[[str, str], None] | None = None)` — when `on_tool_args` is provided, requests `stream=True` with `stream_options={"include_usage": True}`, invokes `on_tool_args(tool_name, accumulated_args)` as chunks arrive, and returns the exact same assembled message dict (`role`, `content`, `tool_calls`) as the non-streamed path.
  - `claim_context._extract_ready_lead(partial_args: str) -> dict[str, Any] | None` — pure incremental JSON prefix extractor that returns the lead-note fields (`decision`, `lead_claim`, `still_stands`, `correction`, `wrong_impression`, `badge`, `takeaway`, `receipts`) as soon as they are complete in the streamed `submit_claim_context` arguments (before `other_notes` finishes), or `None` if still incomplete / out of order.
  - `claim_context.run_claim_context(...)` starts lead verification (`verify_fn` + `badge_repeats_claim`) on a background thread as soon as `_extract_ready_lead` returns a valid, non-overruled lead note during streaming, reuses that future if the final draft passes `objection()` unchanged, discards it if `objection()` retries, and still returns one final `ClaimContext`.

- [ ] **Step 1: Write failing tests for streaming tool calls in `llm.py`**

In `spikes/claim-first-pipeline/tests/test_model_client.py`:
- `test_chat_with_tools_streams_tool_arguments_and_assembles_message`: Mock an SSE `text/event-stream` response delivering a `submit_claim_context` tool call across 4 chunks plus a final usage chunk. Pass `on_tool_args` callback and `usage=[]`. Assert the request body includes `"stream": True` and `"stream_options": {"include_usage": True}`, `on_tool_args` was called incrementally with growing argument strings, the returned message dict matches the assembled tool call, and `usage[0]` captured token counts.
- `test_chat_with_tools_stream_handles_429_and_unreadable_same_as_non_stream`: Streaming path still raises `QuotaError` on HTTP 429 with `wait_for_quota=False`.

- [ ] **Step 2: Write failing tests for `_extract_ready_lead` and pipelined lead verification in `claim_context.py`**

In `spikes/claim-first-pipeline/tests/test_claim_context.py`:
- `test_extract_ready_lead_parses_lead_before_other_notes_completes`: Given a truncated JSON string ending mid-way through `"other_notes": [{"number": 2, "badge": "Par...`, `_extract_ready_lead` returns the parsed lead fields (`decision`, `lead_claim`, `badge`, `takeaway`, `receipts`, `wrong_impression`, `still_stands`, `correction`). Handles escaped quotes inside strings (`\"`) and returns `None` when required fields are still incomplete or out of order.
- `test_streamed_lead_verification_starts_before_researcher_finishes_and_is_reused`: Using a streaming fake `ask` that yields lead fields, pauses on a `threading.Event` until `verify_fn` is entered, and then finishes streaming `other_notes`: assert `verify_fn` for the lead note starts *before* `ask` returns, is called only **once** for the lead note (reused, not duplicated), `other_notes` is verified after, and the final result is `"Several claims need context"`.
- `test_streamed_overruled_lead_never_starts_early_verification`: Streamed `write_note` with `still_stands: "yes"` never invokes `verify_fn` during streaming.
- `test_streamed_lead_discarded_when_objection_retries`: If the first streamed `submit_claim_context` misses a claim (triggering `objection()` retry), the early verification future is discarded and the final revised draft's note is verified and returned.

- [ ] **Step 3: Run tests to verify they fail**

Run:
`python3 -m unittest discover -s spikes/claim-first-pipeline/tests -p "test_model_client.py" -v`
`python3 -m unittest discover -s spikes/claim-first-pipeline/tests -p "test_claim_context.py" -k "extract_ready_lead or streamed_" -v`
Expected: FAIL.

- [ ] **Step 4: Implement streaming support in `llm.py`**

In `spikes/claim-first-pipeline/llm.py`:
- Add optional `on_tool_args: Callable[[str, str], None] | None = None` to `_complete(...)` and `chat_with_tools(...)`.
- When `on_tool_args` is provided:
  - Set `stream=True` and `stream_options={"include_usage": True}` on the request.
  - Iterate over chunks from `client.chat.completions.create(**request, timeout=CHAT_TIMEOUT_SEC)`.
  - Accumulate `content`, `tool_calls` (by `tc.index`: `id`, `type`, `function.name`, `function.arguments`), and final `usage` (also preserving any provider extras via `chunk.to_dict(warnings=False)`).
  - Whenever a tool call's `function.arguments` grows and its `name` is known, invoke `on_tool_args(name, accumulated_arguments)`.
  - Return the assembled response dict in the exact same shape `{"choices": [{"message": ...}], "usage": ...}` so all callers work identically.

- [ ] **Step 5: Implement `_extract_ready_lead` and pipelined lead verification in `claim_context.py`**

In `spikes/claim-first-pipeline/claim_context.py`:
- Implement `_extract_ready_lead(partial_args: str) -> dict[str, Any] | None`:
  - Walk top-level JSON key-value pairs using `json.JSONDecoder().raw_decode` (skipping whitespace/commas after `{`) to extract every *complete* top-level field without failing on the trailing incomplete field.
  - Return the dict once `"decision"` is present and either `"other_notes"` key has started or all lead fields (`"lead_claim"`, `"decision"`, `"badge"`, `"takeaway"`, `"receipts"`) are complete. Return `None` on malformed/incomplete prefix.
- In `run_claim_context(...)`:
  - Hold a tiny `early` state (`draft_key`, `verify_future`, `repeats_future`) and a shared `ThreadPoolExecutor(max_workers=2 * MAX_NOTES)` for verification.
  - Pass an `on_tool_args` callback into `llm.chat_with_tools` (and support optional streaming in `ask` for tests via a helper/parameter, keeping 100% compatibility with existing 2-arg `ask(messages, tools)` mocks).
  - When `tool_name.endswith("submit_claim_context")` and `early` hasn't fired for the current turn:
    - Call `_extract_ready_lead(partial_args)`.
    - Validate with the exact same guardrails: `decision in NOTES`, not overruled (`write_note` + `still_stands == "yes"`, or `defensible` + `still_stands != "yes"` or `correction == "arguable"`), non-empty `wrong_impression` for `write_note`, 1–4 word `badge`, non-empty `takeaway`, and non-empty `_cited_urls(lead, pages)`.
    - If valid, submit `check(lead_tuple)` (and `repeats(lead_tuple)` if `write_note`) to the verification pool immediately and record `draft_key = (lead_claim, badge, takeaway, tuple(urls), decision)`.
  - Reset `early` at the start of any retry turn if `objection()` sends the Researcher back.
  - After `_research(...)` returns the final `draft`: if `early` matches the final lead note's `draft_key`, reuse its `verify_future` and `repeats_future` directly instead of submitting a duplicate verification; otherwise submit normally (and ignore any stale early future).
  - Wait for all futures and construct the single final `ClaimContext`.

- [ ] **Step 6: Run full Python test suites**

Run:
`python3 -m unittest discover -s spikes/claim-first-pipeline/tests`
`python3 -m unittest discover -s mvp/server/tests`
Expected: PASS (all existing + new tests).

- [ ] **Step 7: Commit**

```bash
git add spikes/claim-first-pipeline/llm.py spikes/claim-first-pipeline/claim_context.py spikes/claim-first-pipeline/tests/test_model_client.py spikes/claim-first-pipeline/tests/test_claim_context.py
git commit -m "PRA-143: Stream Researcher tool call to pipeline lead-note verification"
```

---

### Task 5: Phase 1 Live A/B Validation Gate (Paid — Requires Owner Approval First)

**Files:**
- Modify (if needed for timing output): `spikes/claim-first-pipeline/decide_first.py` (or a small CLI flag in `decide_first.py` / `e2e_compare.py` to print Stage 1 + Stage 2 breakdown)
- Update: `docs/design-log.md` (record new decision entry with measured timings, note comparison, and exact cost)

**Interfaces:**
- Consumes: Tasks 1–4
- Produces: Measured side-by-side comparison on dev clips `14, 21, 28, 83` (twice each) comparing old flow (6 claims, `list_claims` turn, non-streamed) vs. new flow (4 claims, Stage 1 `claim_queries`, streamed lead-first, live-page fetch cache), plus Stage 1 check on labelled dev clips (never `162–242`).

- [ ] **Step 1: Ask the owner for explicit spend approval before any paid call**

Present the exact commands and estimated cost (roughly **~3–4 cents** total for freezing Stage 1 with the new prompt + 2 runs each on clips `14, 21, 28, 83` for new vs. baseline). **Wait for explicit yes** (and `OPENROUTER_API_KEY`).

- [ ] **Step 2: Run the Phase 1 A/B on dev clips `14, 21, 28, 83` (twice each) + Stage 1 check**

Compare:
1. Does the new pipeline catch **clip 14** in both runs and produce good notes on **21, 28, 83** wherever the baseline does?
2. What is the end-to-end Stage 2 latency (and breakdown: Exa search, Researcher stream, overlap saved, Verifier) vs. baseline?
3. Did Stage 1 accuracy or latency regress on labelled dev clips?

- [ ] **Step 3: Gate check with the owner**

Share the side-by-side notes, timings, and exact spend with the owner. Proceed to Task 6 **only if** quality holds on all 4 clips (including clip 14) and latency improves meaningfully.

---

### Task 6: Phase 2 — Wire `claim_queries` Through Shared Java Core, Rebuild Mac Engine & Close Out

**Files:**
- Modify: `mvp/android/src/com/reframe/app/core/Stage1TriageOutput.java`
- Modify: `mvp/android/src/com/reframe/app/core/ModelStage1Classifier.java`
- Modify: `mvp/android/src/com/reframe/app/core/ContractJson.java`
- Test: `mvp/android/src/com/reframe/app/core/CoreTestRunner.java`
- Update: `docs/design-log.md`, Linear ticket `PRA-143`

**Interfaces:**
- Consumes: `claim_queries` JSON field returned by `/v1/claim` (Task 2) and accepted by `/v1/investigate` (Task 3)
- Produces:
  - `Stage1TriageOutput.claimQueries: List<String>` + `withClaimQueries(List<String>)`
  - `ModelStage1Classifier` reads `claim_queries` from `/v1/claim`, strips/drops them if length mismatches `claims` or any entry triggers `copiesTranscript(...)` (5-word verbatim leak check)
  - `ContractJson.serializeStage1` emits `"claim_queries"` and `parseStage1` reads `"claim_queries"` (defaulting to empty list when absent)

- [ ] **Step 1: Write failing Java core tests in `CoreTestRunner.java`**

Add tests verifying:
- `ModelStage1Classifier` preserves aligned `claim_queries` from `/v1/claim` and drops them when any query copies 5+ consecutive words from the caption/speech or when count mismatches `claims`.
- `ContractJson.serializeStage1` and `parseStage1` round-trip `claim_queries`, and `parseStage1` handles older JSON without `claim_queries`.

- [ ] **Step 2: Run Android core tests to verify they fail**

Run: `bash mvp/android/test.sh`
Expected: FAIL (compile error / missing `claimQueries`).

- [ ] **Step 3: Implement `claimQueries` in Java core**

Update `Stage1TriageOutput.java`, `ModelStage1Classifier.java`, and `ContractJson.java` to carry, sanitize (`copiesTranscript`), and serialize/parse `claim_queries` (capped at 4).

- [ ] **Step 4: Run all 4 offline test suites (pipeline, server, Android, Mac)**

Run:
```bash
python3 -m unittest discover -s spikes/claim-first-pipeline/tests
python3 -m unittest discover -s mvp/server/tests
bash mvp/android/test.sh
bash mvp/mac/build_engine.sh && (cd mvp/mac && npm ci && npm test)
```
Expected: All 4 suites PASS.

- [ ] **Step 5: Record decision & results in `docs/design-log.md`, commit, and update Linear `PRA-143`**

Add the new decision entry to `docs/design-log.md` with reason, measured timings, note quality comparison, cost, and source; commit; and post a summary comment on `PRA-143`.
