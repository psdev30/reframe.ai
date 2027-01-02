package com.reframe.app.ui;

import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewTreeObserver;
import android.view.WindowManager;
import android.widget.FrameLayout;

import com.reframe.app.core.ContractJson;
import com.reframe.app.core.Stage2Verdict;

import java.util.ArrayList;
import java.util.List;

/**
 * Places the edge mark, the badge and its details over Instagram, using TYPE_ACCESSIBILITY_OVERLAY
 * (no SYSTEM_ALERT_WINDOW). {@link BadgeView} draws them.
 *
 * <p>A window catches every touch inside it, so the badge's window is only as big as the badge. Resizing a
 * window can flicker. So to open, a second window as big as the screen draws the same badge exactly on top,
 * and that one grows. When it has shrunk back, it goes away and the small one shows again.
 */
public final class OverlayController {
    private static final String TAG = "ReframeMVP";
    private static final int FADE_MS = 180;
    /** Long enough for a new window's first frame to be on screen before the one under it goes. */
    private static final int HANDOVER_MS = 50;

    private final Context context;
    private final WindowManager windowManager;
    private final Handler mainHandler;

    // Accessed exclusively on mainHandler thread.
    private View small;       // The edge mark, "Checking…" or the badge.
    private View panel;       // As big as the screen. Only there while the details are open or moving.
    private BadgeView card;   // What grows, inside the panel.
    private final List<View> leaving = new ArrayList<>();

    private String handle = "";
    private Stage2Verdict verdict;
    private Runnable onManualTap;
    private Runnable onOpenUrlDone;

    private final BadgeView.Actions actions = new BadgeView.Actions() {
        @Override
        public void onToggle() {
            if (card != null && card.isOpening()) closePanel();
            else openPanel();
        }

        @Override
        public void onClose() {
            closePanel();
        }

        @Override
        public void onRecheck() {
            Runnable tap = onManualTap;
            closePanel();
            if (tap != null) tap.run();
        }

        @Override
        public String onLink(String url) {
            try {
                context.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            } catch (ActivityNotFoundException | SecurityException e) {
                return "Could not open link on this device";
            }
            closePanel();
            if (onOpenUrlDone != null) onOpenUrlDone.run();
            return null;
        }

        @Override
        public String onDispute() {
            ClipboardManager clipboard = (ClipboardManager) context.getSystemService(Context.CLIPBOARD_SERVICE);
            if (clipboard == null) return "Clipboard unavailable";
            clipboard.setPrimaryClip(ClipData.newPlainText(
                    "Reframe dispute report", ContractJson.serializeDisputeReport(handle, verdict)));
            return null;
        }
    };

    public OverlayController(Context context) {
        this.context = context;
        this.windowManager = (WindowManager) context.getSystemService(Context.WINDOW_SERVICE);
        this.mainHandler = new Handler(Looper.getMainLooper());
    }

    public void showPassiveEdgeMark(String rawHandle, Runnable onManualTap) {
        runOnMain(() -> {
            fadeOutPanel();
            showMark(stripAt(rawHandle), onManualTap);
        });
    }

    public void showChecking(String handle) {
        showManualLoading(handle);
    }

    public void showManualLoading(String rawHandle) {
        runOnMain(() -> {
            fadeOutPanel();
            BadgeView checking = new BadgeView(context, false, actions);
            checking.showChecking(stripAt(rawHandle));
            replaceSmall(checking, badgeParams(), true);
        });
    }

    public void showVerdict(
            String rawHandle,
            Stage2Verdict shown,
            boolean isManualTap,
            Runnable onManualTap,
            Runnable onOpenUrlDone
    ) {
        runOnMain(() -> {
            handle = stripAt(rawHandle);
            verdict = shown != null ? shown : Stage2Verdict.emptyLevel0(isManualTap);
            this.onManualTap = onManualTap;
            this.onOpenUrlDone = onOpenUrlDone;

            if (!verdict.hasAnyFinding()) {
                fadeOutPanel();
                showMark(handle, onManualTap);
                if (isManualTap) openPanel(); // They asked, so say that nothing was found.
                return;
            }
            if (card != null && card.isOpening() && small instanceof BadgeView) {
                // The second finding must not close what they are reading. The small badge is hidden under it.
                card.setFinding(handle, verdict);
                ((BadgeView) small).setFinding(handle, verdict);
                return;
            }
            fadeOutPanel();
            boolean wasChecking = small instanceof BadgeView && small.getContentDescription() != null;
            BadgeView badge = new BadgeView(context, false, actions);
            badge.setFinding(handle, verdict);
            if (wasChecking) {
                // Starts out looking like "Checking…", exactly on top of it, and then becomes the badge.
                View old = small;
                small = badge;
                addWindow(badge, badgeParams());
                onFirstFrame(badge, () -> {
                    badge.showFound(true);
                    mainHandler.postDelayed(() -> removeWindow(old), HANDOVER_MS);
                });
                leaving.add(old);
            } else {
                badge.showFound(false);
                replaceSmall(badge, badgeParams(), true);
            }
        });
    }

