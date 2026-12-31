package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Sourced context on the claim itself, whoever made it.
 */
public final class ClaimContext {
    public final String badge;
    public final String takeaway;
    public final String contextCategory;
    /**
     * "corrected": a clear fact corrects the claim. "arguable": strong language that no single fact settles.
     * "defensible": some real evidence, not conclusive, and the broader idea is sound.
     * "detail": a clear fact corrects a detail, but the main point still holds.
     */
    public final String finding;
    public final List<Receipt> receipts;

    public boolean isDefensible() {
        return "defensible".equals(finding);
    }

    public boolean isDetail() {
        return "detail".equals(finding);
    }

    public ClaimContext(String badge, String takeaway, String contextCategory, String finding, List<Receipt> receipts) {
        this.finding = finding == null ? "corrected" : finding;
        this.badge = badge == null ? "" : badge.trim();
        this.takeaway = takeaway == null ? "" : takeaway.trim();
        this.contextCategory = contextCategory == null ? "none" : contextCategory;
        this.receipts = receipts == null
                ? Collections.<Receipt>emptyList()
                : Collections.unmodifiableList(new ArrayList<Receipt>(receipts));
    }
}
