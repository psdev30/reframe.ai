# Subthread #8 — On-Device Stage 1 Small LLM Design

> **No longer used (Dec 30, D106).** The claim check runs on the server for both apps, and the phone model is gone. Kept for the reasoning. Some files it links to are only in git history.

**Status:** Design + `Stage1Classifier` interface ready (zero Gradle/APK bloat yet; `$0` cost)  
**Goal:** Replace hardcoded topic/entity regexes in [`LocalStage1Triage.java`](../mvp/android/src/com/reframe/app/core/LocalStage1Triage.java) with real on-device language understanding so raw Instagram Closed Caption transcripts **never leave the phone**, API cost stays **$0**, and new topics require zero code patches.


> **Update (2026-12-22):** real phone-sized models were tested ([results](../spikes/claim-first-pipeline/results-stage1-ondevice.md)). **Use Gemma 4 E2B**, not the Gemma 3 1B / Qwen2.5 fallback named below: those flagged most jokes and sports clips as claims. The download is about 2.4 GB, not 300–700 MB. The app now uses it through `ModelStage1Classifier` and `LiteRtModel`, and the keyword rules are deleted: with no model loaded, only a tap triggers a lookup. It has run on the emulator's CPU with real Instagram, but not yet on a phone. There is no CPU fallback on phones, and no Gemini Nano support yet. The sections below are the original design.

---

## 1. Architecture: Keep Stage 0 Deterministic, Replace Only Stage 1

```text
Reel settled (400 ms)
   │
   ▼
[Stage 0 — 0 ms deterministic, on-device]
   ├─ is_ad == true                        → SILENT (ig_ad)
   ├─ explicit caption/CC disclosure       → SILENT (in_post_disclosure)
   ├─ no CC + empty/hashtag-only caption   → SILENT (silent_no_cc)
   └─ (all overridden if manual_tap == true)
   │
   ▼ (only if Reel reaches t ≈ 3.0–4.5s and has text)
[Stage 1 — Stage1Classifier interface, on-device]
   1. AiCoreNanoClassifier   (Gemini Nano via ML Kit GenAI Prompt API)
   2. LiteRtGemmaClassifier  (on-demand INT4 model: Gemma 3 1B or Qwen2.5 0.5B/1.5B)
   3. HeuristicStage1Classifier (legacy shim only if neither SLM is available)
   │
   ▼
[Privacy Sanitizer — on-device]
   ├─ Strip verbatim ≥5-word overlaps between raw CC and claim_query
   ├─ Emit ONLY 11-field Stage1TriageOutput JSON (never raw CC or caption_line_1)
   └─ Cancel immediately on swipe-away (raw CC wiped from RAM)
```

Why keep Stage 0 deterministic:
- Zero inference cost on already-disclosed IG `"Ad"` Reels (~24.5% of swipes in our 55-swipe probe), `#ad`/discount-code posts, and music-only/no-CC Reels.
- Guarantees instant `0 ms` silence without touching the NPU/CPU.
- Paraphrased disclosures (*"thanks to Acme for backing this video"*) still fall through to Stage 1, where the LLM prompt explicitly returns `should_investigate=false`.

---

## 2. Backend Comparison (Android, `$0` API Cost)

| Backend | Availability | Download / APK Impact | Expected Warm Latency (20–60 input tokens, ~50 output tokens) | Role |
|---|---|---|---|---|
| **Gemini Nano (AICore / ML Kit GenAI Prompt API)** | Pixel 8/9+ and select flagships; **not** on API 35 Play Store emulator | ~0 MB in APK (OS-managed AICore weights) | **~300–900 ms** on NPU | **Primary** when `isAvailable()` is true |
| **LiteRT / MediaPipe LLM Inference (`Gemma 3 1B` or `Qwen2.5 0.5B/1.5B` INT4)** | Android 10+ devices (6 GB+ RAM recommended) & emulators | ~300–700 MB **on-demand download** (never bundled inside APK) | **~600–1,800 ms** (GPU) / **~1.5–4.0 s** (CPU) | **Universal fallback** |
| **Distilled Encoder (`MiniLM` / `MobileBERT` INT8)** *(optional)* | Almost all Android devices | ~25–60 MB | **<100 ms** on CPU | Optional Gate 1 binary pre-filter if Gemma CPU latency misses the `4.5s` dwell budget |
| **Legacy Regex (`HeuristicStage1Classifier`)** | Always available | 0 MB | **<1 ms** | Dev fallback only (no new topic regexes) |

