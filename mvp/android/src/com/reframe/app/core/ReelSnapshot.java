package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;

/**
 * Minimal Reel metadata extracted from the active Instagram Accessibility tree.
 */
public final class ReelSnapshot {
    public final String reelKey;
    /** A random ID for this viewing. It lets monitoring show the checks of one viewing together, and says nothing else. */
    public final String visitId = UUID.randomUUID().toString();
    private final long seenAtNanos = System.nanoTime();
    public final String handle;
    public final List<String> coHandles;
    public final String displayName;
    public final boolean isAd;
    public final String captionLine1;
    /** Instagram's own "Paid partnership" label, or "". For the claim check only. */
    public final String sponsorLabel;

    public ReelSnapshot(
            String handle,
            List<String> coHandles,
            String displayName,
            boolean isAd,
            String captionLine1) {
        this(handle, coHandles, displayName, isAd, captionLine1, "");
    }

    public ReelSnapshot(
            String handle,
            List<String> coHandles,
            String displayName,
            boolean isAd,
            String captionLine1,
            String sponsorLabel) {
        this.handle = handle == null ? "" : handle.trim();
        if (coHandles == null || coHandles.isEmpty()) {
            this.coHandles = Collections.emptyList();
        } else {
            List<String> copy = new ArrayList<String>(coHandles.size());
            for (String item : coHandles) {
                if (item != null) {
                    String trimmed = item.trim();
                    if (!trimmed.isEmpty()) {
                        copy.add(trimmed);
                    }
                }
            }
            this.coHandles = copy.isEmpty()
                    ? Collections.<String>emptyList()
                    : Collections.unmodifiableList(copy);
        }
        this.displayName = displayName == null ? "" : displayName;
        this.isAd = isAd;
        this.captionLine1 = captionLine1 == null ? "" : captionLine1;
        this.sponsorLabel = sponsorLabel == null ? "" : sponsorLabel.trim();
        this.reelKey = this.handle + "|" + this.captionLine1 + "|" + (isAd ? "1" : "0");
    }

    /** Whole seconds since this Reel appeared. Loops and pauses count, so it can be more than the video's length. */
    public int secondsIn() {
        return (int) ((System.nanoTime() - seenAtNanos) / 1_000_000_000L);
    }
}
