package com.reframe.app.ui;

import android.content.Context;
import android.util.TypedValue;

/**
 * Visual design tokens from Subthread #5 (Real-Reel UI Sketch) for the Android overlay and setup UI.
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
    public static final int CARD_RADIUS_DP = 20;
    public static final int SECTION_RADIUS_DP = 14;
    public static final int ROW_RADIUS_DP = 12;
    public static final int BUTTON_RADIUS_DP = 10;
    public static final float BORDER_WIDTH_DP = 1.0f;
    public static final float L1_STROKE_DP = 1.5f;
    public static final float CARD_MAX_HEIGHT_FRACTION = 0.58f;
    public static final float CARD_MAX_HEIGHT_FRACTION_BOTH = 0.68f;

    // Dark glass surfaces, borders, and text.
    public static final int COLOR_APP_BG = 0xFF0B1120;
    public static final int COLOR_SURFACE = 0xFF111827;
    public static final int COLOR_SURFACE_ELEVATED = 0xFF1E293B;
    public static final int COLOR_CARD_BG = 0xF0111827;
    public static final int COLOR_ROW_BG = 0xFF1A2332;
    public static final int COLOR_SCRIM = 0x80000000;
    public static final int COLOR_BORDER = 0x33FFFFFF;
    public static final int COLOR_TEXT_PRIMARY = 0xFFF8FAFC;
    public static final int COLOR_TEXT_SECONDARY = 0xFFCBD5E1;
    public static final int COLOR_TEXT_MUTED = 0xFF94A3B8;
    public static final int COLOR_LINK = 0xFF38BDF8;
    public static final int COLOR_SUCCESS = 0xFF34D399;
    public static final int COLOR_ERROR = 0xFFF87171;
    public static final int COLOR_WARNING = 0xFFFBBF24;

    // Badge colors: how serious the finding is (D96).
    public static final int COLOR_HIGH_BG = 0xFFBE4403;
    public static final int COLOR_MEDIUM_BG = 0xFF293986;
    public static final int COLOR_BADGE_TEXT = 0xFFFFFFFF;
    // The same colors as a gel, top to bottom.
    static final int[] GEL_HIGH = {0xFFD55D0D, COLOR_HIGH_BG, 0xFFA03410};
    static final int[] GEL_MEDIUM = {0xFF374F9D, COLOR_MEDIUM_BG, 0xFF1F2867};
    static final int[] GEL_LOW = {0xFF5F636D, 0xFF494D56, 0xFF343840};

    public static final int COLOR_L1_BG = 0xCC111827;
    public static final int COLOR_L1_STROKE = 0xFF94A3B8;
    public static final int COLOR_L1_TEXT = 0xFFE2E8F0;

    // Claim context: violet, so it is never read as an evidence level.
    public static final int COLOR_CONTEXT_BG = 0xFFC4B5FD;
    public static final int COLOR_CONTEXT_TEXT = 0xFF1E1B4B;
    public static final int COLOR_CONTEXT_BORDER = 0x73A78BFA;
    public static final int COLOR_CONTEXT_SURFACE = 0x1FA78BFA;

    public static final int COLOR_L0_MARK = 0x6694A3B8;
    public static final int COLOR_L0_CHIP_BG = 0xCC1E293B;
    public static final int COLOR_L0_CHIP_TEXT = 0xFFCBD5E1;

    public static final int COLOR_LOADING_BG = 0xE61E293B;
    public static final int COLOR_LOADING_STROKE = 0x6694A3B8;
    public static final int COLOR_LOADING_TEXT = 0xFFE2E8F0;

    // Typography sizes (sp).
    public static final float TEXT_TITLE_SP = 22f;
    public static final float TEXT_HANDLE_SP = 16f;
    public static final float TEXT_SECTION_SP = 15f;
    public static final float TEXT_TAKEAWAY_SP = 14f;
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
