package com.reframe.app.ui;

/**
 * The badge's colors, and its shape at every moment between closed (0) and open (1). No Android code, so the
 * tests can run it without a phone. Colors and sizes are the Mac's (mvp/mac/src/overlay/badge.css).
 *
 * <p>The card is always laid out at its full open size. What changes is how much of it can be seen, measured
 * from its top right corner, so opening never lays the text out again.
 */
public final class BadgeShape {
    public static final int CARD = 0xFF1E1F20;
    public static final int ROW = 0xFF2A2B2E;
    public static final int LINE = 0x1FFFFFFF;
    public static final int TEXT = 0xFFE6E6E6;
    public static final int TEXT_2 = 0xFFC4C7C5;
    public static final int MUTED = 0xFFA2A6A9;
    public static final int LINK = 0xFFD5BAFF;
    public static final int GOOD = 0xFF6DD58C;
    public static final int BAD = 0xFFF2B8B5;

    /** In dp. */
    public static final int CARD_WIDTH = 348, CLOSED_HEIGHT = 40, LEAST_WIDTH = 150, HEAD_EXTRA = 14;
    private static final float CLOSED_RADIUS = 20, OPEN_RADIUS = 28;

    private final float width, height, closedWidth, closedHeight, headHeight;

    /** All in the same unit. The radii grow with the closed height, which is 40 dp unless the phone's text is large. */
    public BadgeShape(float width, float height, float closedWidth, float closedHeight, float headHeight) {
        this.width = width;
        this.height = height;
        this.closedWidth = closedWidth;
        this.closedHeight = closedHeight;
        this.headHeight = headHeight;
    }

    /** The fill. Color shows how serious the finding is, not which kind it is. */
    public static int fill(String severity) {
        return "high".equals(severity) ? 0xFFE37100 : "low".equals(severity) ? 0xFFC9CCCB : 0xFFD5BAFF;
    }

    /** The color of the words on that fill. */
    public static int on(String severity) {
        return "high".equals(severity) ? 0xFF311300 : "low".equals(severity) ? 0xFF2D2F31 : 0xFF42008A;
    }

    public float left(float open) {
        return mix(width - closedWidth, 0, open);
    }

    public float bottom(float open) {
        return mix(closedHeight, height, open);
    }

    public float radius(float open) {
        float unit = closedHeight / CLOSED_HEIGHT;
        return mix(CLOSED_RADIUS * unit, OPEN_RADIUS * unit, open);
    }

    /** Where the color ends. */
    public float head(float open) {
        return mix(closedHeight, headHeight, open);
    }

    /** Where the second half starts, when there are two. */
    public float half(float open) {
        return mix(width - closedWidth / 2, width / 2, open);
    }

    /** How much the badge's words grow as the card's title. Less than 1 if they would not fit. */
    public static float titleScale(float words, float room, float most) {
        return words <= 0 ? 1 : Math.min(most, Math.max(0, room) / words);
    }

    public static int mostHeight(int screen, int above, int below) {
        return Math.max(0, Math.min((int) (screen * 0.82), screen - above - below));
    }

    public static float mix(float from, float to, float much) {
        return from + (to - from) * much;
    }
}
