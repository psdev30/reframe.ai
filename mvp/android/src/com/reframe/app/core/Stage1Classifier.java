package com.reframe.app.core;

import java.util.List;

/**
 * Pluggable Stage 1 claim-triage interface for Reframe on Android.
 *
 * Implementations MUST enforce:
 *   1. Stage 0 deterministic silence runs BEFORE any LLM call (ig_ad, explicit
 *      in-post disclosures, empty no-CC Reels) unless manualTap is true. The controller
 *      already handles ads and disclosures; implementations still cover empty no-CC Reels.
 *   2. Raw Instagram Closed Caption transcripts stay strictly on-device.
 *      Only the sanitized 11-field {@link Stage1TriageOutput} may leave the phone.
 *   3. No verbatim 5+ word overlap between raw CC chunks and claimQuery.
 *
 * Concrete planned backends (see docs/on-device-stage1-llm.md):
 *   - AiCoreNanoClassifier  (Gemini Nano via ML Kit GenAI Prompt API; Pixel 8/9+ NPU)
 *   - LiteRtGemmaClassifier (on-demand Gemma 3 1B / Qwen2.5 0.5B-1.5B INT4; universal fallback)
 *   - HeuristicFallback     (existing LocalStage1Triage; legacy shim only, no new regexes)
 */
public interface Stage1Classifier {
    /** Short identifier for diagnostics and MainActivity status display (e.g., "aicore_nano"). */
    String backendName();

    /** True if this backend is available and warmed up on the current device. */
    boolean isAvailable();

    /**
     * Blocking call. {@link ReelDwellController} runs model-backed classifiers on a worker
     * thread and drops results for Reels the user has swiped away from.
     *
     * Classify a settled Reel's early caption window.
     *
     * @param snapshot    parsed Reel metadata (handle, displayName, isAd, captionLine1)
     * @param ccChunks    live native IG CC chunks buffered in RAM only (never persisted)
     * @param manualTap   true if user explicitly tapped the edge mark
     * @param ccWindowSec max chunk timestamp (seconds since settle) to consider
     * @return sanitized {@link Stage1TriageOutput} safe to pass to Stage 2
     */
    Stage1TriageOutput classify(
            ReelSnapshot snapshot,
            List<CCChunk> ccChunks,
            boolean manualTap,
            double ccWindowSec);
}