    /** Fades out, and lets touches through at once. */
    public void hideAll() {
        runOnMain(() -> {
            fadeOutPanel();
            fadeOut(small);
            small = null;
        });
    }

    /** Takes everything away now, because the service is ending. */
    public void removeAll() {
        runOnMain(() -> {
            for (View view : new ArrayList<>(leaving)) removeWindow(view);
            removeWindow(panel);
            removeWindow(small);
            panel = null;
            small = null;
            card = null;
        });
    }

    // ---- The details ------------------------------------------------------------------------------------

    private void openPanel() {
        if (verdict == null) return;
        if (card != null) { // It was closing. Turn around.
            setTouchable(panel, true);
            card.setOpen(true, null);
            return;
        }
        int margin = dp(ReframeTokens.SAFE_ZONE_END_DP), top = dp(ReframeTokens.SAFE_ZONE_TOP_DP);
        BadgeView next = new BadgeView(context, true, actions);
        next.setFinding(handle, verdict);
        next.showFound(false);
        FrameLayout root = new FrameLayout(context) {
            @Override
            protected void onMeasure(int widthSpec, int heightSpec) {
                int room = MeasureSpec.getSize(widthSpec) - 2 * margin;
                next.getLayoutParams().width = Math.min(dp(BadgeShape.CARD_WIDTH), room);
                next.setMostHeight(BadgeShape.mostHeight(MeasureSpec.getSize(heightSpec), top, dp(48)));
                super.onMeasure(widthSpec, heightSpec);
            }
        };
        root.setOnClickListener(v -> closePanel());
        root.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        FrameLayout.LayoutParams at = new FrameLayout.LayoutParams(0, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP | Gravity.RIGHT);
        at.topMargin = top;
        at.rightMargin = margin;
        root.addView(next, at);

        View badge = small instanceof BadgeView ? small : null;
        if (badge == null) next.setAlpha(0); // Nothing to grow from: they tapped the edge mark.
        panel = root;
        card = next;
        addWindow(root, params(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT));
        onFirstFrame(root, () -> {
            if (card != next) return;
            if (badge == null) {
                next.animate().alpha(1).setDuration(FADE_MS).start();
            } else {
                int[] from = new int[2], to = new int[2]; // Two windows can start at different places.
                badge.getLocationOnScreen(from);
                next.getLocationOnScreen(to);
                next.setTranslationX(from[0] + badge.getWidth() - to[0] - next.getWidth());
                next.setTranslationY(from[1] - to[1]);
                mainHandler.postDelayed(() -> {
                    if (card == next) badge.setAlpha(0); // Its corners would stick out behind the card's rounder ones.
                }, HANDOVER_MS);
            }
            next.setOpen(true, null);
        });
    }

    private void closePanel() {
        if (card == null || !card.isOpening()) return;
        View root = panel;
        BadgeView closing = card;
        setTouchable(root, false); // Instagram works again at once. A tap on the badge reaches the small one, and turns it around.
        if (!(small instanceof BadgeView)) closing.animate().alpha(0).setStartDelay(200).setDuration(FADE_MS).start();
        closing.setOpen(false, () -> {
            if (small != null) small.setAlpha(1);
            leaving.add(root);
            if (card == closing) {
                card = null;
                panel = null;
            }
            mainHandler.postDelayed(() -> removeWindow(root), HANDOVER_MS);
        });
    }

    private void fadeOutPanel() {
        if (panel == null) return;
        fadeOut(panel);
        if (small != null) small.setAlpha(0);
        panel = null;
        card = null;
    }

    // ---- The small window -------------------------------------------------------------------------------