### Dwell-Time Fit (from [`docs/reel-dwell-time-research.md`](reel-dwell-time-research.md))
- `t = 0.0–0.4s`: Settle debounce + Stage 0 check (0 ms).
- `t = 0.4–2.5s`: Buffer live CC chunks in RAM only; **do not** run SLM during the 3-second skip cliff (~60.5%–65.5% exit by 3s).
- `t = 3.0s`: Fire `Stage1Classifier.classify(...)` on the first 1–2 CC chunks (~15–35 words) on a dedicated background single-thread executor (cancellable on swipe).
- Target: Stage 1 completes in **≤1.5s** (`t ≤ 4.5s`), leaving Stage 2 `2.5–6.0s` to land inside the 5–10.5s engaged-viewer window.

---

## 3. Compact On-Device Prompt & Strict JSON Schema

> The wording below is the original design. The current prompt is in `ModelStage1Classifier.java`; see D63 in the design log.

Small 0.5B–2B models perform best with a short system instruction, 2 contrasting rules, and constrained JSON output (target `max_output_tokens = 96`, `temperature = 0`):

```text
System: You classify Instagram Reels for Reframe. Return JSON only.
Rules:
- should_investigate=true ONLY if the creator makes a factual/health/finance/policy/corporate claim, takes a stance, frames news, or pitches an UNDISCLOSED product/brand.
- should_investigate=false for comedy, skits, memes, sports play-by-play, music, personal vlogs, AND already-disclosed ads/sponsorships (#ad, discount codes, "sponsored by", "thanks to X for backing this").
- claim_query: <=10-word abstract topic summary (no copied sentences).
- mentioned_entities: up to 4 proper nouns (people, companies, agencies, brands).

User:
Handle: @{handle}
Name: {display_name}
Caption: {caption_line_1}
Speech: {early_cc_text}

JSON schema:
{"should_investigate":bool,"domain":"health_pharma|politics_policy|finance_crypto|product_promo|corporate_tech|sports_entertainment|general_claim|none","claim_query":str,"mentioned_entities":[str]}
```

Post-processing guardrails (enforced in Java, independent of model quality):
1. Strip markdown fences; on malformed JSON, fail closed to `silent_banter` (or `manual_tap` if user tapped).
2. Run the 5-gram verbatim overlap check (same rule as `_sanitize_gemini_query` in `stage1.py`): if `claim_query` shares ≥5 consecutive normalized words with raw CC, replace it with the safe domain + entity summary.
3. Validate `domain` against the 8 allowed literals; cap `mentioned_entities` at 5 items.
4. Never persist raw CC or prompt inputs to disk or logs.

---

## 4. Integration Contract (When Ready to Wire Gradle / Dependencies)

The pure-Java contract is already in `mvp/android/src/com/reframe/app/core/`:
- [`Stage1Classifier.java`](../mvp/android/src/com/reframe/app/core/Stage1Classifier.java) — single-method interface (`backendName()`, `isAvailable()`, `classify(...)`).
- [`HeuristicStage1Classifier.java`](../mvp/android/src/com/reframe/app/core/HeuristicStage1Classifier.java) — legacy adapter keeping current `build.sh` (64 KB APK, zero Gradle) and `test.sh` working unchanged.

To implement real on-device inference in the next follow-up (when testing on a physical device or moving to Gradle):
1. Migrate `mvp/android/` to a minimal Gradle module (keeps `core/` untouched as a pure Java/Kotlin library).
2. Add **ML Kit GenAI Prompt API** (`AiCoreNanoClassifier`) behind `isAvailable()` feature detection.
3. Add **LiteRT / MediaPipe LLM Inference** (`LiteRtGemmaClassifier`) with an opt-in one-time model download screen in `MainActivity` (stored in app-private storage, Wi-Fi prompt, delete button) — **not** bundled in the APK.
4. Wire `ReframeAccessibilityService` to pick the best available `Stage1Classifier` at startup (`AICore → LiteRT → Heuristic`) and run `classify()` on a cancellable background thread.
5. Re-run `spikes/claim-first-pipeline/dataset_unseen.json` against the actual quantized on-device model to verify it clears the **≥85% F1 / ≤10% negative FPR** bar before deleting the legacy regexes.

---

## 5. Benchmark Reference

See [`spikes/claim-first-pipeline/results-stage1-unseen.md`](../spikes/claim-first-pipeline/results-stage1-unseen.md) for the held-out 32-Reel head-to-head benchmark comparing the legacy regex heuristic against Groq Free Tier `openai/gpt-oss-20b`.
