package com.instagram.android;

import android.app.Activity;
import android.content.Context;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Shows made-up Reels with the accessibility structure of real ones. Swipe up for the next. */
public final class TestReelsActivity extends Activity {
    /** handle, display name, caption, then spoken lines. All wording is written for this test. */
    private static final String[][] REELS = {
            {"test_office_comedy", "Office Comedy (test)", "POV: it's tax season \uD83D\uDE02",
                    "My boss said the budget is tight this year.",
                    "So I tried to claim the office plant as a dependent.",
                    "The plant has done more work than me."},
            {"phrma", "PhRMA", "Fewer cures on the way",
                    "When the government sets the price of medicine,",
                    "companies stop developing new treatments,",
                    "and patients end up waiting longer for cures."},
            // The mock server has a claim note for these two. The second also has a strong tie.
            {"demo_claim_only", "Detox Demo (test)", "What foot pads really do",
                    "These pads pull toxins out through your feet.",
                    "By morning they turn brown.",
                    "That color is everything leaving your body."},
            {"demo_half_and_half", "Detox Founder (test)", "Why I started my company",
                    "These pads pull toxins out through your feet.",
                    "By morning they turn brown.",
                    "That color is everything leaving your body."},
    };
    private static final int[][] COLORS = {{0xFF3B2F63, 0xFF101018}, {0xFF134E4A, 0xFF0B1220}};
    private static final long FIRST_LINE_MS = 700L;
    private static final long LINE_GAP_MS = 1100L;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private FrameLayout page;
    private TextNode username;
    private TextNode caption;
    private TextNode captions;
    private int index = 0;
    private float downY;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);

        page = new FrameLayout(this);
        page.setId(R.id.clips_media_component);
        root.addView(page, new FrameLayout.LayoutParams(-1, -1));

        captions = new TextNode(this, 20, Color.WHITE);
        captions.label.setBackgroundColor(0x99000000);
        captions.label.setGravity(Gravity.CENTER);
        FrameLayout.LayoutParams cc = new FrameLayout.LayoutParams(-1, -2, Gravity.CENTER);
        cc.leftMargin = cc.rightMargin = dp(36);
        page.addView(captions, cc);

        LinearLayout info = new LinearLayout(this);
        info.setOrientation(LinearLayout.VERTICAL);
        LinearLayout author = new LinearLayout(this);
        author.setId(R.id.clips_author_info_component);
        username = new TextNode(this, 17, Color.WHITE);
        username.setId(R.id.clips_author_username);
        author.addView(username);
        info.addView(author);
        FrameLayout captionBox = new FrameLayout(this);
        captionBox.setId(R.id.clips_caption_component);
        caption = new TextNode(this, 15, 0xFFE5E7EB);
        captionBox.addView(caption);
        info.addView(captionBox);
        FrameLayout.LayoutParams bottom = new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM);
        bottom.leftMargin = dp(16);
        bottom.bottomMargin = dp(48);
        page.addView(info, bottom);

        TextView banner = new TextView(this);
        banner.setText("TEST STAND-IN, NOT INSTAGRAM · made-up Reels");
        banner.setTextColor(Color.BLACK);
        banner.setTextSize(12);
        banner.setGravity(Gravity.CENTER);
        banner.setPadding(0, dp(30), 0, dp(6));
        banner.setBackgroundColor(0xFFFACC15);
        root.addView(banner, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP));

        setContentView(root);
        index = getIntent().getIntExtra("reel", 0) % REELS.length;
        show();
    }

    private void show() {
        handler.removeCallbacksAndMessages(null);
        String[] reel = REELS[index];
        page.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR, COLORS[index % COLORS.length]));
        page.setContentDescription("Reel by " + reel[1] + ", Double tap to play or pause.");
        username.setValue(reel[0]);
        caption.setValue(reel[2]);
        captions.setValue("");
        // Real Reels report a scroll when a new one snaps into place.
        page.sendAccessibilityEvent(AccessibilityEvent.TYPE_VIEW_SCROLLED);
        for (int i = 3; i < reel.length; i++) {
            String line = reel[i];
            handler.postDelayed(() -> captions.setValue(line), FIRST_LINE_MS + LINE_GAP_MS * (i - 3));
        }
    }

    @Override
    public boolean dispatchTouchEvent(MotionEvent e) {
        if (e.getAction() == MotionEvent.ACTION_DOWN) {
            downY = e.getY();
        } else if (e.getAction() == MotionEvent.ACTION_UP && downY - e.getY() > dp(80)) {
            page.animate().translationY(-page.getHeight()).setDuration(250).withEndAction(() -> {
                index = (index + 1) % REELS.length;
                page.setTranslationY(0);
                show();
            });
        }
        return true;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    /** One node that reports its text as both text and description, as Instagram's do. */
    private static final class TextNode extends FrameLayout {
        final TextView label;

        TextNode(Context c, int sp, int color) {
            super(c);
            label = new TextView(c);
            label.setTextSize(sp);
            label.setTextColor(color);
            label.setPadding(16, 10, 16, 10);
            label.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_YES);
            addView(label);
        }

        void setValue(String value) {
            label.setText(value);
            label.setVisibility(value.isEmpty() ? INVISIBLE : VISIBLE);
            setContentDescription(value);
        }

        @Override
        public void onInitializeAccessibilityNodeInfo(AccessibilityNodeInfo info) {
            super.onInitializeAccessibilityNodeInfo(info);
            info.setClassName("android.view.ViewGroup");
            info.setText(label.getText());
        }
    }
}
