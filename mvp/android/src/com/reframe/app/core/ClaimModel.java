package com.reframe.app.core;

/** Decides whether a Reel says something worth looking up. Calls block, so use a worker thread. */
public interface ClaimModel {
    /** Short identifier for diagnostics. */
    String name();

    /** True once it can answer. */
    boolean isReady();

    /**
     * @return a JSON object with should_investigate and, if that is true, domain, claim_query,
     *         transcript_summary and mentioned_entities
     */
    String judge(String handle, String displayName, String caption, String speech);
}
