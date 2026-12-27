# Reframe Design: Simultaneous Claim Context Alongside Creator Ties

- **Date:** 2026-12-27
- **Status:** Approved 2026-12-27 and built (Android not yet run). Where this differs from `docs/design-log.md` D59 to D61, the log is newer: with nothing found by 12 seconds, the server waits until 18
- **Branch:** `pra-58/real-video-benchmark-dataset` (synthesized with merged PR #20 / `PRA-68`, ready to merge into `main`)
- **Related docs:** [`docs/context.md`](../../context.md) · [`docs/wording-rules.md`](../../wording-rules.md) · [`docs/design-log.md`](../../design-log.md) · [`docs/reel-dwell-time-research.md`](../../reel-dwell-time-research.md)
- **Visual mockup reference:** [`2026-12-27-claim-context-mockup.html`](2026-12-27-claim-context-mockup.html) (standalone offline HTML — open in any browser; light/dark mode, all 3 native states, `Context first` vs. `Tie first` preview toggle, zero manual fact-check button, and Subthread #5 + Claim Context Figma token specs).

> **Relationship to `D1`:** This design expands/revises the *"instead of fact-checking"* clause of `D1` (*Show context, not verdicts* in [`docs/design-log.md`](../../design-log.md#d1-show-context-not-verdicts)). Reframe still avoids `"TRUE" / "FALSE"` stamps and motive accusations, and now adds neutral, source-backed **Claim Context** ("added context") automatically alongside documented creator ties.

> **Open Decisions Before Implementation (Awaiting Owner Sign-Off):**
> An independent builder review pass already settled 3 engineering items in this draft (Q1 manual taps on disclosed ads / no-claim Reels stay Ties-only; Q3 any attempted track error when no finding returns triggers *"The lookup did not finish…"* per `W7`, including Verifier `status == "error"`; Q5 pass `handle`/`display_name` strictly for satire and first-person resolution with an anti-bias prompt rule — see §6). **PR #20 (`PRA-68` `transcript_summary`, plus the `LiteRtModel.java` token-budget fix and `option_c.py` cache hardening) is now merged into `pra-58/real-video-benchmark-dataset` (`7104af8`).** Once this branch merges into `main`, only two owner confirmations remain before running `writing-plans`:
> 1. **Spec approval:** Sign off on this design doc and the 11 *(agent call)* items in §6.
> 2. **Phase 1 eval data & spend:** Start with a 15–20 case synthetic benchmark *(recommended)* vs. wait for owner-supplied real Reel transcripts; keep calibration strictly `$0` free-tier paced *(default per `AGENTS.md`)* vs. approve a small paid OpenRouter/Exa cap (e.g., `<= $2`).

---

## 1. Intent & Why (Owner-Decided)

### Background & What Prompted This Design
- Earlier work considered adding fact-checking via an opt-in *"Check this claim"* button inside the expanded creator-tie card.
- The owner split this into a dedicated design thread and ruled out the manual button: viewers scroll Instagram Reels passively and will not tap a badge, read a creator tie, and then tap again to run a fact-check — and a tie-only trigger misses misinformation from creators with no documented corporate ties.
- At the owner's request, we reviewed **X Community Notes** (`twitter/communitynotes`, `xai-org/community-writer` Apache 2.0, and `arXiv:2609.40067v1`), leading directly to the neutral *"Added context"* framing, 3-way writer bail-out, independent live-URL verifier, and X's **"changes the takeaway" materiality rule** (*"accuracy is necessary, not sufficient"*).
- The owner confirmed: (a) native simultaneous Ties + Claim Context (**Approach 1:** two parallel tracks + deterministic code merge, no third synthesizer LLM), (b) `"Context"` / `"Claim context"` wording for now, leaning toward showing Claim Context first when both exist (easy to flip later), and (c) stay at `$0` during exploration (ask before spending), while designing cleanly for production quality since paid APIs are expected once Reframe has real users.

### Core Product Decision
Viewers scroll Instagram Reels passively. Almost nobody will notice a creator-tie pill, tap it, read the card, and then tap a second *"Check this claim"* button to trigger a fact-check. If fact-checking requires an extra click, it effectively never happens.

**Core product decision:** Claim Context ("fact-checking") is a **first-class, automatic part of Reframe** that runs at the same time as creator-tie lookups whenever Stage 1 detects a claim. Reframe surfaces creator ties, materially misleading claims, or both together in one card.

**Cost posture:** Zero-spend free tiers remain the rule during exploration and early development (ask before any paid run). However, the architecture should **not** be crippled around a tiny free tier — once Reframe has real users, paid API usage is expected and acceptable.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
- Run creator-tie investigation and Claim Context checking **automatically in parallel** whenever Stage 1 detects a claim.
- Surface verified **Claim Context even when no creator tie is found**, so misleading claims from everyday accounts are still caught.
- Borrow X Community Notes' **materiality bar** (`twitter/communitynotes`, `xai-org/community-writer`): *"accuracy is necessary, not sufficient"* — only show Claim Context when the evidence **materially changes what a viewer takes away** from the Reel.
- Match Reframe's existing fail-closed verification bar: an independent Verifier opens cited HTTPS links via `fetch_url` (Exa passage fallback only on bot-block / 5xx / timeout / non-text/PDF, **never** on `404` or `410`) and confirms every factual detail.
- Ship in two phases:
  - **Phase 1:** Server-side Claim Context module, parallel merge orchestrator, offline tests, and a small labeled evaluation set.
  - **Phase 2:** Shared Java contract (`mvp/android/src/com/reframe/app/core/`) plus Android and Mac overlay UI updates.

### Non-Goals
- **No crowd voting or bridging algorithm in v1.** X's matrix-factorization bridging requires ~10+ raters who historically disagree and takes hours, whereas Reframe runs live during a 5–10 second scroll with no user base yet.
- **No video-frame or screenshot verification** (deepfakes, edited clips, recycled footage). Avoiding `takeScreenshot()` preserves Android Play Store guardrails documented in `docs/context.md` (Subthread #2). v1 checks **spoken and caption claims** only.
- **No third "synthesizer" LLM** blending creator ties and Claim Context into a single prose paragraph.
- **No SSE/WebSocket streaming in v1.** Keep the single `POST /v1/investigate` HTTP JSON response; the JSON contract stays structured so progressive streaming can be added later without changing the payload shape.
- **No Claim Context on disclosed ads** (`ig_ad` or `in_post_disclosure`) in v1 — keep Stage 0 and Stage 1 untouched. Disclosed ads stay silent automatically, and manual taps on disclosed ads (or Reels where Stage 1 found no claim) remain Ties-only because `Stage0Rules.java` emits `domain="none"` without a claim summary *(agent call)*.
- **No inert `Helpful? Yes / No` rating buttons** in the shipped Android/Mac apps until a backend store/cache exists to consume those votes *(agent call)*.

### Anti-Goals
- Pedantic nitpicks that do not change the viewer's takeaway (for example, correcting *"50%"* to *"48%"* when the core point stands).
- Preachy `"FALSE"`, `"MISINFORMATION"`, or `"DEBUNKED"` labels, partisan framing, or motive claims (*"lying because they own Company X"*).
- False clearance messages (*"Claim looks accurate!"*, *"No misinformation found"*).
- Dropping a verified tie because the Claim Context track errored or timed out — or vice versa.
- Sending raw captions or speech transcripts off-device, or introducing Python regex/keyword banlists to police model English.

---

## 3. Constraints & Integration with the Existing System

- **Privacy boundary (`AGENTS.md`, `D7`):** Raw Instagram captions and transcribed speech stay strictly on-device and unlogged. `mvp/server/app.py` keeps rejecting `cc_chunks`, `raw_cc`, `transcript`, and `caption_line_1` with HTTP 400.
- **Stage 1 handoff (`PRA-68` alignment):** Checking a claim needs the **testable assertion**, not just a broad 2–3 word topic. **PR #20 (`PRA-68`) is now merged into `pra-58/real-video-benchmark-dataset` (`7104af8`)**, adding optional `transcript_summary: str | None = Field(default=None, max_length=600)` (up to 60 words paraphrased on-device, stripped of 5-word transcript copies), sharpening `claim_query` to the specific claim, and raising `LiteRtModel.java` token budgets (`MAX_ANSWER_TOKENS` `128 → 256`, `MAX_TOKENS` `1024 → 1536`) so `transcript_summary` JSON responses do not truncate.
  - The Claim Context track reads `claim_query`, `transcript_summary` (when present), `domain`, and `mentioned_entities`, plus `handle` and `display_name` strictly to resolve first-person references (*"our study"*, *"I passed…"*) and recognize obvious satire/parody accounts (such as `@theonion`) with an explicit anti-bias prompt rule *(agent call)*.
  - If an older client omits `transcript_summary`, fall back to `claim_query`; if that string is too vague to check a specific claim, the Researcher returns `not_enough_evidence` or `no_note_needed` and stays silent.
- **Manual tap with no claim:** On non-ad Reels where Gemma detects a claim during a manual tap (`trigger_reason == "claim_detected"`), both tracks run. When `Stage0Rules` or Gemma emits `domain == "none"` with no `transcript_summary` (disclosed ads or Reels where Stage 1 found no claim), skip Claim Context (0 extra LLM calls) and run only the Ties track to answer *"who is this creator?"* *(agent call)*.
- **Latency budget:** Per [`docs/reel-dwell-time-research.md`](../../reel-dwell-time-research.md), cold Stage 2 holds until ~3s and targets ≤10.5s total arrival. The client HTTP timeout is 20s.
- **No Python regex policing of model English (`D29`, `AGENTS.md`):** Fixed code rules remain strictly for Stage 0, privacy enforcement, HTTPS/SSRF safety, and fail-closed schema parsing.
- **Model selection & failover (`D30`, `D32`):** Support independent provider/model selection and live failover across `gemini`, `groq`, and `openrouter` for both the Claim Context Researcher and Claim Context Verifier, with fallback disabled during offline/eval comparisons.
- **Shared Java engine:** Any change to `mvp/android/src/com/reframe/app/core/` affects both Android and Mac apps. All four offline test suites (`spikes`, `mvp/server`, `mvp/android`, `mvp/mac`) must pass.

---

## 4. Approaches Considered

| Approach | Summary | Tradeoffs | Decision |
|---|---|---|---|
| **1. Two Parallel Tracks + Deterministic Code Merge** | Run the existing Ties track (`option_c.py` + `verifier.py`) and a new Claim Context track concurrently in `ThreadPoolExecutor`, then merge their verified outputs in plain Python. | Keeps wall-clock latency close to today; isolates specialized prompts so Ties does not regress; lets each track be evaluated independently; costs ~2× LLM and Exa calls per claim Reel. | **Picked (owner-decided)** |
| **2. Single Combined Researcher + Single Verifier** | Expand `option_c.py`'s prompt so one loop hunts both creator ties and factual accuracy, then verify all cited links in one call. | Cheaper (~1.2–1.5× calls), but sequential tool loops risk pushing latency past 8–10s, and models tend to stop early once they find whichever track is easier. | Rejected |
| **3. Opt-In Button Inside the Card** | Keep Stage 2 ties-only and add a *"Check this claim"* button inside the expanded card. | Saves quota, but passive viewers will not tap twice and wait — and it completely misses misinformation from creators without documented ties. | Rejected (owner-decided) |

**Why deterministic code merge instead of a synthesizer LLM:** Feeding both tracks into a third LLM adds scroll latency and invites the model to invent motives (*"Because he co-founded X, he exaggerates Y"*), violating `docs/wording-rules.md`. Stacking both verified sections inside the same card lets the viewer connect the dots in half a second while every sentence stays directly backed by a source.

---

## 5. Detailed Design

### 5.1 Inspiration Borrowed from X Community Notes

From inspecting [`twitter/communitynotes`](https://github.com/twitter/communitynotes) (`template-api-note-writer/src/note_writer/write_note.py`), [`xai-org/community-writer`](https://github.com/xai-org/community-writer) (`writer.toml` `cn_rejector_1`, Apache 2.0), and `arXiv:2609.40067v1` (where the open-source AI Community Writer generates 52% of displayed helpful notes on X):

- **Adopted:** Neutral *"Added context"* framing (no `FALSE` stamps), short <= 280-char notes with primary links, explicit 3-way writer bail-out (`write_note` / `no_note_needed` / `not_enough_evidence`), live HTTP link checking, and the **materiality rule**: *"Accuracy is necessary, not sufficient. Once you are satisfied the note is accurate, the decisive question is whether it materially changes what a reader takes away from the post."*
- **Skipped:** Multi-sample voting (`num_samples = 5` — too slow and costly per live Reel), full-page screenshot matching (Play Store risk), and crowd bridging ratings (deferred until Reframe has real users and a shared cache).

### 5.2 Claim Context Researcher (`spikes/claim-first-pipeline/claim_context.py`)

Runs a lean tool-calling loop (reusing or mirroring `research.run_research`, max 3 searches, max 8 turns):

- **Inputs:** `claim_query`, `transcript_summary` (if present), `domain`, `mentioned_entities`, plus `handle` and `display_name` strictly to resolve first-person references (*"our study"*, *"I passed…"*) and recognize obvious satire/parody accounts (such as `@theonion`) *(agent call)*. Include an explicit anti-bias prompt rule: *"Evaluate the factual claim strictly on primary evidence; never dismiss, weaken, or accept a claim based on who posted it."*
- **Tools:** `web_search` (Exa) and `submit_claim_context`. **No `lookup_registry` tool** *(agent call)* — `senate_lda`, `openfec`, `cms_open_payments`, `fara`, and `wikidata` answer who-is-behind-the-creator questions, whereas clinical guidelines, official statistics, and primary studies live on the open web.
- **Explicit 3-way decision:**
  - `write_note`: A concrete, checkable factual claim in the Reel has authoritative primary evidence that **materially changes what a viewer takes away**.
  - `no_note_needed`: Opinion, joke/satire/hyperbole, personal anecdote, future prediction, broadly accurate claim, or minor inaccuracy that does not change the takeaway (e.g., *"50%"* vs. *"48%"*).
  - `not_enough_evidence`: The claim may be questionable, but search results did not return solid authoritative evidence.
- **Fields when `decision == "write_note"`:**
  - `badge`: 2–4 plain, neutral words naming the specific issue and true on its own (e.g., `Unproven 90% stat`, `Outdated 2019 figure`, `No clinical backing`). Never `"FALSE"`, `"Liar"`, or generic `"Fact check"`.
  - `takeaway`: 1–2 plain, neutral sentences (target ≤280 characters) summarizing what primary sources show, with dates/numbers when available, phrased so readers across perspectives can accept it, with zero motive claims.
  - `context_category`: `factual_error | missing_important_context | outdated_information | unverified_or_disputed | none` (used for evaluation/logging, not shown as a harsh verdict label).
  - `receipts`: 1–2 real HTTPS URLs returned by `web_search` from authoritative/reputable sources (government/public-health agencies, official datasets, peer-reviewed studies, filings, reputable named-source journalism; no Reddit, TMZ, rumors, or partisan op-eds).
- **Incomplete or malformed drafts:** Any missing `badge`, `takeaway`, or valid HTTPS receipt URL fails closed to silent.

### 5.3 Claim Context Verifier

- **Leave the existing Ties verifier ([`spikes/claim-first-pipeline/verifier.py`](../../../spikes/claim-first-pipeline/verifier.py)) untouched** so Ties accuracy-only invariants (including `test_verifier_prompt_omits_topic_and_researcher_quote`) never regress.
- Reuse `verifier.fetch_url` (SSRF-safe HTTPS-only, max 2 fetches, chrome stripped, `Ctrl+F` `find` + IDF auto-focus, Exa fallback only on bot-block/5xx/timeout/non-text/PDF, **never** `404`/`410`) and provider failover logic.
- **Inputs:** `handle`, `display_name` (with the same anti-bias rule as §5.2: strictly for first-person references and obvious satire/parody detection) *(agent call)*, `claim_query`, `transcript_summary` (if present), draft `badge`, draft `takeaway`, and `cited_urls`. Still **never** pass Researcher quotes — the Verifier must judge against the page text it actually loaded. Passing the Reel's claim summary is required here (unlike Ties) because checking **materiality** requires comparing the note against what the Reel claimed.
- **Approve only when all three hold:**
  1. **Source proof:** At least one credible cited source loaded and proves every factual detail, number, date, and attribution in both `badge` and `takeaway` (no extra unproven claims).
  2. **Materiality ("changes the takeaway"):** Modeled on X's `cn_rejector_1` prompt — reject accurate-but-trivial nitpicks, notes attached to jokes/opinions/predictions, or notes that simply echo or agree with the speaker.
  3. **Neutrality & source quality:** Neutral cross-perspective wording, no motive claims, no gossip or partisan commentary.
- Fails closed to silent on rejection, dead links, invalid tool responses, or provider errors.

### 5.4 Parallel Orchestration, Timeouts & Deterministic Merge

- Keep `option_c.run_option_c` and `option_c.run_stage2_verdict` callable standalone for existing Ties evals and tests.
- Add a combined orchestrator (e.g., `run_stage2_combined`) used by [`mvp/server/app.py`](../../../mvp/server/app.py) that submits both tracks to a `ThreadPoolExecutor(max_workers=2)`.
- **Soft merge deadline:** Wait up to **12 seconds** *(agent call)* for both tracks (leaving headroom inside the client's 20-second HTTP timeout). If one track finishes with a verified finding and the sibling raises an error or exceeds the deadline, return the verified finding immediately and append a prefixed error marker (e.g., `claim_context_error:TimeoutError` or `tie_error:QuotaError`) to `validation_errors`. Never leak handles, claims, or error messages in logs (exception type only, matching existing `app.py`).
- **4-case deterministic merge (no third LLM):**

| Ties track | Claim Context track | Collapsed pill (top-right) | Expanded card |
|---|---|---|---|
| Verified | Verified | Violet Claim Context pill (`ⓘ <claim badge>`) + compact `+Tie` chip in tie level color *(agent call)* | `CLAIM CONTEXT` section first, divider, `WHO'S BEHIND THIS` section second |
| Verified | Silent / errored | Existing Tie badge (unchanged) | Ties section only (no "claim looks fine" text) |
| Silent / errored | Verified | Violet Claim Context pill (`ⓘ <claim badge>`) | `CLAIM CONTEXT` section only |
| Silent / errored | Silent / errored | Silent (passive right-edge mark) | Manual tap only: *"Nothing documented found…"* only if every attempted track finished cleanly; *"The lookup did not finish…"* if any attempted track errored or timed out (per `W7`, a failure must never look like "nothing found") |

- **Verifier error propagation:** When a track's Verifier finishes with `status == "error"` (provider/network failure, distinct from a normal rejection or `unverified_source`), the merge layer must emit `tie_error:<reason>` or `claim_context_error:<reason>` in `validation_errors` instead of collapsing it into clean silence *(agent call — matches `W7` and keeps `option_c.run_stage2_verdict` unchanged for standalone callers)*.
- **Caching:** Do **not** cache Claim Context by `@handle` alone (claims change from Reel to Reel). Caching by `(handle, claim_query)` or Reel ID is deferred to `PRA-38` *(agent call)*.

### 5.5 Backward-Compatible JSON & Shared Java Contract

**Python (`spikes/claim-first-pipeline/schemas.py`):**
- Add `ContextCategory` Literal: `"factual_error" | "missing_important_context" | "outdated_information" | "unverified_or_disputed" | "none"`.
- Add `ClaimContext(BaseModel)`:
  - `badge: str`
  - `takeaway: str`
  - `context_category: ContextCategory = "none"`
  - `receipts: list[Receipt] = Field(default_factory=list)`
- Add optional field `claim_context: ClaimContext | None = None` to `Stage2Verdict` (keeping every existing field intact so older clients safely ignore it).
- Record `tie_ms`, `claim_context_ms`, and `total_ms` inside `timing_ms`.
- Update `mvp/server/mock_fixtures.py` with at least one mock case exercising `claim_context` (plus both-present) for offline UI testing *(agent call)*.

**Shared Java Core (`mvp/android/src/com/reframe/app/core/`):**
- Add `ClaimContext.java` mirroring the Python model (`badge`, `takeaway`, `contextCategory`, `receipts`).
- Add `public final ClaimContext claimContext` to [`Stage2Verdict.java`](../../../mvp/android/src/com/reframe/app/core/Stage2Verdict.java) (keep existing constructor overload defaulting `claimContext` to `null` for minimal test churn).
- Add helpers on `Stage2Verdict`: `hasTie()` (`level > 0`), `hasClaimContext()` (`claimContext != null`), `hasAnyFinding()` (`hasTie() || hasClaimContext()`).
- Update `lookupFailed()`: return `true` **only** when `!hasAnyFinding()` and `validationErrors` contains any failure prefix (`stage2_error:`, `tie_error:`, or `claim_context_error:`). Partial failure where the other track succeeded must still display the verified finding without showing a failure state; when neither track returned a finding and any attempted track errored, show *"The lookup did not finish…"* per `W7`.
- Update [`ContractJson.java`](../../../mvp/android/src/com/reframe/app/core/ContractJson.java):
  - Parse optional `claim_context` object in `parseStage2Verdict`.
  - Include `claim_context` (when non-null) in `serializeDisputeReport` so `Flag / Dispute` copies both sections.

### 5.6 Overlay UI (Android & Mac)

- **Label (owner-decided):** Use **`Context`** / **`Claim context`** for now (`+Tie` when paired, or `Added context` chip inside the section). Keep labels defined as constants so renaming later is trivial.
- **Section ordering when both exist (owner lean: fact-check first, easy to flip later):**
  - Show `CLAIM CONTEXT` first, thin horizontal divider, then `WHO'S BEHIND THIS`. Keep both section builders modular inside `OverlayController.java` and `badge.js` so swapping the order later is a 2-line change.
  - Collapsed pill in the existing top-right safe zone (`SAFE_ZONE_TOP_DP = 92`, `SAFE_ZONE_END_DP = 12`):
    - **Both:** Soft-violet pill (`ⓘ <claim badge>`) with compact inline `+Tie` tag tinted with the tie's level color (Amber L3 / Sky L2 / Slate L1) *(agent call — matches fact-check-first lean; easy to flip to Tie + `+Context`)*.
    - **Claim context only:** Soft-violet pill (`ⓘ <claim badge>`).
    - **Tie only:** Unchanged from today.
    - **Neither:** Unchanged passive right-edge mark.
- **Proposed tokens (add to `ReframeTokens.java` and `mvp/mac/src/overlay/tokens.css`):**
  - `COLOR_CONTEXT_BG = 0xFFC4B5FD` (`#C4B5FD`)
  - `COLOR_CONTEXT_TEXT = 0xFF1E1B4B` (`#1E1B4B`)
  - `COLOR_CONTEXT_BORDER = 0x73A78BFA` (`rgba(167, 139, 250, 0.45)`)
  - `COLOR_CONTEXT_SURFACE = 0x1FA78BFA` (`rgba(167, 139, 250, 0.12)`)
  - Bump Android `CARD_MAX_HEIGHT_FRACTION` from `0.58f` to `0.68f` when both sections are present (Mac `#card` is already `max-height: 70%`) *(agent call)*.
- **Mac results log (`mvp/mac/src/results-log.js`):** When `--log` is enabled, record Claim Context badge, takeaway, and cited URLs alongside Tie findings (never logging raw speech/captions) *(agent call)*.

### 5.7 Docs & Verification Plan

- **Docs update (during implementation):** Add concise Claim Context wording principles to `docs/wording-rules.md` and record the `D1` expansion/revision in `docs/design-log.md`.
- **Phase 1 — Offline tests:**
  - `spikes/claim-first-pipeline/tests/test_claim_context.py`: 3-way decisions, missing/incomplete draft bail-out, materiality prompt invariants (no Researcher quote passed, Reel claim + summary passed), `404`/`410` rejection, SSRF block, Exa fallback only on bot-block/5xx/timeout/PDF.
  - `mvp/server/tests/test_server.py`: 4 merge outcomes, partial error/timeout preserves sibling finding, any attempted track error (including Verifier `status == "error"`) with no finding triggers failed-lookup semantics on manual tap, privacy rejection of forbidden keys, backward compatibility with old clients omitting `transcript_summary`.
- **Phase 1 — Small labeled evaluation (15–20 cases, zero-spend or owner-approved):**
  - Mix of: (a) clearly false/unsupported factual claims, (b) pedantic nitpicks (*"48% vs 50%"* — must stay silent), (c) opinions/predictions/jokes (must stay silent), (d) broadly accurate claims (must stay silent), and (e) creator-tie + misleading-claim pairs.
  - Measure: unsupported verifier approvals (target `0`), false-positive rate on nitpicks/opinions, recall on clear misinformation, and p50/p95 wall-clock latency.
- **Phase 2 — Full offline + manual verification:**
  - Pass all 4 offline suites (`spikes`, `mvp/server`, `mvp/android`, `mvp/mac`).
  - Manual live test run on the owner's Mac (`bash mvp/mac/run.sh --log`, scrolled by hand), hand-checking every logged Tie and Claim Context source URL.

---

## 6. Agent Calls (Check These While Reviewing)

All items below were filled in sensibly and can be changed anytime:
1. Leave Stage 0 and Stage 1 untouched in v1: disclosed ads (`ig_ad` / `in_post_disclosure`) stay silent automatically, and manual taps on disclosed ads or Reels where Stage 1 found no claim remain Ties-only.
2. Skip no-op `Helpful? Yes / No` rating buttons in the apps until a backend store/cache exists.
3. Skip Claim Context on manual taps when there is no claim/speech (`domain == "none"` and no `transcript_summary`).
4. Give Claim Context Researcher `web_search` only (no `lookup_registry` tool).
5. Enforce a 12-second soft merge deadline (inside the 20s client timeout) so a stuck sibling does not hold back a finished finding.
6. Do not cache Claim Context by `@handle` alone (defer claim-level caching to `PRA-38`).
7. Lead the collapsed combined pill with `ⓘ <claim badge>` + compact `+Tie` chip (matching the fact-check-first card lean; easy to swap to Tie + `+Context`).
8. Raise Android `CARD_MAX_HEIGHT_FRACTION` from `0.58f` to `0.68f` when both sections appear.
9. Log Claim Context findings in Mac `--log` results (without raw speech/captions) and add mock fixtures for offline UI testing.
10. Pass `handle` and `display_name` to Claim Context strictly to resolve first-person references and recognize obvious satire/parody accounts, paired with an explicit anti-bias prompt rule.
11. On a manual tap with no verified finding, treat *any* attempted track error (including Verifier `status == "error"`) as *"The lookup did not finish…"* per `W7`.

---

## 7. Left to the Builder

- Internal code factoring (sharing `fetch_url`, tool-loop helpers, and failover logic cleanly without modifying Ties `verifier.py` invariants).
- Exact Researcher and Verifier prompt phrasing (implementing every rule in §§5.2–5.3 and calibrating on the 15–20 case eval).
- CLI flag and environment variable names for Claim Context model overrides (following the existing `REFRAME_RESEARCH_*` / `REFRAME_VERIFIER_*` convention).
- Fine padding, spacing, and typography details within `ReframeTokens.java` and `tokens.css`.
