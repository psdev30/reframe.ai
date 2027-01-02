package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/**
 * Final UI-ready verdict adhering to docs/wording-rules.md.
 */
public final class Stage2Verdict {
    /** How the server marks an empty verdict it sent because the lookup broke. */
    private static final String FAILED_PREFIX = "stage2_error:";
    private static final List<String> FAILED_PREFIXES =
            Arrays.asList(FAILED_PREFIX, "tie_error:", "claim_context_error:");
    private static final String FAILED_MESSAGE = "The lookup did not finish. Try again in a minute.";

    public final int level;
    public final String badge;
    public final String takeaway;
    public final List<Receipt> receipts;
    public final String tieCategory;
    public final boolean gate2Relevant;
    public final boolean identityResolved;
    /** True if the creator gains when viewers agree, even when a wrong claim takes the badge. */
    public final boolean tieIsStrong;
    public final List<String> validationErrors;
    /** Null when there is nothing to add about the claim. */
    public final ClaimContext claimContext;

    public Stage2Verdict(
            int level,
            String badge,
            String takeaway,
            List<Receipt> receipts,
            String tieCategory,
            boolean gate2Relevant,
            boolean identityResolved,
            List<String> validationErrors) {
        this(level, badge, takeaway, receipts, tieCategory, gate2Relevant, identityResolved, validationErrors, null, false);
    }

    public Stage2Verdict(
            int level,
            String badge,
            String takeaway,
            List<Receipt> receipts,
            String tieCategory,
            boolean gate2Relevant,
            boolean identityResolved,
            List<String> validationErrors,
            ClaimContext claimContext,
            boolean tieIsStrong) {
        this.tieIsStrong = tieIsStrong;
        this.claimContext = claimContext;
        this.level = level;
        this.badge = badge;
        this.takeaway = takeaway == null ? "" : takeaway;
        if (receipts == null || receipts.isEmpty()) {
            this.receipts = Collections.emptyList();
        } else {
            List<Receipt> copy = new ArrayList<Receipt>(receipts.size());
            for (Receipt r : receipts) {
                if (r != null) {
                    copy.add(r);
                }
            }
            this.receipts = copy.isEmpty()
                    ? Collections.<Receipt>emptyList()
                    : Collections.unmodifiableList(copy);
        }
        this.tieCategory = tieCategory == null ? "none" : tieCategory;
        this.gate2Relevant = gate2Relevant;
        this.identityResolved = identityResolved;
        if (validationErrors == null || validationErrors.isEmpty()) {
            this.validationErrors = Collections.emptyList();
        } else {
            List<String> copy = new ArrayList<String>(validationErrors.size());
            for (String err : validationErrors) {
                if (err != null) {
                    copy.add(err);
                }
            }
            this.validationErrors = copy.isEmpty()
                    ? Collections.<String>emptyList()
                    : Collections.unmodifiableList(copy);
        }
    }

    /** A lookup that got no usable answer from the server. */
    public static Stage2Verdict failedLookup(String reason) {
        return new Stage2Verdict(0, null, "", null, "none", false, false,
                Collections.singletonList(FAILED_PREFIX + reason));
    }

    public boolean hasTie() {
        return level > 0;
    }

    public boolean hasClaimContext() {
        return claimContext != null;
    }

    /**
     * True if the tie is the badge: it is to the very thing being promoted, or there is no note about
     * the claim. A loose tie leaves the badge to the claim and only shows in the panel.
     */
    public boolean tieLeads() {
        return hasTie() && (gate2Relevant || !hasClaimContext());
    }

    /** True if the badge is half orange, half violet: a clear fact corrects the claim, and there is a strong tie. */
    public boolean showsBoth() {
        return hasTie() && tieIsStrong && "high".equals(severity());
    }

    /** Sets the badge color: "high" if a clear fact corrects the claim, "medium" for a tie or strong language, "low" if the claim is defensible or only a detail is wrong. */
    public String severity() {
        if (!hasAnyFinding()) {
            return "none";
        }
        if (tieLeads() || "arguable".equals(claimContext.finding)) {
            return "medium";
        }
        return claimContext.isDefensible() || claimContext.isDetail() ? "low" : "high";
    }

    public boolean hasAnyFinding() {
        return hasTie() || hasClaimContext();
    }

    /**
     * True if there is nothing to show because a lookup broke, for example when a free allowance ran
     * out. Not the same as finding nothing. If only one of the two lookups broke, the other's finding
     * still counts.
     */
    public boolean lookupFailed() {
        if (hasAnyFinding()) {
            return false;
        }
        for (String error : validationErrors) {
            for (String prefix : FAILED_PREFIXES) {
                if (error.startsWith(prefix)) {
                    return true;
                }
            }
        }
        return false;
    }

    /** What to tell someone who tapped when there is no finding to show. */
    public String emptyMessage() {
        return lookupFailed() ? FAILED_MESSAGE : Stage0Rules.MANUAL_TAP_EMPTY_TAKEAWAY;
    }

    public static Stage2Verdict emptyLevel0(boolean manualTap) {
        return new Stage2Verdict(
                0,
                null,
                manualTap ? Stage0Rules.MANUAL_TAP_EMPTY_TAKEAWAY : "",
                Collections.<Receipt>emptyList(),
                "none",
                false,
                false,
                Collections.<String>emptyList());
    }
}
