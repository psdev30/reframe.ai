package com.reframe.app.ui;

import android.content.Context;
import android.util.TypedValue;

/**
 * Sizes, and the setup screen's colors. The badge's colors are in {@link BadgeShape}.
 */
public final class ReframeTokens {
    private ReframeTokens() {}

    // Safe-zone offsets keeping live badges clear of IG top chrome, Ad labels, right rail, and CC.
    public static final int SAFE_ZONE_TOP_DP = 92;
    public static final int SAFE_ZONE_END_DP = 12;

    // L0 passive edge mark geometry.
    public static final int EDGE_MARK_WIDTH_DP = 4;
    public static final int EDGE_MARK_HEIGHT_DP = 32;
    public static final int EDGE_TOUCH_WIDTH_DP = 28;
    public static final int EDGE_TOUCH_HEIGHT_DP = 48;

    // Radii and strokes.
    public static final int PILL_RADIUS_DP = 999;
    public static final int SECTION_RADIUS_DP = 14;
    public static final int BUTTON_RADIUS_DP = 10;
    public static final float BORDER_WIDTH_DP = 1.0f;

    // Dark glass surfaces, borders, and text.
    public static final int COLOR_APP_BG = 0xFF0B1120;
    public static final int COLOR_SURFACE = 0xFF111827;
    public static final int COLOR_SURFACE_ELEVATED = 0xFF1E293B;
    public static final int COLOR_BORDER = 0x33FFFFFF;
    public static final int COLOR_TEXT_PRIMARY = 0xFFF8FAFC;
    public static final int COLOR_TEXT_SECONDARY = 0xFFCBD5E1;
    public static final int COLOR_TEXT_MUTED = 0xFF94A3B8;
    public static final int COLOR_SUCCESS = 0xFF34D399;
    public static final int COLOR_ERROR = 0xFFF87171;
    public static final int COLOR_WARNING = 0xFFFBBF24;

    // Buttons on the setup screen. The badge has its own colors, in BadgeShape.
    public static final int COLOR_HIGH_BG = 0xFFBE4403;
    public static final int COLOR_MEDIUM_BG = 0xFF293986;
    public static final int COLOR_BADGE_TEXT = 0xFFFFFFFF;

    public static final int COLOR_L0_MARK = 0x6694A3B8;

    // Typography sizes (sp).
    public static final float TEXT_TITLE_SP = 22f;
    public static final float TEXT_SECTION_SP = 15f;
    public static final float TEXT_BODY_SP = 13f;
    public static final float TEXT_BADGE_SP = 12f;
    public static final float TEXT_META_SP = 11f;

    public static int dp(Context ctx, float dp) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP,
                dp,
                ctx.getResources().getDisplayMetrics()
        ));
    }

    public static String levelChipLabel(int level) {
        switch (level) {
            case 3:
                return "L3 Explicit";
            case 2:
                return "L2 Documented";
            case 1:
                return "L1 Single signal";
            default:
                return "L0 No record";
        }
    }
}
