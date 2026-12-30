package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * What Stage 1 decided about a Reel. The app adds the Reel's own words with {@link #withWords}, only
 * when it asks for a lookup.
 */
public final class Stage1TriageOutput {
    public final boolean shouldInvestigate;
    public final String triggerReason;
    public final double triggerTimeSec;
    public final String handle;
    public final String displayName;
    public final boolean isAd;
    public final String inPostBrand;
    public final String domain;
    public final String claimQuery;
    public final List<String> mentionedEntities;
    public final double latencyMs;
    /** Null until a lookup is asked for. */
    public final String caption;
    public final String speech;
    /** The random ID of this viewing, for monitoring only. */
    public final String visitId;
    /** Seconds since the Reel appeared, when the lookup is asked for. For monitoring only. */
    public final int secondsIn;

    public Stage1TriageOutput(
            boolean shouldInvestigate,
            String triggerReason,
            double triggerTimeSec,
            String handle,
            String displayName,
            boolean isAd,
            String inPostBrand,
            String domain,
            String claimQuery,
            List<String> mentionedEntities,
            double latencyMs) {
        this(shouldInvestigate, triggerReason, triggerTimeSec, handle, displayName, isAd, inPostBrand,
                domain, claimQuery, mentionedEntities, latencyMs, null, null, null, 0);
    }

    private Stage1TriageOutput(
            boolean shouldInvestigate,
            String triggerReason,
            double triggerTimeSec,
            String handle,
            String displayName,
            boolean isAd,
            String inPostBrand,
            String domain,
            String claimQuery,
            List<String> mentionedEntities,
            double latencyMs,
            String caption,
            String speech,
            String visitId,
            int secondsIn) {
        this.shouldInvestigate = shouldInvestigate;
        this.triggerReason = triggerReason == null ? "silent_no_cc" : triggerReason;
        this.triggerTimeSec = sanitizeNonNegative(triggerTimeSec);
        this.handle = handle == null ? "" : handle;
        this.displayName = displayName == null ? "" : displayName;
        this.isAd = isAd;
        this.inPostBrand = (inPostBrand == null || inPostBrand.trim().isEmpty()) ? null : inPostBrand;
        this.domain = domain == null ? "none" : domain;
        this.claimQuery = claimQuery == null ? "" : claimQuery;
        if (mentionedEntities == null || mentionedEntities.isEmpty()) {
            this.mentionedEntities = Collections.emptyList();
        } else {
            List<String> copy = new ArrayList<String>(mentionedEntities.size());
            for (String entity : mentionedEntities) {
                if (entity != null) {
                    String trimmed = entity.trim();
                    if (!trimmed.isEmpty()) {
                        copy.add(trimmed);
                    }
                }
            }
            this.mentionedEntities = copy.isEmpty()
                    ? Collections.<String>emptyList()
                    : Collections.unmodifiableList(copy);
        }
        this.latencyMs = sanitizeNonNegative(latencyMs);
        this.caption = caption;
        this.speech = speech;
        this.visitId = visitId;
        this.secondsIn = secondsIn;
    }

    /** The same decision with the Reel's own words added, and which viewing it belongs to, and how far in. */
    public Stage1TriageOutput withWords(String caption, String speech, String visitId, int secondsIn) {
        return new Stage1TriageOutput(shouldInvestigate, triggerReason, triggerTimeSec, handle, displayName,
                isAd, inPostBrand, domain, claimQuery, mentionedEntities, latencyMs, caption, speech, visitId,
                secondsIn);
    }

    private static double sanitizeNonNegative(double value) {
        if (Double.isNaN(value) || Double.isInfinite(value) || value < 0.0) {
            return 0.0;
        }
        return value;
    }
}
