package com.reframe.app.core;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * Pure-Java parser for Instagram Reels Accessibility node trees and live CC events.
 * Encodes all parser disambiguation rules from spikes/ig-a11y-probe/cc-coverage-sample.md.
 */
public final class ReelTreeParser {
    private static final Pattern COLLAB_SPLIT = Pattern.compile("\\s+and\\s+", Pattern.CASE_INSENSITIVE);
    private static final Pattern OTHERS_COUNT = Pattern.compile("^\\d+\\s+others?$", Pattern.CASE_INSENSITIVE);
    private static final Pattern MEDIA_PREFIX = Pattern.compile(
            "^(?:sponsored\\s+)?reel\\s+by\\s+", Pattern.CASE_INSENSITIVE);
    private static final Pattern MEDIA_DELIMITER = Pattern.compile(
            "[,•|\\n]|\\s+(?:double\\s+tap|tap\\s+to|liked\\s+by|\\d+[kKmMbB]?\\s+likes|\\d+[kKmMbB]?\\s+plays)\\b",
            Pattern.CASE_INSENSITIVE);

    private ReelTreeParser() {
    }

    public static ReelSnapshot parseReel(NodeView root, int screenWidth, int screenHeight) {
        if (root == null) {
            return null;
        }
        ParseState state = new ParseState();
        walk(root, screenWidth, screenHeight, false, false, state);

        if (state.isSeriesPromo) {
            return null;
        }
        String effectiveRawAuthor = state.rawAuthor;
        if (effectiveRawAuthor.isEmpty() && state.isAd) {
            if (!state.authorInfoFallback.isEmpty()) {
                effectiveRawAuthor = state.authorInfoFallback;
            } else if (!state.mediaDisplayName.isEmpty()) {
                effectiveRawAuthor = state.mediaDisplayName;
            } else if (!state.followDisplayName.isEmpty()) {
                effectiveRawAuthor = state.followDisplayName;
            }
        }
        if (effectiveRawAuthor.isEmpty()) {
            return null;
        }

        ParsedAuthor author = parseAuthor(effectiveRawAuthor);
        if (author.handle.isEmpty()) {
            return null;
        }
        if (!state.isAd && author.handle.contains(" ")) {
            return null;
        }

        String displayName;
        if (!state.followDisplayName.isEmpty()) {
            displayName = state.followDisplayName;
        } else if (!state.mediaDisplayName.isEmpty()) {
            displayName = state.mediaDisplayName;
        } else {
            displayName = author.handle;
        }

        return new ReelSnapshot(
                author.handle,
                author.coHandles,
                displayName,
                state.isAd,
                state.captionLine1);
    }

    public static String extractLiveCaption(NodeView src, int screenHeight) {
        if (src == null || !src.visibleToUser) {
            return null;
        }
        String viewId = src.viewId.trim();
        if (viewId.toLowerCase(Locale.ROOT).contains("scrubber") || !viewId.isEmpty()) {
            return null;
        }
        String className = src.className;
        if (className == null
                || className.toLowerCase(Locale.ROOT).contains("seekbar")
                || !className.endsWith("ViewGroup")) {
            return null;
        }
        String text = src.text.trim();
        String desc = src.contentDesc.trim();
        if (text.isEmpty() || !text.equals(desc)) {
            return null;
        }
        if (src.parentDesc.toLowerCase(Locale.ROOT).contains("commented:")) {
            return null;
        }
        if (isIgnoredUiPill(text)) {
            return null;
        }
        if (screenHeight > 0 && src.bottom < screenHeight * 0.25) {
            return null;
        }
        return text;
    }

