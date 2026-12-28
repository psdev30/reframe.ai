package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Fixed checks that need no language understanding: Instagram's own ad label, explicit in-post
 * disclosures such as "#ad", approved news outlets, and Reels with nothing to read. Deciding whether a Reel makes a claim
 * is the model's job, so never add topic keywords here.
 */
public final class Stage0Rules {
    public static final String MANUAL_TAP_EMPTY_TAKEAWAY =
            "Nothing documented found in public records. This does not mean no ties exist.";

    /**
     * Official accounts of news outlets the owner approved, skipped to save model calls. Add one only
     * after checking that it labels paid posts and makes them outside its newsroom (design log, D72).
     */
    private static final Set<String> NEWS_OUTLETS = Set.of("reuters", "npr", "cbsnews", "cnbc");

    private static final Set<String> BRAND_STOP_WORDS = new HashSet<String>(Arrays.asList(
            "for", "to", "in", "on", "at", "and", "or", "use", "link",
            "today", "now", "right", "because", "check", "get", "try",
            "my", "the", "this", "that", "is", "are", "with"));

    private static final Pattern COLLAB_SPLIT = Pattern.compile("\\s+and\\s+", Pattern.CASE_INSENSITIVE);

    private static final List<Pattern> DISCLOSURE_BRAND_PATTERNS = Arrays.asList(
            Pattern.compile(
                    "\\bpaid\\s+partnership\\s+with\\s+([A-Za-z0-9][A-Za-z0-9&.'\\-]*(?:\\s+[A-Za-z0-9][A-Za-z0-9&.'\\-]*){0,2})",
                    Pattern.CASE_INSENSITIVE),
            Pattern.compile(
                    "\\bsponsored\\s+by\\s+([A-Za-z0-9][A-Za-z0-9&.'\\-]*(?:\\s+[A-Za-z0-9][A-Za-z0-9&.'\\-]*){0,2})",
                    Pattern.CASE_INSENSITIVE),
            Pattern.compile(
                    "\\bbrought\\s+to\\s+you\\s+by\\s+([A-Za-z0-9][A-Za-z0-9&.'\\-]*(?:\\s+[A-Za-z0-9][A-Za-z0-9&.'\\-]*){0,2})",
                    Pattern.CASE_INSENSITIVE));

