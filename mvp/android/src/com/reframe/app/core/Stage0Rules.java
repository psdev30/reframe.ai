package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Fixed checks that need no language understanding: Instagram's own ad label, approved news outlets,
 * and Reels with nothing to read. Deciding whether a Reel makes a claim is the model's job, so never
 * add topic keywords here. A post that only names a sponsor goes to the model too (design log, D85).
 */
public final class Stage0Rules {
    public static final String MANUAL_TAP_EMPTY_TAKEAWAY =
            "Nothing documented found in public records. This does not mean no ties exist.";

    /**
     * Official accounts of news outlets the owner approved, skipped to save model calls. Add one only
     * after checking that it labels paid posts and makes them outside its newsroom (design log, D72).
     * VICE News is the owner's exception (D144).
     */
    private static final Set<String> NEWS_OUTLETS = Set.of("reuters", "npr", "cbsnews", "cnbc", "vicenews");

    private static final Pattern COLLAB_SPLIT = Pattern.compile("\\s+and\\s+", Pattern.CASE_INSENSITIVE);

    private static final Pattern HASHTAG_PATTERN = Pattern.compile("#\\S+");
    private static final Pattern WORD_TOKEN_PATTERN = Pattern.compile("[A-Za-z0-9]{2,}");

    private Stage0Rules() {
    }

    public static String normalizeHandle(String rawHandle) {
        if (rawHandle == null) {
            return "";
        }
        String cleaned = rawHandle.replace('\u00a0', ' ').trim();
        int i = 0;
        while (i < cleaned.length() && cleaned.charAt(i) == '@') {
            i++;
        }
        cleaned = cleaned.substring(i);
        String[] parts = COLLAB_SPLIT.split(cleaned, 2);
        return parts[0].trim();
    }

    /**
     * Stays silent on Instagram's own ads, which viewers can already see, and on approved news outlets.
     *
     * @return the decision, or null when the model has to look at the Reel
     */
    static Stage1TriageOutput check(ReelSnapshot snapshot, boolean manualTap) {
        long t0 = System.nanoTime();

        // Stage 0a: Instagram's own ad label. A tap still checks it.
        if (snapshot.isAd) {
            String handle = normalizeHandle(snapshot.handle);
            String brand = snapshot.displayName != null && !snapshot.displayName.trim().isEmpty()
                    ? snapshot.displayName.trim() : handle;
            return new Stage1TriageOutput(
                    manualTap, manualTap ? "manual_tap" : "ig_ad", 0.0, handle, snapshot.displayName, true,
                    brand.isEmpty() ? null : brand,
                    "none", manualTap ? "manual creator context lookup" : "",
                    Collections.<String>emptyList(), elapsedMs(t0));
        }

        // Stage 0e: an approved news outlet, posting alone. A tap still checks it.
        if (!manualTap && isApprovedNews(snapshot)) {
            return noClaim(snapshot, false, "news_outlet", 0.0, t0);
        }

        return null;
    }

    /** Matches the exact account. A post shared with another account could be a paid one, so it is checked. */
    public static boolean isApprovedNews(ReelSnapshot snapshot) {
        String account = snapshot.handle.replace("@", "").toLowerCase(Locale.ROOT);
        return snapshot.coHandles.isEmpty() && NEWS_OUTLETS.contains(account);
    }

    /** Silence, or a plain creator lookup when the user tapped for one. */
    public static Stage1TriageOutput noClaim(
            ReelSnapshot snapshot, boolean manualTap, String reason, double triggerTimeSec, long startNano) {
        return new Stage1TriageOutput(
                manualTap, manualTap ? "manual_tap" : reason, triggerTimeSec,
                normalizeHandle(snapshot.handle), snapshot.displayName,
                false, null, "none", manualTap ? "manual creator context lookup" : "",
                Collections.<String>emptyList(), elapsedMs(startNano));
    }

    static List<CCChunk> chunksWithin(List<CCChunk> ccChunks, double ccWindowSec) {
        List<CCChunk> early = new ArrayList<CCChunk>();
        if (ccChunks != null) {
            for (CCChunk chunk : ccChunks) {
                if (chunk != null && chunk.tSec <= ccWindowSec) {
                    early.add(chunk);
                }
            }
        }
        return early;
    }

    static String joinText(List<CCChunk> chunks) {
        StringBuilder sb = new StringBuilder();
        for (CCChunk chunk : chunks) {
            if (sb.length() > 0) {
                sb.append(' ');
            }
            sb.append(chunk.text);
        }
        return sb.toString().trim();
    }

    static boolean isEmptyCaption(String caption) {
        String stripped = caption == null ? "" : caption.trim();
        if (stripped.isEmpty()) {
            return true;
        }
        if ("see more".equalsIgnoreCase(stripped)
                || "more".equalsIgnoreCase(stripped)
                || "...".equals(stripped)) {
            return true;
        }
        String withoutTags = HASHTAG_PATTERN.matcher(stripped).replaceAll("");
        Matcher wordMatcher = WORD_TOKEN_PATTERN.matcher(withoutTags);
        int count = 0;
        while (wordMatcher.find()) {
            count++;
            if (count >= 3) {
                return false;
            }
        }
        return true;
    }

    static double elapsedMs(long startNano) {
        double ms = (System.nanoTime() - startNano) / 1_000_000.0;
        return Math.round(ms * 100.0) / 100.0;
    }
}
