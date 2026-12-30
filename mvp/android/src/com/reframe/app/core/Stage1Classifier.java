package com.reframe.app.core;

import java.util.List;

/** Decides whether a Reel is worth looking up. The app uses {@link ModelStage1Classifier}. */
public interface Stage1Classifier {
    /**
     * Blocking call. {@link ReelDwellController} runs it on a worker thread and drops results for
     * Reels the user has swiped away from.
     *
     * @param snapshot    parsed Reel metadata (handle, displayName, isAd, captionLine1)
     * @param ccChunks    what was said so far, held in memory only
     * @param manualTap   true if the user tapped the edge mark
     * @param ccWindowSec max chunk timestamp (seconds since settle) to consider
     * @return the decision, whose claim_query repeats no five words in a row from the Reel, because
     *         it can reach a web search
     */
    Stage1TriageOutput classify(
            ReelSnapshot snapshot,
            List<CCChunk> ccChunks,
            boolean manualTap,
            double ccWindowSec);
}
