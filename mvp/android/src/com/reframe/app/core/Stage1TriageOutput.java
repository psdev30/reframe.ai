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
    public final String transcriptSummary;
    /** Null until a lookup is asked for. */
    public final String caption;
    public final String speech;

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
        this(shouldInvestigate, triggerReason, triggerTimeSec, handle, displayName, isAd,
                inPostBrand, domain, claimQuery, mentionedEntities, latencyMs, null);
    }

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
            double latencyMs,
            String transcriptSummary) {
        this(shouldInvestigate, triggerReason, triggerTimeSec, handle, displayName, isAd, inPostBrand,
                domain, claimQuery, mentionedEntities, latencyMs, transcriptSummary, null, null);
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
            String transcriptSummary,
            String caption,
            String speech) {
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
        this.transcriptSummary = (transcriptSummary == null || transcriptSummary.trim().isEmpty())
                ? null : transcriptSummary.trim();
        this.caption = caption;
        this.speech = speech;
    }

    /** The same decision with the Reel's own words in place of the summary of them. */
    public Stage1TriageOutput withWords(String caption, String speech) {
        return new Stage1TriageOutput(shouldInvestigate, triggerReason, triggerTimeSec, handle, displayName,
                isAd, inPostBrand, domain, claimQuery, mentionedEntities, latencyMs, null, caption, speech);
    }

    private static double sanitizeNonNegative(double value) {
        if (Double.isNaN(value) || Double.isInfinite(value) || value < 0.0) {
            return 0.0;
        }
        return value;
    }
}
