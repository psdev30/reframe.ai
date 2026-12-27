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
    public final List<Receipt> receipts;

    public ClaimContext(String badge, String takeaway, String contextCategory, List<Receipt> receipts) {
        this.badge = badge == null ? "" : badge.trim();
        this.takeaway = takeaway == null ? "" : takeaway.trim();
        this.contextCategory = contextCategory == null ? "none" : contextCategory;
        this.receipts = receipts == null
                ? Collections.<Receipt>emptyList()
                : Collections.unmodifiableList(new ArrayList<Receipt>(receipts));
    }
}
