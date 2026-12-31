package com.reframe.app.ui;

import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.LayerDrawable;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import com.reframe.app.core.ContractJson;
import com.reframe.app.core.Receipt;
import com.reframe.app.core.Stage2Verdict;

import java.util.Collections;
import java.util.List;

/**
 * Manages the passive edge mark, collapsed verdict pill, and tap-to-expand Evidence Panel
 * using TYPE_ACCESSIBILITY_OVERLAY (no SYSTEM_ALERT_WINDOW).
 */
public final class OverlayController {
    private static final String TAG = "ReframeMVP";

    private final Context context;
    private final WindowManager windowManager;
    private final Handler mainHandler;

    // Accessed exclusively on mainHandler thread.
    private View pillView;
    private View panelView;

    public OverlayController(Context context) {
        this.context = context;
        this.windowManager = (WindowManager) context.getSystemService(Context.WINDOW_SERVICE);
        this.mainHandler = new Handler(Looper.getMainLooper());
    }

    public void showPassiveEdgeMark(String handle, Runnable onManualTap) {
        runOnMain(() -> {
            removePanelLocked();
            String cleanHandle = stripAt(handle);

            FrameLayout target = new FrameLayout(context);
            target.setContentDescription("Check context for @" + cleanHandle);
            target.setClickable(true);
            target.setFocusable(false);

            int markW = ReframeTokens.dp(context, ReframeTokens.EDGE_MARK_WIDTH_DP);
            int markH = ReframeTokens.dp(context, ReframeTokens.EDGE_MARK_HEIGHT_DP);
            View mark = new View(context);
            GradientDrawable markBg = new GradientDrawable();
            markBg.setShape(GradientDrawable.RECTANGLE);
            markBg.setColor(ReframeTokens.COLOR_L0_MARK);
            markBg.setCornerRadius(ReframeTokens.dp(context, ReframeTokens.PILL_RADIUS_DP));
            mark.setBackground(markBg);

            FrameLayout.LayoutParams markLp = new FrameLayout.LayoutParams(
                    markW, markH, Gravity.END | Gravity.CENTER_VERTICAL
            );
            markLp.setMarginEnd(ReframeTokens.dp(context, 2));
            target.addView(mark, markLp);

            target.setOnClickListener(v -> {
                if (onManualTap != null) {
                    onManualTap.run();
                }
            });

            int touchW = ReframeTokens.dp(context, ReframeTokens.EDGE_TOUCH_WIDTH_DP);
            int touchH = ReframeTokens.dp(context, ReframeTokens.EDGE_TOUCH_HEIGHT_DP);
            WindowManager.LayoutParams lp = createPillParams(touchW, touchH, true);
            replacePillLocked(target, lp);
        });
    }

    public void showChecking(String handle) {
        showManualLoading(handle);
    }

    public void showManualLoading(String handle) {
        runOnMain(() -> {
            removePanelLocked();
            TextView pill = createPillTextView("Checking…", ReframeTokens.COLOR_LOADING_TEXT);
            GradientDrawable bg = createRoundedRect(
                    ReframeTokens.COLOR_LOADING_BG,
                    ReframeTokens.dp(context, ReframeTokens.PILL_RADIUS_DP),
                    ReframeTokens.dp(context, ReframeTokens.BORDER_WIDTH_DP),
                    ReframeTokens.COLOR_LOADING_STROKE
            );
            pill.setBackground(bg);
            pill.setContentDescription("Checking context for @" + stripAt(handle));

            WindowManager.LayoutParams lp = createPillParams(
                    WindowManager.LayoutParams.WRAP_CONTENT,
                    WindowManager.LayoutParams.WRAP_CONTENT,
                    false
            );
            replacePillLocked(pill, lp);
        });
    }