    private static void walk(
            NodeView node,
            int screenWidth,
            int screenHeight,
            boolean insideCaption,
            boolean insideAuthorInfo,
            ParseState state) {
        if (node == null || !node.visibleToUser) {
            return;
        }
        if (!intersectsScreen(node, screenWidth, screenHeight)) {
            return;
        }

        String textTrim = node.text.trim();
        String descTrim = node.contentDesc.trim();

        if (textTrim.toLowerCase(Locale.ROOT).contains("watch this series")
                || descTrim.toLowerCase(Locale.ROOT).contains("watch this series")) {
            state.isSeriesPromo = true;
            return;
        }

        boolean isAuthorInfoRoot = matchesViewId(node.viewId, "clips_author_info_component");
        boolean childInsideAuthorInfo = insideAuthorInfo || isAuthorInfoRoot;

        if (insideAuthorInfo && !isAuthorInfoRoot) {
            if (startsWithIgnoreCase(textTrim, "From ") || startsWithIgnoreCase(descTrim, "From ")) {
                state.isSeriesPromo = true;
                return;
            }
            if (state.authorInfoFallback.isEmpty()
                    && !matchesViewId(node.viewId, "inline_follow_button")
                    && !matchesViewId(node.viewId, "clips_author_profile_pic")) {
                String candidate = !textTrim.isEmpty() ? textTrim : descTrim;
                if (!isIgnoredAuthorInfoText(candidate)) {
                    state.authorInfoFallback = candidate;
                }
            }
        }

        boolean isCaptionRoot = matchesViewId(node.viewId, "clips_caption_component");
        boolean childInsideCaption = insideCaption || isCaptionRoot;

        if (!insideCaption && !isCaptionRoot) {
            if (isShortAdPill(textTrim) || isShortAdPill(descTrim)) {
                state.isAd = true;
            }
        }

        if (matchesViewId(node.viewId, "clips_author_username") && state.rawAuthor.isEmpty()) {
            String candidate = !textTrim.isEmpty() ? textTrim : descTrim;
            if (!candidate.isEmpty()) {
                state.rawAuthor = candidate;
            }
        } else if (matchesViewId(node.viewId, "inline_follow_button") && state.followDisplayName.isEmpty()) {
            String candidate = !descTrim.isEmpty() ? descTrim : textTrim;
            String extracted = extractFollowDisplayName(candidate);
            if (!extracted.isEmpty()) {
                state.followDisplayName = extracted;
            }
        } else if (matchesViewId(node.viewId, "clips_media_component")) {
            String candidate = !descTrim.isEmpty() ? descTrim : textTrim;
            if (candidate.toLowerCase(Locale.ROOT).contains("sponsored reel by")) {
                state.isAd = true;
            }
            if (state.mediaDisplayName.isEmpty()) {
                String extracted = extractMediaDisplayName(candidate);
                if (!extracted.isEmpty()) {
                    state.mediaDisplayName = extracted;
                }
            }
        }

        if (insideCaption && state.captionLine1.isEmpty()) {
            if (node.className.endsWith("ViewGroup")) {
                String candidate = !descTrim.isEmpty() ? descTrim : textTrim;
                if (!isIgnoredCaptionLine(candidate)) {
                    state.captionLine1 = candidate;
                }
            }
        }

        for (NodeView child : node.children) {
            walk(child, screenWidth, screenHeight, childInsideCaption, childInsideAuthorInfo, state);
        }
    }

    private static boolean intersectsScreen(NodeView node, int screenWidth, int screenHeight) {
        if (screenWidth <= 0 || screenHeight <= 0) {
            return true;
        }
        boolean hasBounds = node.left != 0 || node.top != 0 || node.right != 0 || node.bottom != 0;
        if (!hasBounds) {
            return true;
        }
        return node.left < screenWidth
                && node.right > 0
                && node.top < screenHeight
                && node.bottom > 0;
    }

    private static boolean matchesViewId(String viewId, String targetId) {
        if (viewId == null || viewId.isEmpty()) {
            return false;
        }
        return viewId.equals(targetId) || viewId.endsWith(":id/" + targetId);
    }

    private static boolean isShortAdPill(String s) {
        return "Sponsored".equalsIgnoreCase(s) || "Ad".equalsIgnoreCase(s);
    }

