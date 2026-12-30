package com.reframe.app.core;

/** Decides whether a Reel says something worth looking up. Calls block, so use a worker thread. */
public interface ClaimModel {
    /**
     * @param visitId a random ID for this viewing of the Reel, for monitoring only
     * @param secondsIn seconds since the Reel appeared, for monitoring only
     * @return a JSON object with should_investigate and, if that is true, domain, claim_query
     *         and mentioned_entities
     */
    String judge(
            String handle, String displayName, String caption, String speech, String visitId, int secondsIn);
}