    public void showVerdict(
            String handle,
            Stage2Verdict verdict,
            boolean isManualTap,
            Runnable onManualTap,
            Runnable onOpenUrlDone
    ) {
        runOnMain(() -> {
            Stage2Verdict effective = verdict != null ? verdict : Stage2Verdict.emptyLevel0(isManualTap);
            String cleanHandle = stripAt(handle);

            if (!effective.hasAnyFinding() && !isManualTap) {
                showPassiveEdgeMarkLocked(cleanHandle, onManualTap);
                return;
            }

            if (!effective.hasAnyFinding()) {
                showPassiveEdgeMarkLocked(cleanHandle, onManualTap);
                Stage2Verdict manualEmpty = new Stage2Verdict(
                        0,
                        null,
                        effective.emptyMessage(),
                        effective.receipts != null ? effective.receipts : Collections.emptyList(),
                        effective.tieCategory != null ? effective.tieCategory : "none",
                        false,
                        effective.identityResolved,
                        effective.validationErrors != null ? effective.validationErrors : Collections.emptyList()
                );
                openEvidencePanelLocked(cleanHandle, manualEmpty, true, onManualTap, onOpenUrlDone);
                return;
            }

            boolean reading = panelView != null; // The second finding must not close what they are reading.
            removePanelLocked();
            View badgePill = buildBadgePill(cleanHandle, effective);
            badgePill.setOnClickListener(v ->
                    openEvidencePanelLocked(cleanHandle, effective, false, onManualTap, onOpenUrlDone)
            );
            WindowManager.LayoutParams lp = createPillParams(
                    WindowManager.LayoutParams.WRAP_CONTENT,
                    WindowManager.LayoutParams.WRAP_CONTENT,
                    false
            );
            replacePillLocked(badgePill, lp);
            if (reading) {
                openEvidencePanelLocked(cleanHandle, effective, false, onManualTap, onOpenUrlDone);
            }
        });
    }

    public void hideAll() {
        runOnMain(() -> {
            removePanelLocked();
            removePillLocked();
        });
    }

    private void showPassiveEdgeMarkLocked(String cleanHandle, Runnable onManualTap) {
        removePanelLocked();
        FrameLayout target = new FrameLayout(context);
        target.setContentDescription("Check context for @" + cleanHandle);
        target.setClickable(true);
        target.setFocusable(false);

        int markW = ReframeTokens.dp(context, ReframeTokens.EDGE_MARK_WIDTH_DP);
        int markH = ReframeTokens.dp(context, ReframeTokens.EDGE_MARK_HEIGHT_DP);
        View mark = new View(context);
        GradientDrawable markBg = new GradientDrawable();
        markBg.setShape(GradientDrawable.RECTANGLE);
        markBg.setColor(ReframeTokens.COLOR_L0_MARK);
        markBg.setCornerRadius(ReframeTokens.dp(context, ReframeTokens.PILL_RADIUS_DP));
        mark.setBackground(markBg);

        FrameLayout.LayoutParams markLp = new FrameLayout.LayoutParams(
                markW, markH, Gravity.END | Gravity.CENTER_VERTICAL
        );
        markLp.setMarginEnd(ReframeTokens.dp(context, 2));
        target.addView(mark, markLp);
        target.setOnClickListener(v -> {
            if (onManualTap != null) {
                onManualTap.run();
            }
        });

        int touchW = ReframeTokens.dp(context, ReframeTokens.EDGE_TOUCH_WIDTH_DP);
        int touchH = ReframeTokens.dp(context, ReframeTokens.EDGE_TOUCH_HEIGHT_DP);
        replacePillLocked(target, createPillParams(touchW, touchH, true));
    }