    private static boolean isIgnoredUiPill(String text) {
        return "Not interested".equalsIgnoreCase(text)
                || "Interested".equalsIgnoreCase(text)
                || "Watch this series".equalsIgnoreCase(text);
    }

    private static boolean startsWithIgnoreCase(String s, String prefix) {
        return s != null && s.length() >= prefix.length()
                && s.regionMatches(true, 0, prefix, 0, prefix.length());
    }

    private static boolean isIgnoredAuthorInfoText(String text) {
        if (text == null || text.isEmpty()) {
            return true;
        }
        return "Follow".equalsIgnoreCase(text)
                || "Following".equalsIgnoreCase(text)
                || "Ad".equalsIgnoreCase(text)
                || "Sponsored".equalsIgnoreCase(text)
                || "Verified".equalsIgnoreCase(text)
                || "AI content".equalsIgnoreCase(text)
                || startsWithIgnoreCase(text, "Follow ")
                || startsWithIgnoreCase(text, "Profile picture")
                || startsWithIgnoreCase(text, "Original audio");
    }

    private static boolean isIgnoredCaptionLine(String text) {
        if (text == null || text.isEmpty()) {
            return true;
        }
        return "See more".equalsIgnoreCase(text)
                || "more".equalsIgnoreCase(text)
                || "...".equals(text);
    }

    private static String extractFollowDisplayName(String candidate) {
        if (candidate.isEmpty()) {
            return "";
        }
        if (candidate.length() > 7 && candidate.regionMatches(true, 0, "Follow ", 0, 7)) {
            return candidate.substring(7).trim();
        }
        return "";
    }

    private static String extractMediaDisplayName(String candidate) {
        if (candidate.isEmpty()) {
            return "";
        }
        java.util.regex.Matcher prefix = MEDIA_PREFIX.matcher(candidate);
        if (!prefix.find()) {
            return "";
        }
        String rest = candidate.substring(prefix.end()).trim();
        java.util.regex.Matcher delim = MEDIA_DELIMITER.matcher(rest);
        if (delim.find()) {
            rest = rest.substring(0, delim.start()).trim();
        }
        while (rest.endsWith(".") || rest.endsWith(",")) {
            rest = rest.substring(0, rest.length() - 1).trim();
        }
        return stripLeadingAt(rest);
    }

    private static ParsedAuthor parseAuthor(String rawAuthor) {
        String cleaned = rawAuthor.replace('\u00a0', ' ').trim();
        String[] parts = COLLAB_SPLIT.split(cleaned);
        String primary = "";
        List<String> coHandles = new ArrayList<String>();
        for (int i = 0; i < parts.length; i++) {
            String segment = parts[i].trim();
            if (segment.isEmpty()) {
                continue;
            }
            String[] commaParts = segment.split(",");
            for (String piece : commaParts) {
                String token = stripLeadingAt(piece.trim());
                if (token.isEmpty() || OTHERS_COUNT.matcher(token).matches()) {
                    continue;
                }
                if (primary.isEmpty()) {
                    primary = token;
                } else if (!token.equals(primary) && !coHandles.contains(token)) {
                    coHandles.add(token);
                }
            }
        }
        return new ParsedAuthor(primary, coHandles);
    }

    private static String stripLeadingAt(String value) {
        int i = 0;
        while (i < value.length() && value.charAt(i) == '@') {
            i++;
        }
        return value.substring(i).trim();
    }

    private static final class ParseState {
        String rawAuthor = "";
        String authorInfoFallback = "";
        String followDisplayName = "";
        String mediaDisplayName = "";
        boolean isAd = false;
        boolean isSeriesPromo = false;
        String captionLine1 = "";
    }

    private static final class ParsedAuthor {
        final String handle;
        final List<String> coHandles;

        ParsedAuthor(String handle, List<String> coHandles) {
            this.handle = handle;
            this.coHandles = coHandles;
        }
    }
}
