# Reframe handoff · December 31, 2026

For an agent picking this up with nothing else to go on. **Antigravity built the first speed round for [PRA-143](https://linear.app/prateekjukalkar/issue/PRA-143) on branch `pra-143-speed` ([PR #109](https://github.com/psdev30/reframe.ai/pull/109), D138), and is handing it back to Claude.** Rules and test commands are in [`AGENTS.md`](AGENTS.md), the whole picture is in [`docs/context.md`](docs/context.md), and the to-do list is in [Linear](https://linear.app/prateekjukalkar/project/reframeai-facd39abcf5b). If this file disagrees with them, they win.

## The problem

When a Reel makes a claim, Reframe looks into it and shows a badge. In earlier tests that took **6 to 12 seconds**. The owner: people can scroll two or three Reels in that time.

Two checks run at the same time:

| Check | Question | Ready after |
|---|---|---|
| Creator ties (`option_c.py`) | Does the creator gain if you believe this? | 4 to 7 seconds |
| Claim check (`claim_context.py`) | Is the claim misleading? | 5.4 to 11.8 seconds (8.5 s avg on cold cache in D138, down from 9.6 s). **Still the slow one** |

**Why it is slow.** Searches and page loads take about half a second each and run at the same time. Nearly all the rest is waiting for a model to write. The claim check still has three model calls in a row:

| Step | Seconds |
|---|---|
| 1. List the claims and write a search for each (`list_claims`, up to 4 claims) | About 1 |
| 2. Search for all of them at once | About 0.5 |
| 3. **Write what was found on every claim and the notes** (now streamed: the lead note starts checking while `other_notes` finishes writing) | **3 to 4** |
| 4. Open the cited pages (now cached and deduplicated) and check each note | 1 to 3 |

Sometimes the model also searches again, which adds a second or more.

These times are from tests with DeepSeek V4.1 Flash in every role. The app uses Gemini's free plan for most steps, and **has not been timed since these changes.**

## What has been done

| What | Result | State | Details |
|---|---|---|---|
| Show the first finding at once, instead of waiting for both checks | A tie can show about 3.6 seconds sooner. Worked out from saved times, not timed live | In the app | D133 |
| Let that first finding keep the badge | **The owner said no.** A misleading claim always takes the badge, even if the tie was first | Reversed | D135 |
| Ask the verifier for shorter proofs | Tie check went from 3.4 to 3.2 seconds. It was 1.7 before it had to prove each part (D132) | In the app | D132 |
| One model call per claim, all at once | 3 to 6.5 seconds, but it missed notes. A call that sees one claim cannot tell which matters most | Not built | D136 |
| Search for Stage 1's claims word for word, to skip step 1 | Saves a second, but lost notes on two clips. The model has to write the searches | Dropped | D137 |
| Decide first: one call decides which claims need a note, then the notes are written and checked at the same time | First note after 5 to 7 seconds. Right on three clips, twice each. **Missed clip 14 both times**, and the app's version caught it both times | Not built (script kept) | D137 |
| Have Stage 1 write the search queries too, to skip `list_claims` | 4.8 to 5.7 s avg (~4s faster), but missed clip 14 in 4 of 4 runs and clip 83 in 3 of 4, even after tightening Stage 1's prompt | Dropped | D138 |
| **Cap claims at 4, stream lead-note verification, and cache live pages** | 8.5 s avg vs 9.6 s baseline on cold cache (clip 14: 2/2, clip 28: 2/2 at 5.4–6.6 s, clip 83: 2/2, clip 21: 1/2). One final non-flipping badge, zero uncited page fetches | **Built ([PR #109](https://github.com/psdev30/reframe.ai/pull/109))** | D138 |

All details are in [`docs/design-log.md`](docs/design-log.md). The tests cost 5.3 cents in D136–D137 and 4.9 cents in D138 (**10.2 cents in all**).

## Owner guardrails settled in D138

- **Keep `MAX_CLAIMS = 4` (`MAX_SEARCHES = 6`).**
- **Do not speculatively pre-fetch uncited Exa search URLs** (wastes ~90% of HTTP fetches when no note is needed).
- **Prefer one final, non-flipping claim badge** over live-updating a claim badge after it appears.
- **Keep `list_claims` in Stage 2** (skipping it via Stage 1 wording or Stage 1 queries lost clips 14 and/or 83 across three separate trials).

## Do next

1. **Review and merge [PR #109](https://github.com/psdev30/reframe.ai/pull/109) (`pra-143-speed`)** once CI passes. Optionally clean up the 4 small deferred code-review minors noted on the PR and on [PRA-143](https://linear.app/prateekjukalkar/issue/PRA-143).
2. **Time the live app** (Gemini/Groq or the real Mac run in [PRA-41](https://linear.app/prateekjukalkar/issue/PRA-41)) — it still has not been timed live since D133, D135 or D138.
3. **To go much lower than ~6–8s without losing recall:**
   - Pick a faster Stage 2 model once the Stage 2 benchmark ([PRA-58](https://linear.app/prateekjukalkar/issue/PRA-58), another thread) runs. Do not start it.
   - Start earlier on the viewer's clock (e.g., Mac pre-buffered audio, or creator-tie lookup when the Reel appears after working out the Exa search cost).
   - `decide_first.py` (D137) remains in the repo as a fallback if the owner ever decides a live-updating claim badge is worth it.

## Where to look

| For | Look at |
|---|---|
| The slow step | `_research` and `RESEARCHER_PROMPT` in `spikes/claim-first-pipeline/claim_context.py` |
| Streaming tool calls | `_consume_stream` and `chat_with_tools(..., on_tool_args=...)` in `spikes/claim-first-pipeline/llm.py` |
| Early lead verification | `_extract_ready_lead` and `on_tool_args` in `spikes/claim-first-pipeline/claim_context.py` |
| Live-page fetch cache | `fetch_url`, `_PAGE_CACHE`, `_IN_FLIGHT`, `clear_page_cache` in `spikes/claim-first-pipeline/verifier.py` |
| How both checks are joined, and what leads | `run_stage2_combined` in `combined.py`, same folder |
| Checking a note | `verify_finding` in `verifier.py`, same folder |
| The decide-first trial, with its prompts | `decide_first.py`, same folder. The app does not use it |
| Sending the first finding to the apps | `_handle_investigate` in `mvp/server/app.py`, `mvp/android/src/com/reframe/app/PipelineClient.java` |
| Time taken by each step | Langfuse, or `timing_ms` in a verdict |

## Run the trial

From `spikes/claim-first-pipeline/`. **Only the first command is free. Ask the owner before the others, with the cost.** They need `OPENROUTER_API_KEY` and `EXA_API_KEY`.

```bash
python3 decide_first.py --make-clips .cache/clips.json
python3 e2e_compare.py --freeze-stage1 --stage1 .cache/s1.json --clips .cache/clips.json --only 14 21 28 83
python3 decide_first.py --clips .cache/clips.json --stage1 .cache/s1.json --only 14 21 28 83 --out .cache/trial.jsonl --budget 0.01
python3 decide_first.py --clips .cache/clips.json --stage1 .cache/s1.json --only 14 21 28 83 --out .cache/now.jsonl --budget 0.015 --now
```

Expect about 0.2 cents a clip for the trial, 0.25 for the app's version, and well under 0.1 for all of Stage 1. Each clip also uses 4 to 6 searches of the Exa allowance. The script in the repo is a tidied copy of the one tested: the prompts are the same, but it has only run offline.

## Other open work

| Ticket | What | Who |
|---|---|---|
| [PRA-41](https://linear.app/prateekjukalkar/issue/PRA-41) | One hand-scrolled run on the owner's Mac. **No badge from a real Reel has been confirmed yet** | Owner, with an agent |
| [PRA-58](https://linear.app/prateekjukalkar/issue/PRA-58) | The Stage 2 benchmark. Waits for the owner's yes, in its own thread | Another thread |
| [PRA-37](https://linear.app/prateekjukalkar/issue/PRA-37) | Android on real Instagram. Save the signing key first ([PRA-30](https://linear.app/prateekjukalkar/issue/PRA-30)) | Owner |
| [PRA-35](https://linear.app/prateekjukalkar/issue/PRA-35), [PRA-103](https://linear.app/prateekjukalkar/issue/PRA-103) | Draft [pull request 87](https://github.com/psdev30/reframe.ai/pull/87), about roles that have ended. Its own thread has it | Another thread |

## Easy to get wrong

- **Never make a paid call without asking,** even for a fraction of a cent. Give the expected cost and wait for a yes. With `OPENROUTER_API_KEY` set, the live server's claim check is paid. In a cloud session even a dummy value counts.
- **Do not tune on clips 162-242.** They are the final test.
- **Never automate scrolling, clicking or typing** on the owner's Instagram account.
- **Captions and speech** go only to our server and the models behind it. Never log or store them, or put them in a web search.
- **Start from the latest `main`.** `~/Projects/reframe.ai` on the owner's Mac is old code. Leave its `extension/` folder alone.
- **Update the apps and the server together.** An older server answers 400 to a newer app's claim checks.
- **Free allowances run out.** Groq and Gemini were both used up on Dec 30. Check that lookups work before asking the owner to scroll.
- **Gemini fails in cloud sessions** until its key is added a second way ([PRA-99](https://linear.app/prateekjukalkar/issue/PRA-99)).

## Clip data

The clip tools need one file that is not in Git. Download [the pinned Shofo metadata](https://huggingface.co/datasets/Shofo/shofo-tiktok-general-small/resolve/93625fe8042be012276b2d88fd27860c4ee68200/metadata.parquet) to `/tmp/shofo_metadata.parquet`. Its SHA-256 is `ffeaafb1a8e27181d1869eab09c5ff0d6f371b4c5e2b9aa9f14b9e9977b59809`. How to use it is in the [pipeline README](spikes/claim-first-pipeline/README.md). Keep clip text and exports out of Git.

---

# Older handoffs (history, do not work from these)

Kept for background. Branches, next steps, ticket states and test counts below are out of date.

## Handoff (2026-12-27 · `pra-58/real-video-benchmark-dataset` — Synthesized & Ready for `main`)

### Ready to merge into `main`
- **Compare URL:** `https://github.com/psdev30/reframe.ai/compare/main...pra-58/real-video-benchmark-dataset`
- **Draft PR #21 (`claude/elegant-bell-t006rh`, `PRA-59`):** Left untouched and intact on top of `overnight/pra-58-68-polish` (branch was **not** deleted during the PR #20 merge). Retarget PR #21 to `main` (or `pra-58/real-video-benchmark-dataset`) once this branch merges.
- **No paid API calls made (`$0` spent).**

### 1. Merged PR #20 (`overnight/pra-58-68-polish` → `pra-58/real-video-benchmark-dataset`, merge `7104af8`)
PR #20 passed review and had **3 bugs fixed with TDD regression tests** (`6b1bbde`) before merging:
- **`LiteRtModel.java` token budget (`PRA-68` blocker fix):** Raised `MAX_ANSWER_TOKENS` `128 → 256` and `MAX_TOKENS` `1024 → 1536` so 60-word `transcript_summary` JSON answers do not truncate into `silent_bad_answer` on Android/Mac.
- **`option_c.py` verdict cache fix:** Added `_is_cacheable_rejection()` so `unverified_source` and transient fetch failures (timeouts / 5xx / non-404/410 errors without fallback) are **never** cached for 7 days.
- **`option_c.py` creator cache TTL fix:** Stored `stored_at` per tie and per page (passing fresh `pages` instead of `merged_pages`) and pruned expired items individually so active creators cannot keep obsolete Exa fallback pages alive past 7 days.
- All 4 offline test suites pass (161 pipeline, 18 server, 29 Android core + 12 script, 47 Mac).

### 2. Claim Context ("Fact-Checking") Design Package Included (docs & mockup only)
- **Design spec:** [`docs/superpowers/specs/2026-12-27-claim-context-design.md`](docs/superpowers/specs/2026-12-27-claim-context-design.md)
- **Standalone offline mockup:** [`docs/superpowers/specs/2026-12-27-claim-context-mockup.html`](docs/superpowers/specs/2026-12-27-claim-context-mockup.html) (open directly in any browser; light/dark mode, all 3 native states, `Context first` vs. `Tie first` toggle, zero manual fact-check button, and collapsible **Figma Update Specs** drawer — Figma was not connected in the cloud session).
- **Locked owner decisions:**
  - Native simultaneous Ties + Claim Context (**Approach 1:** two parallel tracks + deterministic code merge, no third synthesizer LLM; manual *"Check this claim"* button rejected).
  - X Community Notes inspiration (`twitter/communitynotes`, `xai-org/community-writer` Apache 2.0, `arXiv:2609.40067v1`): neutral *"Added context"* framing (no `FALSE` stamps), **"changes the takeaway" materiality bar** (*"accuracy is necessary, not sufficient"*), 3-way writer bail-out (`write_note` / `no_note_needed` / `not_enough_evidence`), and independent live-URL verifier. Skipped crowd bridging votes, multi-sampling, and screenshot checks (`takeScreenshot()` Play Store risk).
  - UI: `"Context"` / `"Claim context"` labels for now; leaning toward showing **Claim Context first** when both exist (easy to flip); no inert `Helpful? Yes / No` buttons until a backend store exists.
  - Cost posture: `$0` during exploration (ask before spending); paid APIs are fine once moving toward real users.
- **2 remaining owner sign-offs before coding Claim Context** (PR #20 sequencing is now resolved!):
  1. Approve `docs/superpowers/specs/2026-12-27-claim-context-design.md` (and check the 11 *(agent call)* items in §6).
  2. Choose Phase 1 eval data (15–20 case synthetic set *(recommended)* vs. owner-supplied real transcripts) and spend (`$0` free-tier paced *(default)* vs. tiny paid OpenRouter/Exa cap, e.g., `<= $2`).

### Exact next steps after switching harnesses
1. Merge **`pra-58/real-video-benchmark-dataset`** into **`main`** (PR #20 / `PRA-68` is already inside it). Retarget draft PR #21 if desired.
2. Get owner sign-off on the 2 remaining Claim Context items above, create/link Linear tickets, run `writing-plans`, then implement **Phase 1** (server `claim_context.py`, `schemas.py`, parallel merge in `mvp/server/app.py`, tests, 15–20 case eval) followed by **Phase 2** (shared Java core `ClaimContext.java` / `Stage2Verdict.java` / `ContractJson.java` + Android & Mac overlays — `PRA-68` `transcript_summary` is already in place).
3. Continue `PRA-59` private clip review before approving paid `PRA-58` model benchmark runs (~`$13.47` estimated; `$0` spent so far).

---

## Previous handoff (2026-12-25/26 · PRA-58 · `pra-58/real-video-benchmark-dataset` & PR #20)

### Overnight polish + dead-code cleanup (now merged into this branch via PR #20)

**Overnight run + cleanup (2026-12-26 · D54–D58 · [PR #20](https://github.com/psdev30/reframe.ai/pull/20))** · Branched off `origin/pra-58/real-video-benchmark-dataset` @ `6e4f7a5`. Spend $0. All 172 baseline v1 SHA-256 hashes preserved unchanged. `extension/` untouched.
- **Dead-code cleanup (`35c9011`, D58, 14 files, +45/−666 lines):** Removed dead `/v1/dev/triage` remote Stage 1 code across Android/shared core/Mac (`ReelDwellController`, `ContractJson`, `PipelineClient`, `AppPrefs`, `MainActivity`, `ReframeAccessibilityService`, `EngineMain`, `CoreTestRunner`), unused `CCChunk`/`ReelCaptureInput` in `schemas.py`, legacy Stage 1 LLM helpers in `llm.py` (`call_llm_json`, `build_groq_payload`, `build_gemini_stage1_payload`, `extract_gemini_text`, `gemini_endpoint`, `parse_json_response`; kept `DEFAULT_MODELS` and `default_model_for`), dead upfront `run_all_registries` + `_extract_state_abbr`/`_STATE_ABBR`/`_PHYSICIAN_HINT_RE` in `registries.py`, and unused `review_pool` import in `phase1_plan.py`. Zero leftover references found.
- **Review UI shortcuts (`848a314`, D54):** Added accessible keyboard shortcuts (`1`–`4`, `a`, `f`, `r`, `e`, `ArrowLeft`/`ArrowRight`, `n`, `t`, `Esc` blur) with collapsed `<details id="shortcuts">`, `:focus-visible`, `<kbd aria-hidden="true">`, and `aria-keyshortcuts`.
- **Readiness audit (`c467ddd`, `PRA-62`/`PRA-64`, D54):** Added `spikes/claim-first-pipeline/audit_readiness.py`. Live `$0` check: all 9 OpenRouter models found with 0 price drift and tool support (`@mistral` back at `1.0`, `@gemini` `0.9524..1.0`); 99 manifest URLs returned `94 ok`, `0 dead (404/410)`, `0 errors`, `3 bot_blocked (403)` (`drgundry.com/about/`, `tuckercarlson.com/`, `functionhealth.com/about`), `2 short_text` (`gundrymd.com/gundry-md-about/` 155 chars, `drdrayzday.com/` 117 chars); IG/TikTok embed endpoints all returned HTTP `200` with no `X-Frame-Options` or `CSP frame-ancestors` block (earlier TikTok 403 was client-side datacenter blocking, not headers).
- **Verifier `Ctrl+F` blending & per-provider budget (`3d68ae2`, `PRA-56`, D55):** Blended explicit `find` (`1.5 * idf`) with `badge + takeaway` context (`1.0 * idf`) in `verifier.py`, tightened `FETCH_URL_TOOL` / system prompt, and added `MAX_FETCH_CHARS_BY_PROVIDER` (`groq: 2000`, `gemini: 6000`, `openrouter: 6000`) across failover on one cached fetch.
- **Dual Stage 1 summary (`b65c1ed`, `PRA-68`, D56):** Added optional `transcriptSummary` / `transcript_summary` (60-word cap, 600-char grammar/Pydantic cap, 5-word verbatim privacy check, omitted when absent), forbade generic job titles (`doctor`, `physician`, `coach`, `scientist`, `company`) as entities, and passed `Transcript summary:` to Researcher only (never Verifier).
- **App UX & latency (`795d103`, `b78e907`, `a88cd98`, D57):** Added Mac 20s audio look-ahead (`heard.js` + `main.js`), `"Checking…"` loading pill on Android (`OverlayController.showChecking()`) and Mac (`#loading` + `case "lookup":`), and thread-safe 7-day LRU Stage 2 verdict (256) & creator (200) cache in `option_c.py`.
- **Private hosted review page:** Deployed separately outside this git repo at `https://reframe-review-802442358316.us-west2.run.app` (locked to `psjukalkar30@gmail.com`; 242 clips: 161 dev, 81 held-out, 70 added; 119/120 public digests matched, missing `7392901504652512558` is not in `public_proposals.json`). A demo video (`reframe_clip_review_demo.webm`) was recorded outside the repo.
- **Tests passing (all offline, `unset CLASSPATH`):** `159` pipeline, `18` server, `29` Android Java core + `11` script, `47` Mac.
- **Linear updated (2026-12-26):**
  - `PRA-56` (`Done`): attached PR #20; commented with verifier `find` blending, per-provider excerpt budgets (`3d68ae2`), and dead-code cleanup (`35c9011`).
  - `PRA-58` (`In Progress`): commented with shortcuts, hosted 242-clip review page, demo video, audit summary, `7392901504652512558` not in `public_proposals.json`, and cleanup. Waiting on owner review of all 242 clips and paid eval approval.
  - `PRA-62` (moved to `In Review`): commented with live `$0` OpenRouter audit (all 9 catalog models found, 0 price drift, `@mistral` back at `1.0`).
  - `PRA-64` (`In Progress`): commented with embed header check (HTTP 200, no frame blocks); still needs real-browser TikTok playback check on owner's Mac.
  - `PRA-68` (moved to `In Review`): commented with dual Stage 1 summary, generic job-title entity fix, 172/172 baseline hashes unchanged, and untested items.

**Visible proposals (PRA-67, D53)** · The regenerated private review page shows Reframe’s proposed label above the video and beside the choices. The approval button names the proposed label even when the reviewer chose something different. Uncheck **Hide suggestions until I choose** in the green banner to reveal proposals immediately. Checked all 242 clips and 151 pipeline tests passed. No changes to saved decisions or dataset versions.

**Optional reviewer explanations (PRA-66, D52)** · Refresh the private review page. After a choice, the optional explanation saves with the decision. Use **Export guidance** to share `review-guidance.json` for future content. When provided, consult those development examples for the owner’s relevance criteria. Distinguish initial choices from approvals and flags. Check new claims against their own sources. Keep held-out explanations out of prompt development. No owner explanations have been imported into this workspace. Browser checks covered navigation, reload, old exports and held-out exclusion. 150 pipeline tests passed. Spend $0.

**Review explanations (PRA-65, D51)** · Refresh the regenerated private `spikes/claim-first-pipeline/.cache/v2_review.html`. All 242 clips show the proposed dataset action and reasoning up front. **Hide suggestions until I choose** restores independent review. The 80 badge proposals have [individual relevance notes](spikes/claim-first-pipeline/datasets/review_relevance.json) keyed by ID and version. Refresh the note when correcting a proposal. The owner still needs to review each clip before any paid run. Browser checks passed for all entries, export and restore. 149 pipeline and 17 server tests passed. Spend $0.

**Inline review (PRA-63, D50)** · The private `spikes/claim-first-pipeline/.cache/v2_review.html` now opens with the selected post’s player. Rebuild with the same full review command and both evidence flags. Export existing decisions before switching browsers. All 242 public post IDs map to unique official player URLs. Browser checks verified three Instagram Reels, local video playback and decision recovery. TikTok requests returned HTTP 403 in the cloud test. [PRA-64](https://linear.app/prateekjukalkar/issue/PRA-64) tracks device verification. 147 pipeline and 17 server tests passed. Spend $0.

**Current scope (D49)** · Use [the full evaluation](spikes/claim-first-pipeline/README.md#full-phase-1-evaluation) with all nine catalog models, nine researcher baselines and 81 pairs on both splits. Added GPT-OSS 120B, GPT-OSS 20B and Gemini 3.5 Flash-Lite through OpenRouter in both roles. Five candidates have verified public weights. No pilot or finalist filtering. Of 242 fixed inputs, 106 take the skip path and 136 reach research. Estimate $13.47 total using the D49 assumptions. Recheck rates and [Mistral availability](https://linear.app/prateekjukalkar/issue/PRA-62) before live calls. No inference or approval to spend. The private snapshot for 51 held-out cases has fingerprint `9bd16faf8b7bafe658d91ffe5b3f78a5f234c8d8015d8f78964e933f3f2c0909`. Use both evidence flags when rebuilding. Three Gundry proposals need fresh review. Earlier pilot and development-only checkpoints below are historical.

**Full runner (D49)** · [Commands and scoring](spikes/claim-first-pipeline/README.md#run-and-score-the-complete-comparison). Offline rehearsal passed with all 1,224 scripted drafts and 11,016 verifier outcomes, using `python3 full_eval.py --public-dir /tmp/tik58 --shofo /tmp/shofo_metadata.parquet --rehearse`. 144 pipeline and 17 server tests passed. Keep both frozen snapshots. Live runs require a complete matching owner export and separate cost approval. No real scores yet.

**Ready for [PRA-59 human review](https://linear.app/prateekjukalkar/issue/PRA-59)** · Follow the [full review instructions](spikes/claim-first-pipeline/README.md#full-phase-1-review). Save the private `spikes/claim-first-pipeline/.cache/v2_review.html` and export decisions before switching harnesses. Rebuild with both data options. Review all clips for relevant family, personal, professional, institutional, political and financial ties. Revisit earlier decisions made using a financial-only standard. No human approvals recorded in the repo. Resolve flags before scoring.

| Review pool | Clips | Handles | Stage 2 | Proposed show | Proposed silence in Stage 2 |
|---|---:|---:|---:|---:|---:|
| Development | 161 | 69 | 85 | 51 | 34 |
| Held-out | 81 | 44 | 51 | 29 | 22 |
| Total | 242 | 113 | 136 | 80 | 56 |

First 70 are additions (five Shofo, 65 public TikToks, 55 more public candidates held aside). Original 172 preserved. Forty handles have positive suggestions. Check speaker identity, relevance, dates, existing disclosures, clinical payments, authorship and the Gundry evidence (D35). Topic screening and local model summaries are provisional. D40–41 add relationship checks, seven real clips and separate fictional challenges. Run `python3 paired_eval.py --relationships` for the offline fictional preflight. The spouse-only business example is fictional.

121 pipeline and 17 server tests passed. Splits validated, 120 local digests matched, 34 public proposal evidence links returned readable text. Mobile-width browser checks passed for blind review, flagging, navigation, export and restore. No paid inference or architecture scores. Spend $0.

**Paired development checkpoint** · [PRA-58 runner](spikes/claim-first-pipeline/README.md#paired-development-evaluation) and seven offline tests added. 93 pipeline tests passed. The freeze step fetched 31 pages for 18 creators and covered all 45 v1 development claim cases. Snapshot SHA-256 of canonical JSON was `2c8f61950247aad55a5cf892b0c4b7ce9a1e5b946ed9c14036aeab859186ebc6`. Recreate from the manifest and check for drift if the local cache is gone. This is a coverage check only. No model scores, live retrieval comparison or paid inference yet.

**Expanded runner (D42–43)** · [Instructions](spikes/claim-first-pipeline/README.md#expanded-development-evaluation). For this workspace use `python3 paired_eval.py --v2 --public-dir /tmp/tik58 --shofo /tmp/shofo_metadata.parquet` from the pipeline directory. Offline preflight covers all 85 development cases across 39 creators. 64 distinct URLs. The revised development fingerprint is `6ef851e870cab538ab96cad3367971355f9b9dcaffeb4d701a9965d8ef2a9664`. Preserve the private `.cache/paired/v2/dev.json`. Nine source selections changed after spot checks. Use `--evidence .cache/paired/v2/dev.json` with both review data paths for the excerpt view. The review page here was regenerated and tested. Twelve development proposals were revised in `datasets/v2_dev_revisions.json`. Recheck prior approvals for them. All 85 development inputs passed a local rehearsal with 85 scripted drafts reused across 170 simulated verifier decisions. No model accuracy measurements.

**Pilot planning (D44)** · [Offline commands](spikes/claim-first-pipeline/README.md#offline-pilot-and-cost-planning). Add `--pilot` to v2 preflight for 12 creators across six topics. The three confirmed public weight releases are DeepSeek, GLM and Mistral. All nine pairings were estimated at $0.0971 for the pilot or $0.7039 for development with shared drafts and 512 output tokens per call. Route prices vary. No approval to spend. 124 pipeline tests passed.

**Blind grading (D45)** · The paired runner now exports a [private draft review page](spikes/claim-first-pipeline/README.md#independent-draft-grades) alongside JSON. Reuse grades across identical drafts. Scoring reports verifier effects, stops on label conflicts and keeps outages separate. 129 pipeline and 17 server tests passed. No real draft grades or model calls.

**Comparison report (D46)** · [Offline multi-run comparison](spikes/claim-first-pipeline/README.md#compare-multiple-graded-runs) checks equal inputs and grades and counts shared costs once. Scripted three-by-three rehearsal passed with 255 research drafts and 765 paired outcomes. 133 pipeline and 17 server tests passed. Only four development creators currently have both proposed Stage 2 actions. [PRA-60](https://linear.app/prateekjukalkar/issue/PRA-60) tracks further relationship coverage after review. No real model calls, human approvals or spending.

**Next task** · Collect the owner's private decisions export, resolve flags and regenerate changed records. The runner requires matching approvals for all clips before v2 live calls and scoring. Report held-out results separately without changing settings. Get explicit approval before paid inference.

On a fresh checkout use the branch tip. Run `python3 -m unittest discover -s spikes/claim-first-pipeline/tests` from the repo root and change into `spikes/claim-first-pipeline/`. Keep private text and exports out of Git.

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

### Original Phase 1 expansion plan (historical)

- Goal: expand from 19 positive creators / 66 Stage 2 clips to roughly **35–42 positive creators / ~120–150 Stage 2 clips**, preserving 100% of v1's creator split assignments.
- Planned additions (~31 verified public TikTok creators, up to 3 usable EN clips each + 16 ordinary claim-making clips from `shofo_metadata.parquet`):
  - 8 CMS Open Payments pharma doctors (`dermguru`, `rubin_allergy`, `drdendy`, `dermatologysurgeon`, `shereeneidriss`, `doctoryoun`, `drspencer`, `drkarlnadolsky`)
  - 4 mid-tier wellness founders (`biolayne`, `flavcity`, `docamen`, `drgabriellelyon`)
  - 5 mid-tier finance/crypto founders & former-tie creators (`kevinolearytv`, `herfirst100k`, `yourrichbff`, `raoulpal`, `humphreytalks`)
  - 7 lobbying / think-tank / former-tie political media accounts (`nra`, `humanrightscampaign`, `greenpeaceusa`, `catoinstitute`, `theyoungturks`, `tuckercarlson`, `breakingpoints`)
  - 7 clean-doctor / straight-news hard negative controls (`doctormike`, `drdrayzday`, `mamadoctorjones`, `drjengunter`, `npr`, `apnews`, `cnbc`)
  - 16 ordinary claim-making clips from `shofo_metadata.parquet`
- All 40 v1 URLs returned HTTP 200. Evidence quality remains open. The Gundry MD about page yielded only a heading and store promotion. See D35.

See the current review checkpoint above. Keep PRA-58 in progress and reference it in any PR.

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
- **Privacy & zero spend.** Captions and speech go only to the claim check (`/v1/claim`), unlogged. On Android they stay on the phone. Never print/log/commit API keys. Free tiers only; ask before anything paid.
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