    private View buildBadgePill(String cleanHandle, Stage2Verdict verdict) {
        String tieText = (verdict.badge != null && !verdict.badge.trim().isEmpty())
                ? verdict.badge.trim()
                : ReframeTokens.levelChipLabel(verdict.level);
        // A strong tie is the badge. Otherwise the badge is about the claim. The server decides which.
        boolean claimLeads = verdict.hasClaimContext() && !verdict.tieLeads();
        String badgeText = claimLeads ? verdict.claimContext.badge : tieText;

        LinearLayout container = new LinearLayout(context);
        container.setOrientation(LinearLayout.HORIZONTAL);
        container.setGravity(Gravity.CENTER);
        container.setClickable(true);
        container.setFocusable(false);
        container.setMinimumWidth(ReframeTokens.dp(context, 150));
        container.setMinimumHeight(ReframeTokens.dp(context, 40));
        container.setPadding(ReframeTokens.dp(context, 18), ReframeTokens.dp(context, 6),
                ReframeTokens.dp(context, 18), ReframeTokens.dp(context, 6));
        container.setElevation(ReframeTokens.dp(context, 4));
        String claimText = !verdict.hasClaimContext() ? ""
                : (verdict.claimContext.isDefensible() ? "Has some evidence: "
                        : verdict.claimContext.isDetail() ? "One detail is off: " : "Claim context: ") + verdict.claimContext.badge;
        String tieDescription = ReframeTokens.levelChipLabel(verdict.level) + ": " + tieText;
        String description = claimLeads
                ? claimText + (verdict.showsBoth() ? ". " + tieDescription : "")
                : tieDescription + (claimText.isEmpty() ? "" : ". " + claimText);
        container.setContentDescription(description + " for @" + cleanHandle);

        // The color is how serious the finding is, not which kind it is.
        String severity = verdict.severity();
        int[] gel = "high".equals(severity) ? ReframeTokens.GEL_HIGH
                : "low".equals(severity) ? ReframeTokens.GEL_LOW : ReframeTokens.GEL_MEDIUM;
        // Every badge is shaped like a gel capsule: a thin bright edge, and a soft light from above behind the words.
        float r = ReframeTokens.dp(context, ReframeTokens.PILL_RADIUS_DP);
        int halfWidth = ReframeTokens.dp(context, 118);
        GradientDrawable base = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, gel);
        base.setCornerRadius(r);
        GradientDrawable light = new GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM, new int[]{0x26FFFFFF, 0x00FFFFFF, 0x00FFFFFF});
        light.setCornerRadius(r);
        light.setStroke(Math.max(1, ReframeTokens.dp(context, 0.75f)), 0x40FFFFFF);
        if (verdict.showsBoth()) {
            GradientDrawable rightHalf = new GradientDrawable(
                    GradientDrawable.Orientation.TOP_BOTTOM, ReframeTokens.GEL_MEDIUM);
            rightHalf.setCornerRadii(new float[]{0, 0, r, r, r, r, 0, 0});
            // The left half casts a small shadow on the right.
            GradientDrawable seam = new GradientDrawable(
                    GradientDrawable.Orientation.LEFT_RIGHT, new int[]{0x66000000, 0x00000000});
            LayerDrawable capsule = new LayerDrawable(new Drawable[]{base, rightHalf, seam, light});
            capsule.setLayerInset(1, halfWidth, 0, 0, 0);
            capsule.setLayerInset(2, halfWidth, 0, halfWidth - ReframeTokens.dp(context, 7), 0);
            container.setBackground(capsule);
        } else {
            container.setBackground(new LayerDrawable(new Drawable[]{base, light}));
        }

        TextView label = new TextView(context);
        label.setText(badgeText);
        label.setTextColor(ReframeTokens.COLOR_BADGE_TEXT);
        label.setTextSize(ReframeTokens.TEXT_BADGE_SP);
        label.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        label.setSingleLine(true);
        label.setEllipsize(TextUtils.TruncateAt.END);
        label.setMaxWidth(ReframeTokens.dp(context, 210));
        container.addView(label);

        if (!claimLeads && verdict.hasClaimContext() && !verdict.claimContext.isDefensible()) {
            TextView plus = buildLevelChip(verdict.level);
            plus.setText("+Claim");
            plus.setTextColor(ReframeTokens.COLOR_CONTEXT_TEXT);
            plus.setBackground(createRoundedRect(ReframeTokens.COLOR_CONTEXT_BG,
                    ReframeTokens.dp(context, ReframeTokens.PILL_RADIUS_DP), 0, 0));
            LinearLayout.LayoutParams plusLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
            );
            plusLp.setMarginStart(ReframeTokens.dp(context, 6));
            container.addView(plus, plusLp);
        }

        if (verdict.showsBoth()) { // Two equal halves: claim, then tie.
            TextView tie = new TextView(context);
            tie.setText(tieText);
            tie.setTextColor(ReframeTokens.COLOR_BADGE_TEXT);
            container.removeAllViews();
            container.setPadding(0, 0, 0, 0);
            container.setBaselineAligned(false);
            for (TextView half : new TextView[]{label, tie}) {
                half.setTextSize(ReframeTokens.TEXT_BADGE_SP);
                half.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
                half.setGravity(Gravity.CENTER);
                half.setSingleLine(false);
                half.setMaxLines(2);
                half.setEllipsize(TextUtils.TruncateAt.END);
                half.setPadding(ReframeTokens.dp(context, 10), ReframeTokens.dp(context, 6),
                        ReframeTokens.dp(context, 10), ReframeTokens.dp(context, 6));
                container.addView(half, new LinearLayout.LayoutParams(
                        halfWidth, ViewGroup.LayoutParams.MATCH_PARENT));
            }
        }

        return container;
    }

    private void openEvidencePanelLocked(
            String cleanHandle,
            Stage2Verdict verdict,
            boolean isManualEmpty,
            Runnable onManualTap,
            Runnable onOpenUrlDone
    ) {
        removePanelLocked();

        FrameLayout scrim = new FrameLayout(context);
        scrim.setBackgroundColor(ReframeTokens.COLOR_SCRIM);
        scrim.setClickable(true);
        scrim.setFocusable(false);
        scrim.setOnClickListener(v -> removePanelLocked());

        int maxCardHeight = Math.round(
                context.getResources().getDisplayMetrics().heightPixels * (verdict.hasTie() && verdict.hasClaimContext()
                        ? ReframeTokens.CARD_MAX_HEIGHT_FRACTION_BOTH : ReframeTokens.CARD_MAX_HEIGHT_FRACTION)
        );
        BoundedCardLayout card = new BoundedCardLayout(context, maxCardHeight);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setClickable(true);
        card.setOnClickListener(v -> {
            // Swallow taps inside the card so they do not dismiss via the scrim.
        });
        card.setBackground(createRoundedRect(
                ReframeTokens.COLOR_CARD_BG,
                ReframeTokens.dp(context, ReframeTokens.CARD_RADIUS_DP),
                Math.max(1, ReframeTokens.dp(context, ReframeTokens.BORDER_WIDTH_DP)),
                ReframeTokens.COLOR_BORDER
        ));
        card.setElevation(ReframeTokens.dp(context, 12));
        card.setPadding(
                ReframeTokens.dp(context, 18),
                ReframeTokens.dp(context, 16),
                ReframeTokens.dp(context, 18),
                ReframeTokens.dp(context, 16)
        );

        // Header: @handle + Level Chip + close button.
        LinearLayout header = new LinearLayout(context);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);

        TextView handleView = new TextView(context);
        handleView.setText("@" + cleanHandle);
        handleView.setTextColor(ReframeTokens.COLOR_TEXT_PRIMARY);
        handleView.setTextSize(ReframeTokens.TEXT_HANDLE_SP);
        handleView.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        handleView.setSingleLine(true);
        handleView.setEllipsize(TextUtils.TruncateAt.END);
        LinearLayout.LayoutParams handleLp = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f
        );
        handleLp.setMarginEnd(ReframeTokens.dp(context, 8));
        header.addView(handleView, handleLp);

        // "No record" would be false when the lookup never finished, and confusing beside claim context.
        // A strong label would also make a loose tie look strong.
        if (!verdict.lookupFailed() && (verdict.tieLeads() || !verdict.hasClaimContext())) {
            TextView chip = buildLevelChip(verdict.level);
            LinearLayout.LayoutParams chipLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
            );
            chipLp.setMarginEnd(ReframeTokens.dp(context, 6));
            header.addView(chip, chipLp);
        }

        TextView closeBtn = new TextView(context);
        closeBtn.setText("×");
        closeBtn.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        closeBtn.setTextSize(22f);
        closeBtn.setGravity(Gravity.CENTER);
        closeBtn.setContentDescription("Close evidence panel");
        closeBtn.setClickable(true);
        closeBtn.setOnClickListener(v -> removePanelLocked());
        int closeSize = ReframeTokens.dp(context, 34);
        header.addView(closeBtn, new LinearLayout.LayoutParams(closeSize, closeSize));

        LinearLayout.LayoutParams headerLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        headerLp.bottomMargin = ReframeTokens.dp(context, 10);
        card.addView(header, headerLp);

        // Scrollable middle region: takeaway + receipts.
        ScrollView scrollView = new ScrollView(context);
        scrollView.setVerticalScrollBarEnabled(true);
        LinearLayout scrollBody = new LinearLayout(context);
        scrollBody.setOrientation(LinearLayout.VERTICAL);

        final TextView statusView = new TextView(context);
        statusView.setTextSize(ReframeTokens.TEXT_META_SP);
        statusView.setVisibility(View.GONE);
        statusView.setPadding(0, ReframeTokens.dp(context, 8), 0, ReframeTokens.dp(context, 4));

        // What the badge says comes first.
        LinearLayout claimSection = new LinearLayout(context);
        claimSection.setOrientation(LinearLayout.VERTICAL);
        LinearLayout tieSection = new LinearLayout(context);
        tieSection.setOrientation(LinearLayout.VERTICAL);
        scrollBody.addView(claimSection); // The claim first, then the tie, whichever is the badge.
        scrollBody.addView(tieSection);

        if (verdict.hasClaimContext()) {
            LinearLayout box = new LinearLayout(context);
            box.setOrientation(LinearLayout.VERTICAL);
            int pad = ReframeTokens.dp(context, 12);
            box.setPadding(pad, pad, pad, ReframeTokens.dp(context, 4));
            box.setBackground(createRoundedRect(
                    ReframeTokens.COLOR_CONTEXT_SURFACE,
                    ReframeTokens.dp(context, ReframeTokens.SECTION_RADIUS_DP),
                    Math.max(1, ReframeTokens.dp(context, ReframeTokens.BORDER_WIDTH_DP)),
                    ReframeTokens.COLOR_CONTEXT_BORDER
            ));
            addSectionLabel(box, "CLAIM CONTEXT", ReframeTokens.COLOR_CONTEXT_BG);
            addTakeaway(box, verdict.claimContext.takeaway);
            addReceipts(box, verdict.claimContext.receipts, statusView, onOpenUrlDone);
            LinearLayout.LayoutParams boxLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            );
            boxLp.bottomMargin = ReframeTokens.dp(context, 14);
            claimSection.addView(box, boxLp);
        }
        // With claim context alone, say nothing about ties rather than clear someone.
        if (verdict.hasTie() || !verdict.hasClaimContext()) {
            if (verdict.hasClaimContext()) {
                addSectionLabel(tieSection, "WHO’S BEHIND THIS", ReframeTokens.COLOR_TEXT_MUTED);
            }
            addTakeaway(tieSection, verdict.takeaway != null && !verdict.takeaway.trim().isEmpty()
                    ? verdict.takeaway.trim()
                    : verdict.emptyMessage());
            if (!verdict.receipts.isEmpty() && !verdict.hasClaimContext()) {
                addSectionLabel(tieSection, "SOURCES", ReframeTokens.COLOR_TEXT_MUTED);
            }
            addReceipts(tieSection, verdict.receipts, statusView, onOpenUrlDone);
        }

        scrollView.addView(scrollBody, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));
        card.addView(scrollView, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        // Footer: inline status + action buttons.
        LinearLayout footer = new LinearLayout(context);
        footer.setOrientation(LinearLayout.VERTICAL);

        footer.addView(statusView, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        LinearLayout buttonRow = new LinearLayout(context);
        buttonRow.setOrientation(LinearLayout.HORIZONTAL);
        buttonRow.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams btnRowLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        btnRowLp.topMargin = ReframeTokens.dp(context, 8);

        TextView disputeBtn = buildActionButton(
                "Flag / Dispute",
                ReframeTokens.COLOR_SURFACE_ELEVATED,
                ReframeTokens.COLOR_BORDER,
                ReframeTokens.COLOR_TEXT_SECONDARY
        );
        disputeBtn.setOnClickListener(v -> {
            String reportJson = ContractJson.serializeDisputeReport(cleanHandle, verdict);
            ClipboardManager cm = (ClipboardManager) context.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null) {
                cm.setPrimaryClip(ClipData.newPlainText("Reframe dispute report", reportJson));
                statusView.setText("Copied dispute report");
                statusView.setTextColor(ReframeTokens.COLOR_SUCCESS);
            } else {
                statusView.setText("Clipboard unavailable");
                statusView.setTextColor(ReframeTokens.COLOR_ERROR);
            }
            statusView.setVisibility(View.VISIBLE);
        });
        LinearLayout.LayoutParams disputeLp = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f
        );
        buttonRow.addView(disputeBtn, disputeLp);

        if (isManualEmpty && onManualTap != null) {
            TextView recheckBtn = buildActionButton(
                    "Re-check",
                    ReframeTokens.COLOR_L1_BG,
                    ReframeTokens.COLOR_LINK,
                    ReframeTokens.COLOR_LINK
            );
            recheckBtn.setOnClickListener(v -> {
                removePanelLocked();
                onManualTap.run();
            });
            LinearLayout.LayoutParams recheckLp = new LinearLayout.LayoutParams(
                    0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f
            );
            recheckLp.setMarginStart(ReframeTokens.dp(context, 10));
            buttonRow.addView(recheckBtn, recheckLp);
        }

        footer.addView(buttonRow, btnRowLp);
        card.addView(footer, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));
        card.setSections(header, scrollView, footer);

        FrameLayout.LayoutParams cardLp = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM
        );
        int hMargin = ReframeTokens.dp(context, 12);
        cardLp.setMargins(hMargin, ReframeTokens.dp(context, 24), hMargin, ReframeTokens.dp(context, 24));
        scrim.addView(card, cardLp);

        WindowManager.LayoutParams panelLp = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT
        );
        panelLp.gravity = Gravity.TOP | Gravity.START;
        panelView = scrim;
        safeAddView(scrim, panelLp);
    }

    private void addSectionLabel(LinearLayout parent, String text, int color) {
        TextView label = new TextView(context);
        label.setText(text);
        label.setTextColor(color);
        label.setTextSize(ReframeTokens.TEXT_META_SP);
        label.setLetterSpacing(0.08f);
        label.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        addSpaced(parent, label, 6);
    }

    private void addTakeaway(LinearLayout parent, String text) {
        TextView view = new TextView(context);
        view.setText(text);
        view.setTextColor(ReframeTokens.COLOR_TEXT_PRIMARY);
        view.setTextSize(ReframeTokens.TEXT_TAKEAWAY_SP);
        view.setLineSpacing(ReframeTokens.dp(context, 2), 1.0f);
        addSpaced(parent, view, 12);
    }

    private void addReceipts(
            LinearLayout parent, List<Receipt> receipts, TextView statusView, Runnable onOpenUrlDone) {
        for (Receipt receipt : receipts) {
            addSpaced(parent, buildReceiptRow(receipt, statusView, onOpenUrlDone), 8);
        }
    }

    private void addSpaced(LinearLayout parent, View view, int bottomMarginDp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        lp.bottomMargin = ReframeTokens.dp(context, bottomMarginDp);
        parent.addView(view, lp);
    }

    private View buildReceiptRow(Receipt receipt, TextView statusView, Runnable onOpenUrlDone) {
        LinearLayout row = new LinearLayout(context);
        row.setOrientation(LinearLayout.VERTICAL);
        row.setPadding(
                ReframeTokens.dp(context, 12),
                ReframeTokens.dp(context, 10),
                ReframeTokens.dp(context, 12),
                ReframeTokens.dp(context, 10)
        );
        row.setBackground(createRoundedRect(
                ReframeTokens.COLOR_ROW_BG,
                ReframeTokens.dp(context, ReframeTokens.ROW_RADIUS_DP),
                Math.max(1, ReframeTokens.dp(context, 0.75f)),
                ReframeTokens.COLOR_BORDER
        ));

        TextView titleView = new TextView(context);
        titleView.setText(nonEmpty(receipt.title, "Documented record"));
        titleView.setTextColor(ReframeTokens.COLOR_TEXT_PRIMARY);
        titleView.setTextSize(ReframeTokens.TEXT_BODY_SP);
        titleView.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        row.addView(titleView);

        String meta = joinMeta(receipt.sourceType, receipt.date);
        if (!meta.isEmpty()) {
            TextView metaView = new TextView(context);
            metaView.setText(meta);
            metaView.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
            metaView.setTextSize(ReframeTokens.TEXT_META_SP);
            metaView.setPadding(0, ReframeTokens.dp(context, 2), 0, 0);
            row.addView(metaView);
        }

        if (receipt.detail != null && !receipt.detail.trim().isEmpty()) {
            TextView detailView = new TextView(context);
            detailView.setText(receipt.detail.trim());
            detailView.setTextColor(ReframeTokens.COLOR_TEXT_SECONDARY);
            detailView.setTextSize(ReframeTokens.TEXT_BADGE_SP);
            detailView.setPadding(0, ReframeTokens.dp(context, 4), 0, 0);
            row.addView(detailView);
        }

        String url = receipt.url != null ? receipt.url.trim() : "";
        if (url.startsWith("https://")) {
            TextView linkHint = new TextView(context);
            linkHint.setText("Open source ↗");
            linkHint.setTextColor(ReframeTokens.COLOR_LINK);
            linkHint.setTextSize(ReframeTokens.TEXT_META_SP);
            linkHint.setPadding(0, ReframeTokens.dp(context, 5), 0, 0);
            row.addView(linkHint);

            row.setClickable(true);
            row.setOnClickListener(v -> {
                try {
                    Intent viewIntent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
                    viewIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    context.startActivity(viewIntent);
                    removePanelLocked();
                    if (onOpenUrlDone != null) {
                        onOpenUrlDone.run();
                    }
                } catch (ActivityNotFoundException | SecurityException e) {
                    statusView.setText("Could not open link on this device");
                    statusView.setTextColor(ReframeTokens.COLOR_ERROR);
                    statusView.setVisibility(View.VISIBLE);
                }
            });
        } else if (url.startsWith("in-post://")) {
            TextView inlineHint = new TextView(context);
            inlineHint.setText("Inline proof · shown in this post");
            inlineHint.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
            inlineHint.setTextSize(ReframeTokens.TEXT_META_SP);
            inlineHint.setPadding(0, ReframeTokens.dp(context, 5), 0, 0);
            row.addView(inlineHint);
        }

        return row;
    }

    private TextView buildLevelChip(int level) {
        TextView chip = new TextView(context);
        chip.setText(ReframeTokens.levelChipLabel(level));
        chip.setTextSize(ReframeTokens.TEXT_META_SP);
        chip.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        chip.setPadding(
                ReframeTokens.dp(context, 8),
                ReframeTokens.dp(context, 3),
                ReframeTokens.dp(context, 8),
                ReframeTokens.dp(context, 3)
        );
        // Neutral on purpose: only the badge uses color, for how serious the finding is.
        chip.setTextColor(ReframeTokens.COLOR_L0_CHIP_TEXT);
        chip.setBackground(createRoundedRect(
                ReframeTokens.COLOR_L0_CHIP_BG,
                ReframeTokens.dp(context, ReframeTokens.PILL_RADIUS_DP),
                Math.max(1, ReframeTokens.dp(context, 1)),
                ReframeTokens.COLOR_BORDER
        ));
        return chip;
    }

    private TextView buildActionButton(String text, int bgColor, int strokeColor, int textColor) {
        TextView btn = new TextView(context);
        btn.setText(text);
        btn.setTextColor(textColor);
        btn.setTextSize(ReframeTokens.TEXT_BADGE_SP);
        btn.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        btn.setGravity(Gravity.CENTER);
        btn.setClickable(true);
        btn.setPadding(
                ReframeTokens.dp(context, 12),
                ReframeTokens.dp(context, 10),
                ReframeTokens.dp(context, 12),
                ReframeTokens.dp(context, 10)
        );
        btn.setBackground(createRoundedRect(
                bgColor,
                ReframeTokens.dp(context, ReframeTokens.BUTTON_RADIUS_DP),
                Math.max(1, ReframeTokens.dp(context, ReframeTokens.BORDER_WIDTH_DP)),
                strokeColor
        ));
        return btn;
    }

    private TextView createPillTextView(String text, int textColor) {
        TextView tv = new TextView(context);
        tv.setText(text);
        tv.setTextColor(textColor);
        tv.setTextSize(ReframeTokens.TEXT_BADGE_SP);
        tv.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        tv.setSingleLine(true);
        tv.setPadding(
                ReframeTokens.dp(context, 12),
                ReframeTokens.dp(context, 7),
                ReframeTokens.dp(context, 12),
                ReframeTokens.dp(context, 7)
        );
        tv.setElevation(ReframeTokens.dp(context, 4));
        return tv;
    }

    private WindowManager.LayoutParams createPillParams(int width, int height, boolean isEdgeMark) {
        WindowManager.LayoutParams lp = new WindowManager.LayoutParams(
                width,
                height,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT
        );
        lp.gravity = Gravity.TOP | Gravity.END;
        lp.x = isEdgeMark ? 0 : ReframeTokens.dp(context, ReframeTokens.SAFE_ZONE_END_DP);
        lp.y = ReframeTokens.dp(context, ReframeTokens.SAFE_ZONE_TOP_DP);
        return lp;
    }

    private void replacePillLocked(View nextView, WindowManager.LayoutParams lp) {
        removePillLocked();
        pillView = nextView;
        safeAddView(nextView, lp);
    }

    private void removePillLocked() {
        if (pillView != null) {
            safeRemoveView(pillView);
            pillView = null;
        }
    }

    private void removePanelLocked() {
        if (panelView != null) {
            safeRemoveView(panelView);
            panelView = null;
        }
    }

    private void safeAddView(View view, WindowManager.LayoutParams lp) {
        if (windowManager == null) {
            return;
        }
        try {
            windowManager.addView(view, lp);
        } catch (WindowManager.BadTokenException | IllegalArgumentException | SecurityException e) {
            Log.w(TAG, "Unable to attach overlay view: " + e.getMessage());
            if (view == pillView) {
                pillView = null;
            }
            if (view == panelView) {
                panelView = null;
            }
        }
    }

    private void safeRemoveView(View view) {
        if (windowManager == null || view == null) {
            return;
        }
        try {
            windowManager.removeView(view);
        } catch (WindowManager.BadTokenException | IllegalArgumentException | IllegalStateException ignored) {
            // Window may already be detached during teardown.
        }
    }

    private void runOnMain(Runnable task) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            task.run();
        } else {
            mainHandler.post(task);
        }
    }

    private static GradientDrawable createRoundedRect(int fillColor, int radiusPx, int strokeWidthPx, int strokeColor) {
        GradientDrawable d = new GradientDrawable();
        d.setShape(GradientDrawable.RECTANGLE);
        d.setColor(fillColor);
        d.setCornerRadius(radiusPx);
        if (strokeWidthPx > 0) {
            d.setStroke(strokeWidthPx, strokeColor);
        }
        return d;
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

    private static String nonEmpty(String value, String fallback) {
        return (value != null && !value.trim().isEmpty()) ? value.trim() : fallback;
    }

    private static String joinMeta(String sourceType, String date) {
        String s = sourceType != null ? sourceType.trim() : "";
        String d = date != null ? date.trim() : "";
        if (!s.isEmpty() && !d.isEmpty()) {
            return s + " · " + d;
        }
        return !s.isEmpty() ? s : d;
    }

    /**
     * Measures pinned header and footer first, giving remaining height budget to the receipt ScrollView.
     */
    private static final class BoundedCardLayout extends LinearLayout {
        private final int maxHeightPx;
        private View headerView;
        private View scrollView;
        private View footerView;

        BoundedCardLayout(Context context, int maxHeightPx) {
            super(context);
            this.maxHeightPx = maxHeightPx;
        }

        void setSections(View header, View scroll, View footer) {
            this.headerView = header;
            this.scrollView = scroll;
            this.footerView = footer;
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            int maxH = maxHeightPx;
            int mode = MeasureSpec.getMode(heightMeasureSpec);
            int specSize = MeasureSpec.getSize(heightMeasureSpec);
            if (mode != MeasureSpec.UNSPECIFIED && specSize > 0 && specSize < maxH) {
                maxH = specSize;
            }
            if (headerView == null || scrollView == null || footerView == null) {
                super.onMeasure(widthMeasureSpec, MeasureSpec.makeMeasureSpec(maxH, MeasureSpec.AT_MOST));
                return;
            }

            int innerWidth = Math.max(0, MeasureSpec.getSize(widthMeasureSpec) - getPaddingLeft() - getPaddingRight());
            int childWidthSpec = MeasureSpec.makeMeasureSpec(innerWidth, MeasureSpec.EXACTLY);
            int unspecH = MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED);

            measureChildWithMarginsCompat(headerView, childWidthSpec, unspecH);
            measureChildWithMarginsCompat(footerView, childWidthSpec, unspecH);

            int fixedHeight = getPaddingTop() + getPaddingBottom()
                    + measuredHeightWithMargins(headerView)
                    + measuredHeightWithMargins(footerView);
            int scrollBudget = Math.max(0, maxH - fixedHeight);

            measureChildWithMarginsCompat(scrollView, childWidthSpec,
                    MeasureSpec.makeMeasureSpec(scrollBudget, MeasureSpec.AT_MOST));

            int totalHeight = Math.min(maxH, fixedHeight + measuredHeightWithMargins(scrollView));
            setMeasuredDimension(resolveSize(MeasureSpec.getSize(widthMeasureSpec), widthMeasureSpec), totalHeight);
        }

        private static void measureChildWithMarginsCompat(View child, int wSpec, int hSpec) {
            child.measure(wSpec, hSpec);
        }

        private static int measuredHeightWithMargins(View child) {
            int h = child.getMeasuredHeight();
            ViewGroup.LayoutParams rawLp = child.getLayoutParams();
            if (rawLp instanceof MarginLayoutParams) {
                MarginLayoutParams lp = (MarginLayoutParams) rawLp;
                h += lp.topMargin + lp.bottomMargin;
            }
            return h;
        }
    }
}
