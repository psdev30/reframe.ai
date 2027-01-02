package com.reframe.app.ui;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.Keyframe;
import android.animation.ObjectAnimator;
import android.animation.PropertyValuesHolder;
import android.animation.ValueAnimator;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Outline;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.text.LineBreaker;
import android.os.Build;
import android.os.Bundle;
import android.text.Layout;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.animation.Interpolator;
import android.view.animation.PathInterpolator;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import com.reframe.app.core.Receipt;
import com.reframe.app.core.Stage2Verdict;

import java.util.ArrayList;
import java.util.List;

/**
 * One surface for "Checking…", the badge and the details it grows into. The Mac's version is badge.js.
 *
 * <p>Every frame is drawn from a few numbers between 0 and 1. Turning around halfway starts from the current
 * number, so nothing jumps. With the phone's animations off, the numbers change at once.
 */
final class BadgeView extends ViewGroup {
    interface Actions {
        /** The badge, or the title it becomes, was tapped. */
        void onToggle();

        void onClose();

        void onRecheck();

        /** Returns what went wrong, or null. */
        String onLink(String url);

        /** Returns what went wrong, or null. */
        String onDispute();
    }

    private static final Interpolator GROW = new PathInterpolator(0.32f, 0.72f, 0f, 1f);
    private static final long GROW_MS = 460;
    private static final Typeface MEDIUM = Typeface.create("sans-serif-medium", Typeface.NORMAL);

    private final Actions actions;
    /** True for the card that can open. False for the small badge, which is only as big as it looks. */
    private final boolean card;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private final Button pill;
    private final TextView label;
    private final TextView second;
    private final LinearLayout checking;
    private final Cookie cookie;
    private LinearLayout details;
    private ScrollView scroll;
    private LinearLayout body;
    private LinearLayout foot;
    private TextView note;
    private View recheck;
    private Cross close;

    private int mostHeight = Integer.MAX_VALUE;
    private String severity = "none";
    private boolean both;
    private boolean hasFinding;

    // Sizes, known after measuring.
    private BadgeShape shape = new BadgeShape(0, 0, 0, 0, 0);
    private int closedHeight, closedWidth, headHeight;
    private final float[] labelAt = new float[3], secondAt = new float[3]; // Closed x, open x, open scale.

    // What is on screen now.
    private float open;    // 0 is the badge, 1 is the card.
    private float found;   // 0 is "Checking…", 1 is the badge.
    private float cardHeight = -1; // The open height, which moves when a second finding arrives.
    private boolean opening;
    private ValueAnimator growing, finding, stretching;

    BadgeView(Context context, boolean card, Actions actions) {
        super(context);
        this.card = card;
        this.actions = actions;
        setWillNotDraw(false);
        setClipToOutline(true);
        setOutlineProvider(new ViewOutlineProvider() {
            @Override
            public void getOutline(View view, Outline outline) {
                outline.setRoundRect(Math.round(shapeLeft()), 0, getWidth(), Math.round(shapeBottom()),
                        shape.radius(open));
            }
        });

        pill = new Button(context);
        pill.setStateListAnimator(null);
        pill.setPadding(0, 0, 0, 0);
        pill.setOnClickListener(v -> actions.onToggle());
        pill.setAccessibilityDelegate(new AccessibilityDelegate() {
            @Override
            public void onInitializeAccessibilityNodeInfo(View host, AccessibilityNodeInfo info) {
                super.onInitializeAccessibilityNodeInfo(host, info);
                info.addAction(opening ? AccessibilityNodeInfo.AccessibilityAction.ACTION_COLLAPSE
                        : AccessibilityNodeInfo.AccessibilityAction.ACTION_EXPAND);
            }

            @Override
            public boolean performAccessibilityAction(View host, int action, Bundle args) {
                if (action == AccessibilityNodeInfo.ACTION_EXPAND || action == AccessibilityNodeInfo.ACTION_COLLAPSE) {
                    actions.onToggle();
                    return true;
                }
                return super.performAccessibilityAction(host, action, args);
            }
        });
        addView(pill);
        label = word();
        second = word();

        checking = new LinearLayout(context);
        checking.setGravity(Gravity.CENTER_VERTICAL);
        checking.setPadding(dp(12), 0, dp(16), 0);
        cookie = new Cookie(context);
        LinearLayout.LayoutParams cookieAt = new LinearLayout.LayoutParams(dp(18), dp(18));
        cookieAt.setMarginEnd(dp(8));
        checking.addView(cookie, cookieAt);
        checking.addView(text("Checking…", 13, BadgeShape.TEXT, true));
        addView(checking);
        if (card) addDetails();
    }

