package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Minimal Reel metadata extracted from the active Instagram Accessibility tree.
 */
public final class ReelSnapshot {
    public final String reelKey;
    public final String handle;
    public final List<String> coHandles;
    public final String displayName;
    public final boolean isAd;
    public final String captionLine1;

    public ReelSnapshot(
            String handle,
            List<String> coHandles,
            String displayName,
            boolean isAd,
            String captionLine1) {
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
        this.reelKey = this.handle + "|" + this.captionLine1 + "|" + (isAd ? "1" : "0");
    }
}
