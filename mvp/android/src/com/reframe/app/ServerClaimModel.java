package com.reframe.app;

import com.reframe.app.core.ClaimModel;
import com.reframe.app.core.MiniJson;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.util.function.Supplier;

/**
 * Asks our server whether a Reel is worth looking up, and keeps its reason. Both apps use it. No android.* imports.
 *
 * Used by one worker thread only.
 */
public final class ServerClaimModel implements ClaimModel {
    private final PipelineClient client;
    private final Supplier<String> serverUrl;
    /** Why it said yes or no, in the server's fixed words, such as "not serious". */
    private String why = "";
    /** What went wrong, such as "QuotaError". */
    private String error = "";

    public ServerClaimModel(PipelineClient client, Supplier<String> serverUrl) {
        this.client = client;
        this.serverUrl = serverUrl;
    }

    @Override
    public String judge(
            String handle, String displayName, String caption, String speech, String visitId, int secondsIn) {
        try {
            String answer = client.checkClaim(
                    serverUrl.get(), handle, displayName, caption, speech, visitId, secondsIn);
            Object reason = MiniJson.parseObject(answer).get("why");
            why = reason instanceof String ? (String) reason : "";
            return answer;
        } catch (IOException e) {
            error = String.valueOf(e.getMessage());
            throw new UncheckedIOException(e);
        }
    }

    /** Forgets the last check, so that one that never reaches the server does not show the reason of another. */
    public void reset() {
        why = "";
        error = "";
    }

    public String why() {
        return why;
    }

    public String error() {
        return error;
    }
}