    private TextView word() {
        TextView word = text("", 13, BadgeShape.TEXT, true);
        word.setGravity(Gravity.CENTER);
        word.setIncludeFontPadding(false);
        word.setEllipsize(TextUtils.TruncateAt.END);
        word.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO); // The pill says it all.
        if (Build.VERSION.SDK_INT >= 29) word.setBreakStrategy(LineBreaker.BREAK_STRATEGY_BALANCED);
        else word.setBreakStrategy(Layout.BREAK_STRATEGY_BALANCED);
        addView(word);
        return word;
    }

    // ---- What it says -----------------------------------------------------------------------------------

    void showChecking(String handle) {
        setContentDescription("Checking context for @" + handle);
        pill.setVisibility(INVISIBLE);
    }

    /** Fills in the badge, and the details if this is the card. Keeps the reader's place. */
    void setFinding(String handle, Stage2Verdict verdict) {
        boolean wasShown = hasFinding;
        hasFinding = true;
        setContentDescription(null);
        pill.setVisibility(VISIBLE);
        String tie = verdict.badge != null && !verdict.badge.trim().isEmpty()
                ? verdict.badge.trim() : ReframeTokens.levelChipLabel(verdict.level);
        boolean any = verdict.hasAnyFinding();
        // A strong tie is the badge. Otherwise the badge is about the claim. The server decides which.
        boolean claimLeads = verdict.hasClaimContext() && !verdict.tieLeads();
        both = verdict.showsBoth();
        severity = verdict.severity();
        boolean plus = !claimLeads && verdict.hasClaimContext() && !verdict.claimContext.isDefensible();

        int on = any ? BadgeShape.on(severity) : BadgeShape.TEXT;
        label.setText(!any ? "@" + handle : claimLeads ? verdict.claimContext.badge : tie);
        label.setTextColor(on);
        second.setVisibility(both || plus ? VISIBLE : GONE);
        second.setText(both ? tie : "+Claim");
        second.setTextSize(both ? 13 : 11);
        second.setTextColor(both ? BadgeShape.on("medium") : BadgeShape.fill(severity));
        second.setBackground(both ? null : rounded(on, dp(99)));
        second.setPadding(both ? 0 : dp(6), both ? 0 : dp(2), both ? 0 : dp(6), both ? 0 : dp(2));
        for (TextView word : new TextView[]{label, second}) {
            word.setSingleLine(!both);
            word.setMaxLines(both ? 2 : 1);
            word.setMaxWidth(dp(both ? 112 : 210));
        }
        pill.setBackground(new RippleDrawable(
                ColorStateList.valueOf(on & 0x00FFFFFF | 0x29000000), null, new ColorDrawable(Color.WHITE)));
        pill.setContentDescription(any ? describe(verdict, tie, claimLeads) + " for @" + handle : "@" + handle);

        if (card) {
            close.setColor(both ? BadgeShape.on("medium") : on);
            fillDetails(handle, verdict, wasShown && opening);
        }
        requestLayout();
        invalidate();
    }

    private static String describe(Stage2Verdict verdict, String tie, boolean claimLeads) {
        String claimText = !verdict.hasClaimContext() ? ""
                : (verdict.claimContext.isDefensible() ? "Has some evidence: "
                        : verdict.claimContext.isDetail() ? "One detail is off: " : "Claim context: ") + verdict.claimContext.badge;
        String tieText = ReframeTokens.levelChipLabel(verdict.level) + ": " + tie;
        return claimLeads ? claimText + (verdict.showsBoth() ? ". " + tieText : "")
                : tieText + (claimText.isEmpty() ? "" : ". " + claimText);
    }

    private void addDetails() {
        Context context = getContext();
        details = new LinearLayout(context);
        details.setOrientation(LinearLayout.VERTICAL);
        details.setVisibility(INVISIBLE);
        scroll = new ScrollView(context);
        scroll.setVerticalFadingEdgeEnabled(true);
        scroll.setFadingEdgeLength(dp(16));
        scroll.setOverScrollMode(OVER_SCROLL_NEVER);
        body = new LinearLayout(context);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(18), dp(16), dp(18), dp(4));
        scroll.addView(body);
        details.addView(scroll, new LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, 0, 1));

        foot = new LinearLayout(context);
        foot.setGravity(Gravity.CENTER_VERTICAL);
        foot.setPadding(dp(18), dp(4), dp(18), dp(16));
        note = text("", 11, BadgeShape.GOOD, false);
        TextView dispute = action("Flag / Dispute");
        dispute.setOnClickListener(v -> say(actions.onDispute(), "Copied dispute report"));
        recheck = action("Re-check");
        recheck.setOnClickListener(v -> actions.onRecheck());
        foot.addView(dispute);
        LinearLayout.LayoutParams after = new LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
        after.setMarginStart(dp(10));
        foot.addView(recheck, after);
        foot.addView(note, new LinearLayout.LayoutParams(after));
        details.addView(foot);
        addView(details);

        close = new Cross(context);
        close.setContentDescription("Close evidence panel");
        close.setOnClickListener(v -> actions.onClose());
        close.setAlpha(0);
        close.setVisibility(INVISIBLE);
        addView(close);
    }

    private void fillDetails(String handle, Stage2Verdict verdict, boolean reading) {
        body.removeAllViews();
        boolean any = verdict.hasAnyFinding();
        LinearLayout who = new LinearLayout(getContext());
        who.setGravity(Gravity.CENTER_VERTICAL);
        if (any) { // Otherwise the name is the title.
            TextView name = text("@" + handle, 13, BadgeShape.TEXT_2, true);
            name.setSingleLine(true);
            name.setEllipsize(TextUtils.TruncateAt.END);
            name.setMaxWidth(dp(190));
            who.addView(name);
        }
        // "No record" would be false when the lookup never finished, and confusing beside claim context.
        // A strong label would also make a loose tie look strong.
        if (!verdict.lookupFailed() && (verdict.tieLeads() || !verdict.hasClaimContext())) {
            TextView level = text(ReframeTokens.levelChipLabel(verdict.level), 11, BadgeShape.TEXT_2, true);
            level.setPadding(dp(8), dp(2), dp(8), dp(2));
            level.setBackground(rounded(BadgeShape.ROW, dp(99)));
            LinearLayout.LayoutParams at = new LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
            at.setMarginStart(any ? dp(8) : 0);
            who.addView(level, at);
        }
        if (who.getChildCount() > 0) part(who, 0, 12);

        if (verdict.hasClaimContext()) {
            heading("CLAIM CONTEXT", 0);
            takeaway(verdict.claimContext.takeaway);
            sources(verdict.claimContext.receipts);
        }
        // With claim context alone, say nothing about ties rather than clear someone.
        if (verdict.hasTie() || !verdict.hasClaimContext()) {
            if (verdict.hasClaimContext()) heading("WHO’S BEHIND THIS", 8);
            takeaway(verdict.takeaway.trim().isEmpty() ? verdict.emptyMessage() : verdict.takeaway.trim());
            if (!verdict.receipts.isEmpty() && !verdict.hasClaimContext()) heading("SOURCES", 0);
            sources(verdict.receipts);
        }
        recheck.setVisibility(any ? GONE : VISIBLE);
        note.setText("");
        if (!reading) scroll.scrollTo(0, 0);
        for (View part : parts()) {
            part.setAlpha(reading ? 1 : 0);
            part.setTranslationY(reading ? 0 : -dp(10));
        }
        if (Build.VERSION.SDK_INT >= 28) details.setAccessibilityPaneTitle("Evidence for @" + handle);
    }

    private void heading(String words, int above) {
        TextView heading = text(words, 11, BadgeShape.MUTED, true);
        heading.setLetterSpacing(0.04f);
        if (Build.VERSION.SDK_INT >= 28) heading.setAccessibilityHeading(true);
        part(heading, above, 6);
    }

    private void takeaway(String words) {
        List<String> lines = new ArrayList<>();
        for (String line : words.split("\n")) if (!line.trim().isEmpty()) lines.add(line.trim());
        for (int i = 0; i < lines.size(); i++) {
            TextView line = text(lines.get(i).replaceFirst("^• ", ""), 14, BadgeShape.TEXT, false);
            line.setLineSpacing(dp(3), 1);
            if (lines.size() == 1) {
                part(line, 0, 12);
                continue;
            }
            LinearLayout point = new LinearLayout(getContext());
            TextView dot = text("•", 14, BadgeShape.MUTED, false);
            dot.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
            point.addView(dot, new LinearLayout.LayoutParams(dp(14), LayoutParams.WRAP_CONTENT));
            point.addView(line, new LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1));
            part(point, 0, i == lines.size() - 1 ? 12 : 8);
        }
    }

    /** Sources next to each other read as one group: round outside, nearly square between. */
    private void sources(List<Receipt> receipts) {
        for (int i = 0; i < receipts.size(); i++) {
            boolean last = i == receipts.size() - 1;
            float top = dp(i == 0 ? 18 : 6), bottom = dp(last ? 18 : 6);
            part(source(receipts.get(i), new float[]{top, top, top, top, bottom, bottom, bottom, bottom}), 0, last ? 10 : 3);
        }
    }

    private View source(Receipt receipt, float[] corners) {
        LinearLayout row = new LinearLayout(getContext());
        row.setOrientation(LinearLayout.VERTICAL);
        row.setPadding(dp(12), dp(10), dp(12), dp(10));
        GradientDrawable fill = rounded(BadgeShape.ROW, 0);
        fill.setCornerRadii(corners);
        row.setBackground(fill);
        row.addView(text(receipt.title.trim().isEmpty() ? "Documented record" : receipt.title.trim(), 13, BadgeShape.TEXT, true));
        String kind = receipt.sourceType.trim(), date = receipt.date.trim();
        String about = kind + (kind.isEmpty() || date.isEmpty() ? "" : " · ") + date;
        if (!about.isEmpty()) row.addView(text(about, 11, BadgeShape.MUTED, false));
        if (!receipt.detail.trim().isEmpty()) {
            TextView detail = text(receipt.detail.trim(), 12, BadgeShape.TEXT_2, false);
            detail.setPadding(0, dp(4), 0, 0);
            row.addView(detail);
        }
        String url = receipt.url.trim();
        boolean link = url.startsWith("https://");
        if (link || url.startsWith("in-post://")) {
            TextView hint = text(link ? "Open source ↗" : "Inline proof · shown in this post", 11,
                    link ? BadgeShape.LINK : BadgeShape.MUTED, false);
            hint.setPadding(0, dp(4), 0, 0);
            row.addView(hint);
        }
        if (link) {
            row.setBackground(new RippleDrawable(ColorStateList.valueOf(BadgeShape.LINE), fill, null));
            row.setOnClickListener(v -> say(actions.onLink(url), ""));
        }
        return row;
    }

    private void part(View view, int above, int below) {
        LinearLayout.LayoutParams at = new LinearLayout.LayoutParams(
                view instanceof TextView || ((ViewGroup) view).getChildCount() == 0 ? LayoutParams.WRAP_CONTENT : LayoutParams.MATCH_PARENT,
                LayoutParams.WRAP_CONTENT);
        at.topMargin = dp(above);
        at.bottomMargin = dp(below);
        body.addView(view, at);
    }

    private TextView action(String words) {
        TextView button = text(words, 13, BadgeShape.LINK, true);
        button.setPadding(dp(16), dp(10), dp(16), dp(10));
        button.setBackground(new RippleDrawable(
                ColorStateList.valueOf(BadgeShape.LINE), rounded(BadgeShape.ROW, dp(99)), null));
        return button;
    }

    private void say(String problem, String otherwise) {
        note.setText(problem != null ? problem : otherwise);
        note.setTextColor(problem != null ? BadgeShape.BAD : BadgeShape.GOOD);
        note.announceForAccessibility(note.getText());
    }

    private TextView text(String words, int size, int color, boolean medium) {
        TextView view = new TextView(getContext());
        view.setText(words);
        view.setTextSize(size);
        view.setTextColor(color);
        if (medium) view.setTypeface(MEDIUM);
        return view;
    }

    private static GradientDrawable rounded(int color, float radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(radius);
        return shape;
    }

    // ---- How it moves -----------------------------------------------------------------------------------

    boolean isOpening() {
        return opening;
    }

    /** Opens or closes from wherever it is now. */
    void setOpen(boolean next, Runnable done) {
        opening = next;
        stop(growing);
        details.setVisibility(VISIBLE);
        close.setVisibility(VISIBLE);
        List<View> parts = parts();
        for (int i = 0; i < parts.size(); i++) {
            View part = parts.get(i);
            long delay = next ? 20 + 16 * Math.min(i, 8) : 0;
            part.animate().setInterpolator(GROW).setStartDelay(delay).setDuration(next ? 200 : 180).alpha(next ? 1 : 0).start();
            part.animate().setStartDelay(delay).setDuration(next ? GROW_MS : 280).translationY(next ? 0 : -dp(10)).start();
        }
        close.animate().setStartDelay(next ? 140 : 0).setDuration(120).alpha(next ? 1 : 0).start();
        growing = run(open, next ? 1 : 0, GROW_MS, value -> open = value, () -> {
            if (!next) {
                details.setVisibility(INVISIBLE);
                close.setVisibility(INVISIBLE);
            }
            if (done != null) done.run();
        });
    }

    /** "Checking…" becomes the badge. */
    void showFound(boolean animate) {
        if (animate) finding = run(0, 1, 320, value -> found = value, null);
        else found = 1;
        moved();
    }

    private interface Change {
        void to(float value);
    }

    private ValueAnimator run(float from, float to, long ms, Change change, Runnable done) {
        ValueAnimator animator = ValueAnimator.ofFloat(from, to);
        animator.setDuration(ms);
        animator.setInterpolator(GROW);
        animator.addUpdateListener(a -> {
            change.to((Float) a.getAnimatedValue());
            moved();
        });
        animator.addListener(new AnimatorListenerAdapter() {
            private boolean stopped;

            @Override
            public void onAnimationCancel(Animator a) {
                stopped = true;
            }

            @Override
            public void onAnimationEnd(Animator a) {
                if (!stopped && done != null) done.run();
            }
        });
        animator.start();
        return animator;
    }

    private static void stop(Animator animator) {
        if (animator != null) animator.cancel();
    }

    @Override
    protected void onDetachedFromWindow() {
        stop(growing);
        stop(finding);
        stop(stretching);
        super.onDetachedFromWindow();
    }

    private List<View> parts() {
        List<View> parts = new ArrayList<>();
        for (int i = 0; i < body.getChildCount(); i++) parts.add(body.getChildAt(i));
        parts.add(foot);
        return parts;
    }

    /** Puts everything where the numbers say. Only moves and fades, so it is cheap to do every frame. */
    private void moved() {
        place(label, labelAt);
        place(second, secondAt);
        checking.setAlpha(1 - found);
        cookie.setTurning(found < 1);
        invalidateOutline();
        invalidate();
    }

    private void place(View word, float[] at) {
        word.setPivotX(0);
        word.setPivotY(word.getHeight() / 2f);
        word.setTranslationX(BadgeShape.mix(at[0], at[1], open));
        word.setTranslationY((headHeight - closedHeight) / 2f * open);
        float scale = BadgeShape.mix(1, at[2], open);
        word.setScaleX(scale);
        word.setScaleY(scale);
        word.setAlpha(found);
    }

    private float shapeLeft() {
        float badge = shape.left(open);
        return found >= 1 ? badge : BadgeShape.mix(getWidth() - checking.getMeasuredWidth(), badge, found);
    }

    private float shapeBottom() {
        return shape.bottom(open);
    }

    // ---- Layout and drawing -----------------------------------------------------------------------------

    void setMostHeight(int most) {
        mostHeight = most;
    }

    @Override
    protected void onMeasure(int widthSpec, int heightSpec) {
        int any = MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED);
        boolean two = second.getVisibility() != GONE;
        label.measure(any, any);
        if (two) second.measure(any, any);
        int gap = dp(6), words = label.getMeasuredWidth(), extra = two ? second.getMeasuredWidth() : 0;
        int halfWidth = Math.max(words, extra) + dp(24);
        closedHeight = Math.max(dp(BadgeShape.CLOSED_HEIGHT),
                Math.max(label.getMeasuredHeight(), two ? second.getMeasuredHeight() : 0) + dp(8));
        headHeight = closedHeight + dp(BadgeShape.HEAD_EXTRA);
        checking.measure(any, MeasureSpec.makeMeasureSpec(closedHeight, MeasureSpec.EXACTLY));
        int content = both ? 2 * halfWidth : words + (two ? gap + extra : 0) + dp(38);
        closedWidth = !hasFinding ? checking.getMeasuredWidth() : Math.max(dp(BadgeShape.LEAST_WIDTH), content);
        // Never wider than this layer. Large text can make it so.
        int room = MeasureSpec.getMode(widthSpec) == MeasureSpec.UNSPECIFIED ? closedWidth : MeasureSpec.getSize(widthSpec);
        closedWidth = Math.min(closedWidth, room);
        int width = card ? room : closedWidth, height = closedHeight, left = width - closedWidth;

        if (both) {
            labelAt[0] = left + (closedWidth / 2f - words) / 2;
            secondAt[0] = left + closedWidth / 2f + (closedWidth / 2f - extra) / 2;
        } else {
            labelAt[0] = left + (closedWidth - (content - dp(38))) / 2f;
            secondAt[0] = labelAt[0] + words + gap;
        }
        if (card) {
            labelAt[1] = dp(20);
            labelAt[2] = BadgeShape.titleScale(words,
                    both ? width / 2f - dp(26) : width - dp(72) - (two ? dp(56) : 0), both ? 1.06f : 1.2f);
            secondAt[1] = both ? width / 2f + dp(14) : labelAt[1] + words * labelAt[2] + dp(8);
            secondAt[2] = BadgeShape.titleScale(extra, both ? width / 2f - dp(64) : dp(60), 1.06f);
            int headSpec = MeasureSpec.makeMeasureSpec(headHeight, MeasureSpec.EXACTLY);
            pill.measure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY), headSpec);
            int button = MeasureSpec.makeMeasureSpec(dp(48), MeasureSpec.EXACTLY);
            close.measure(button, button);
            details.measure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY),
                    MeasureSpec.makeMeasureSpec(Math.max(0, mostHeight - headHeight), MeasureSpec.AT_MOST));
            height = headHeight + details.getMeasuredHeight();
            stretchTo(height);
        } else {
            labelAt[1] = labelAt[0];
            labelAt[2] = 1;
            secondAt[1] = secondAt[0];
            secondAt[2] = 1;
            pill.measure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY),
                    MeasureSpec.makeMeasureSpec(height, MeasureSpec.EXACTLY));
        }
        reshape(width);
        setMeasuredDimension(width, card ? Math.round(Math.max(height, cardHeight)) : height);
    }

    /** More to read while it is open: the card grows to fit, rather than jumping. */
    private void stretchTo(int height) {
        if (cardHeight < 0 || open == 0) {
            cardHeight = height;
        } else if (height != Math.round(stretchGoal)) {
            stop(stretching);
            stretching = run(cardHeight, height, GROW_MS, value -> {
                cardHeight = value;
                reshape(getWidth());
            }, null);
        }
        stretchGoal = height;
    }

    private float stretchGoal;

    private void reshape(int width) {
        shape = new BadgeShape(width, card ? cardHeight : closedHeight, closedWidth, closedHeight, headHeight);
    }

    @Override
    protected void onLayout(boolean changed, int l, int t, int r, int b) {
        int width = r - l;
        pill.layout(0, 0, pill.getMeasuredWidth(), pill.getMeasuredHeight());
        for (TextView word : new TextView[]{label, second}) { // place() moves them sideways.
            int top = (closedHeight - word.getMeasuredHeight()) / 2;
            word.layout(0, top, word.getMeasuredWidth(), top + word.getMeasuredHeight());
        }
        checking.layout(width - checking.getMeasuredWidth(), 0, width, closedHeight);
        if (card) {
            details.layout(0, headHeight, width, headHeight + details.getMeasuredHeight());
            int top = (headHeight - close.getMeasuredHeight()) / 2;
            close.layout(width - dp(5) - close.getMeasuredWidth(), top, width - dp(5), top + close.getMeasuredHeight());
        }
        moved();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        int width = getWidth();
        canvas.drawColor(BadgeShape.CARD);
        if (!"none".equals(severity)) {
            float head = shape.head(open), half = shape.half(open);
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(BadgeShape.fill(severity));
            paint.setAlpha(Math.round(255 * found));
            canvas.drawRect(0, 0, both ? half - dp(1.5f) : width, head, paint);
            if (both) {
                paint.setColor(BadgeShape.fill("medium"));
                paint.setAlpha(Math.round(255 * found));
                canvas.drawRect(half + dp(1.5f), 0, width, head, paint);
            }
        }
    }

    @Override
    protected void dispatchDraw(Canvas canvas) {
        super.dispatchDraw(canvas);
        if (open <= 0) return;
        float in = dp(1) / 2f, radius = shape.radius(open) - in; // A thin line, so the card stands out on a dark video.
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(dp(1));
        paint.setColor(BadgeShape.LINE);
        paint.setAlpha(Math.round(Color.alpha(BadgeShape.LINE) * open));
        canvas.drawRoundRect(shapeLeft() + in, in, getWidth() - in, shapeBottom() - in, radius, radius, paint);
    }

    /** What is cut away cannot be touched. The rest of the card keeps taps from closing it. */
    @Override
    public boolean dispatchTouchEvent(MotionEvent event) {
        if (event.getActionMasked() == MotionEvent.ACTION_DOWN
                && (event.getX() < shapeLeft() || event.getY() > shapeBottom())) return false;
        return super.dispatchTouchEvent(event) || card;
    }

    private int dp(float value) {
        return ReframeTokens.dp(getContext(), value);
    }

    /** A circle with eight soft bumps, as in Material's loading shapes. */
    private static final class Cookie extends View {
        private final Path path = new Path();
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private ObjectAnimator turning;

        Cookie(Context context) {
            super(context);
            paint.setColor(BadgeShape.LINK);
        }

        void setTurning(boolean turn) {
            if (!turn || !isAttachedToWindow() || !ValueAnimator.areAnimatorsEnabled()) {
                stop(turning);
                turning = null;
            } else if (turning == null) {
                turning = ObjectAnimator.ofPropertyValuesHolder(this, PropertyValuesHolder.ofFloat(ROTATION, 0, 360),
                        PropertyValuesHolder.ofKeyframe(SCALE_X, Keyframe.ofFloat(0, 1), Keyframe.ofFloat(0.5f, 0.78f), Keyframe.ofFloat(1, 1)),
                        PropertyValuesHolder.ofKeyframe(SCALE_Y, Keyframe.ofFloat(0, 1), Keyframe.ofFloat(0.5f, 0.78f), Keyframe.ofFloat(1, 1)));
                turning.setDuration(2600);
                turning.setInterpolator(new PathInterpolator(0.4f, 0, 0.2f, 1));
                turning.setRepeatCount(ValueAnimator.INFINITE);
                turning.start();
            }
        }

        @Override
        protected void onDetachedFromWindow() {
            stop(turning);
            turning = null;
            super.onDetachedFromWindow();
        }

        @Override
        protected void onSizeChanged(int w, int h, int oldW, int oldH) {
            path.reset();
            for (int i = 0; i < 96; i++) {
                double at = i / 96.0 * 2 * Math.PI, far = w / 20.0 * (8.4 + 0.9 * Math.cos(8 * at));
                float x = (float) (w / 2.0 + far * Math.cos(at)), y = (float) (h / 2.0 + far * Math.sin(at));
                if (i == 0) path.moveTo(x, y);
                else path.lineTo(x, y);
            }
            path.close();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            canvas.drawPath(path, paint);
        }
    }

    /** The close button. */
    private static final class Cross extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

        Cross(Context context) {
            super(context);
            paint.setStrokeWidth(ReframeTokens.dp(context, 2));
            paint.setStrokeCap(Paint.Cap.ROUND);
        }

        void setColor(int color) {
            paint.setColor(color);
            setBackground(new RippleDrawable(ColorStateList.valueOf(color & 0x00FFFFFF | 0x29000000), null, null));
            invalidate();
        }

        @Override
        public CharSequence getAccessibilityClassName() {
            return Button.class.getName();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float far = ReframeTokens.dp(getContext(), 5), x = getWidth() / 2f, y = getHeight() / 2f;
            canvas.drawLine(x - far, y - far, x + far, y + far, paint);
            canvas.drawLine(x + far, y - far, x - far, y + far, paint);
        }
    }
}
