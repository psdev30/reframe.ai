package com.reframe.app.core;

import java.util.List;

/**
 * Adapter wrapping the existing deterministic {@link LocalStage1Triage} behind
 * {@link Stage1Classifier}. Legacy shim / Stage 0 fallback only — do not add new
 * topic regex rules here; real language understanding moves to on-device SLM
 * backends described in docs/on-device-stage1-llm.md.
 */
public final class HeuristicStage1Classifier implements Stage1Classifier {
    @Override
    public String backendName() {
        return "heuristic_legacy";
    }

    @Override
    public boolean isAvailable() {
        return true;
    }

    @Override
    public Stage1TriageOutput classify(
            ReelSnapshot snapshot,
            List<CCChunk> ccChunks,
            boolean manualTap,
            double ccWindowSec) {
        return LocalStage1Triage.runStage1(snapshot, ccChunks, manualTap, ccWindowSec);
    }
}