    private static final List<Pattern> DISCLOSURE_FLAG_PATTERNS = Arrays.asList(
            Pattern.compile("(?:^|\\s)#ad\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("(?:^|\\s)#sponsored\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("(?:^|\\s)#paidpartnership\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("\\bpaid\\s+partnership\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("\\baffiliate\\s+link\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("\\bcommission\\s+earned\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile(
                    "\\buse\\s+(?:my\\s+)?(?:promo\\s+|discount\\s+)?code\\s+([A-Z0-9]{3,16})\\b",
                    Pattern.CASE_INSENSITIVE));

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
     * Stays silent on native ads and in-post disclosures, which viewers can already see, and on
     * approved news outlets.
     *
     * @return the decision, or null when the model has to look at the Reel
     */
    static Stage1TriageOutput check(
            ReelSnapshot snapshot,
            List<CCChunk> ccChunks,
            boolean manualTap,
            double ccWindowSec) {
        long t0 = System.nanoTime();
        String handle = normalizeHandle(snapshot.handle);
        String displayName = snapshot.displayName;
        String caption = snapshot.captionLine1.trim();
        List<CCChunk> earlyChunks = chunksWithin(ccChunks, ccWindowSec);

        // Stage 0a: Native Instagram Ad flag — already disclosed by IG, so stay silent (unless manual tap).
        if (snapshot.isAd) {
            DisclosureResult capDisc = detectDisclosure(caption);
            String brand = nonEmpty(capDisc.brand)
                    ? capDisc.brand
                    : (nonEmpty(displayName) ? displayName.trim() : handle);
            if (manualTap) {
                return new Stage1TriageOutput(
                        true, "manual_tap", 0.0, handle, displayName, true,
                        nonEmpty(brand) ? brand : null,
                        "none", "manual creator context lookup",
                        Collections.<String>emptyList(), elapsedMs(t0));
            }
            return new Stage1TriageOutput(
                    false, "ig_ad", 0.0, handle, displayName, true,
                    nonEmpty(brand) ? brand : null,
                    "none", "", Collections.<String>emptyList(), elapsedMs(t0));
        }

        // Stage 0b: Explicit in-post disclosure in caption line 1 — already disclosed, stay silent (unless manual tap).
        DisclosureResult capDisclosure = detectDisclosure(caption);
        if (capDisclosure.disclosed) {
            if (manualTap) {
                return new Stage1TriageOutput(
                        true, "manual_tap", 0.0, handle, displayName, false,
                        capDisclosure.brand, "none", "manual creator context lookup",
                        Collections.<String>emptyList(), elapsedMs(t0));
            }
            return new Stage1TriageOutput(
                    false, "in_post_disclosure", 0.0, handle, displayName, false,
                    capDisclosure.brand, "none", "", Collections.<String>emptyList(), elapsedMs(t0));
        }

        // Stage 0c: Explicit in-post disclosure spoken in early CC — already disclosed, stay silent (unless manual tap).
        for (CCChunk chunk : earlyChunks) {
            DisclosureResult ccDisc = detectDisclosure(chunk.text);
            if (ccDisc.disclosed) {
                if (manualTap) {
                    return new Stage1TriageOutput(
                            true, "manual_tap", chunk.tSec, handle, displayName, false,
                            ccDisc.brand, "none", "manual creator context lookup",
                            Collections.<String>emptyList(), elapsedMs(t0));
                }
                return new Stage1TriageOutput(
                        false, "in_post_disclosure", chunk.tSec, handle, displayName, false,
                        ccDisc.brand, "none", "", Collections.<String>emptyList(), elapsedMs(t0));
            }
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

    private static String cleanBrand(String raw) {
        String trimmed = stripEdgeChars(raw, " .,!?;:\"'");
        if (trimmed.isEmpty()) {
            return "";
        }
        String[] tokens = trimmed.split("\\s+");
        List<String> kept = new ArrayList<String>();
        for (String tok : tokens) {
            String low = stripEdgeChars(tok.toLowerCase(Locale.ROOT), ".,!?;:\"'");
            if (BRAND_STOP_WORDS.contains(low) && !kept.isEmpty()) {
                break;
            }
            if (BRAND_STOP_WORDS.contains(low)) {
                continue;
            }
            String cleanTok = stripEdgeChars(tok, ".,!?;:\"'");
            if (!cleanTok.isEmpty()) {
                kept.add(cleanTok);
            }
            if (kept.size() >= 3) {
                break;
            }
        }
        return join(kept, " ").trim();
    }

    private static DisclosureResult detectDisclosure(String text) {
        if (text == null || text.isEmpty()) {
            return new DisclosureResult(false, null);
        }
        for (Pattern pat : DISCLOSURE_BRAND_PATTERNS) {
            Matcher m = pat.matcher(text);
            if (m.find()) {
                String brand = m.group(1) != null ? cleanBrand(m.group(1)) : "";
                return new DisclosureResult(true, brand.isEmpty() ? null : brand);
            }
        }
        for (Pattern pat : DISCLOSURE_FLAG_PATTERNS) {
            if (pat.matcher(text).find()) {
                return new DisclosureResult(true, null);
            }
        }
        return new DisclosureResult(false, null);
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

    private static boolean nonEmpty(String s) {
        return s != null && !s.trim().isEmpty();
    }

    private static String stripEdgeChars(String value, String stripChars) {
        int start = 0;
        int end = value.length();
        while (start < end && stripChars.indexOf(value.charAt(start)) >= 0) {
            start++;
        }
        while (end > start && stripChars.indexOf(value.charAt(end - 1)) >= 0) {
            end--;
        }
        return value.substring(start, end);
    }

    private static String join(List<String> items, String delimiter) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.size(); i++) {
            if (i > 0) {
                sb.append(delimiter);
            }
            sb.append(items.get(i));
        }
        return sb.toString();
    }

    private static final class DisclosureResult {
        final boolean disclosed;
        final String brand;

        DisclosureResult(boolean disclosed, String brand) {
            this.disclosed = disclosed;
            this.brand = brand;
        }
    }
}