    private void showMark(String cleanHandle, Runnable onTap) {
        FrameLayout target = new FrameLayout(context);
        target.setContentDescription("Check context for @" + cleanHandle);
        target.setOnClickListener(v -> {
            if (onTap != null) onTap.run();
        });
        GradientDrawable bar = new GradientDrawable();
        bar.setColor(ReframeTokens.COLOR_L0_MARK);
        bar.setCornerRadius(dp(ReframeTokens.EDGE_MARK_WIDTH_DP));
        View mark = new View(context);
        mark.setBackground(bar);
        FrameLayout.LayoutParams at = new FrameLayout.LayoutParams(
                dp(ReframeTokens.EDGE_MARK_WIDTH_DP), dp(ReframeTokens.EDGE_MARK_HEIGHT_DP), Gravity.RIGHT | Gravity.CENTER_VERTICAL);
        at.rightMargin = dp(2);
        target.addView(mark, at);
        replaceSmall(target, params(dp(ReframeTokens.EDGE_TOUCH_WIDTH_DP), dp(ReframeTokens.EDGE_TOUCH_HEIGHT_DP)), false);
    }

    /** One fades out while the next fades in. */
    private void replaceSmall(View next, WindowManager.LayoutParams at, boolean grow) {
        fadeOut(small);
        small = next;
        next.setAlpha(0);
        addWindow(next, at);
        onFirstFrame(next, () -> {
            if (grow) { // It cannot slide in from the edge, as on the Mac: its window ends where it does.
                next.setPivotX(next.getWidth());
                next.setScaleX(0.92f);
                next.setScaleY(0.92f);
            }
            next.animate().alpha(1).scaleX(1).scaleY(1).setDuration(FADE_MS).start();
        });
    }

    private WindowManager.LayoutParams badgeParams() {
        WindowManager.LayoutParams at = params(
                WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT);
        at.x = dp(ReframeTokens.SAFE_ZONE_END_DP);
        return at;
    }

    // ---- Windows ----------------------------------------------------------------------------------------

    private WindowManager.LayoutParams params(int width, int height) {
        WindowManager.LayoutParams at = new WindowManager.LayoutParams(
                width,
                height,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED,
                PixelFormat.TRANSLUCENT
        );
        at.gravity = Gravity.TOP | Gravity.RIGHT;
        at.y = height == WindowManager.LayoutParams.MATCH_PARENT ? 0 : dp(ReframeTokens.SAFE_ZONE_TOP_DP);
        return at;
    }

    private void addWindow(View view, WindowManager.LayoutParams at) {
        try {
            windowManager.addView(view, at);
        } catch (WindowManager.BadTokenException | IllegalArgumentException | SecurityException e) {
            Log.w(TAG, "Unable to attach overlay view: " + e.getMessage());
            if (view == small) small = null;
            if (view == panel) {
                panel = null;
                card = null;
            }
        }
    }

    private void removeWindow(View view) {
        leaving.remove(view);
        if (view == null) return;
        try {
            windowManager.removeViewImmediate(view);
        } catch (IllegalArgumentException | IllegalStateException ignored) {
            // Already gone.
        }
    }

    private void setTouchable(View view, boolean touchable) {
        if (view == null || !view.isAttachedToWindow()) return;
        WindowManager.LayoutParams at = (WindowManager.LayoutParams) view.getLayoutParams();
        if (touchable) at.flags &= ~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        else at.flags |= WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        windowManager.updateViewLayout(view, at);
    }

    private void fadeOut(View view) {
        if (view == null) return;
        leaving.add(view);
        setTouchable(view, false);
        view.animate().cancel();
        view.animate().alpha(0).setStartDelay(0).setDuration(FADE_MS).start();
        // Not when the fade ends: a view that was never drawn has no fade.
        mainHandler.postDelayed(() -> removeWindow(view), FADE_MS + HANDOVER_MS);
    }

    /** Runs once its size and place are known, just before it is first drawn. */
    private static void onFirstFrame(View view, Runnable task) {
        view.getViewTreeObserver().addOnPreDrawListener(new ViewTreeObserver.OnPreDrawListener() {
            @Override
            public boolean onPreDraw() {
                view.getViewTreeObserver().removeOnPreDrawListener(this);
                task.run();
                return true;
            }
        });
    }

    private int dp(float value) {
        return ReframeTokens.dp(context, value);
    }

    private void runOnMain(Runnable task) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            task.run();
        } else {
            mainHandler.post(task);
        }
    }

    private static String stripAt(String rawHandle) {
        if (rawHandle == null) {
            return "creator";
        }
        String trimmed = rawHandle.trim();
        while (trimmed.startsWith("@")) {
            trimmed = trimmed.substring(1).trim();
        }
        return trimmed.isEmpty() ? "creator" : trimmed;
    }
}
