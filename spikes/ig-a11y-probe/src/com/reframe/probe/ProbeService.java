package com.reframe.probe;

import android.accessibilityservice.AccessibilityService;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Rect;
import android.os.Build;
import android.os.SystemClock;
import android.util.Log;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

public class ProbeService extends AccessibilityService {
    private static final String TAG = "ReframeProbe";
    private static final String ACTION_DUMP = "com.reframe.probe.DUMP";
    private static final String ACTION_DUMP_CLEAR = "com.reframe.probe.MARK";
    private int eventSeq = 0;

    private final BroadcastReceiver receiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            if (ACTION_DUMP.equals(intent.getAction())) {
                String label = intent.getStringExtra("label");
                if (label == null) label = "manual";
                dumpTree(label);
            } else if (ACTION_DUMP_CLEAR.equals(intent.getAction())) {
                String label = intent.getStringExtra("label");
                Log.i(TAG, "MARK t=" + SystemClock.uptimeMillis() + " label=" + label);
            }
        }
    };

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        IntentFilter filter = new IntentFilter();
        filter.addAction(ACTION_DUMP);
        filter.addAction(ACTION_DUMP_CLEAR);
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(receiver, filter, Context.RECEIVER_EXPORTED);
        } else {
            registerReceiver(receiver, filter);
        }
        Log.i(TAG, "SERVICE_CONNECTED t=" + SystemClock.uptimeMillis());
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null) return;
        int type = event.getEventType();
        String typeName = AccessibilityEvent.eventTypeToString(type);
        CharSequence cls = event.getClassName();
        CharSequence text = event.getText() != null ? event.getText().toString() : "";
        int seq = ++eventSeq;

        if (type == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED
                || type == AccessibilityEvent.TYPE_VIEW_SCROLLED) {
            Log.i(TAG, "EVT #" + seq + " t=" + SystemClock.uptimeMillis()
                    + " " + typeName
                    + " cls=" + cls
                    + " from=" + event.getFromIndex()
                    + " to=" + event.getToIndex()
                    + " count=" + event.getItemCount()
                    + " text=" + text);
            if (type == AccessibilityEvent.TYPE_VIEW_SCROLLED) {
                logCompactSummary("after_scroll_" + seq);
            }
        } else if (type == AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED) {
            // Log only nodes containing meaningful handle/caption signals to avoid spam
            AccessibilityNodeInfo src = event.getSource();
            if (src != null) {
                String rid = src.getViewIdResourceName();
                CharSequence st = src.getText();
                CharSequence sd = src.getContentDescription();
                if ((st != null && st.length() > 0) || (sd != null && sd.length() > 0)) {
                    Log.i(TAG, "CNT #" + seq + " t=" + SystemClock.uptimeMillis()
                            + " id=" + rid
                            + " cls=" + shortCls(src.getClassName())
                            + " text=" + clean(st)
                            + " desc=" + clean(sd));
                }
            }
        }
    }

    @Override
    public void onInterrupt() {}

    @Override
    public void onDestroy() {
        try { unregisterReceiver(receiver); } catch (Exception ignored) {}
        super.onDestroy();
    }

    private void dumpTree(String label) {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) {
            Log.i(TAG, "DUMP[" + label + "] t=" + SystemClock.uptimeMillis() + " root=NULL");
            return;
        }
        Log.i(TAG, "=== DUMP_BEGIN[" + label + "] t=" + SystemClock.uptimeMillis()
                + " pkg=" + root.getPackageName() + " ===");
        int[] count = new int[]{0};
        walk(root, 0, count, false);
        Log.i(TAG, "=== DUMP_END[" + label + "] nodes=" + count[0] + " ===");
    }

    private void logCompactSummary(String label) {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) {
            Log.i(TAG, "SUM[" + label + "] t=" + SystemClock.uptimeMillis() + " root=NULL");
            return;
        }
        StringBuilder sb = new StringBuilder();
        collectHandles(root, sb);
        Log.i(TAG, "SUM[" + label + "] t=" + SystemClock.uptimeMillis() + " " + sb.toString());
    }

    private void collectHandles(AccessibilityNodeInfo n, StringBuilder sb) {
        if (n == null) return;
        String rid = n.getViewIdResourceName();
        CharSequence t = n.getText();
        CharSequence d = n.getContentDescription();
        if (rid != null && (rid.contains("clips_author_username")
                || rid.contains("clips_caption")
                || rid.contains("author_info")
                || rid.contains("username")
                || rid.contains("caption"))) {
            sb.append("[").append(rid.replace("com.instagram.android:id/", ""))
              .append(" t=").append(clean(t))
              .append(" d=").append(clean(d)).append("] ");
        }
        for (int i = 0; i < n.getChildCount(); i++) {
            collectHandles(n.getChild(i), sb);
        }
    }

    private void walk(AccessibilityNodeInfo n, int depth, int[] count, boolean onlyText) {
        if (n == null) return;
        count[0]++;
        String rid = n.getViewIdResourceName();
        CharSequence t = n.getText();
        CharSequence d = n.getContentDescription();
        boolean hasText = (t != null && t.length() > 0) || (d != null && d.length() > 0);
        boolean interestingId = rid != null && (rid.contains("clip") || rid.contains("reel")
                || rid.contains("author") || rid.contains("caption") || rid.contains("subtitle")
                || rid.contains("user") || rid.contains("video") || rid.contains("pager")
                || rid.contains("text"));
        if (!onlyText && (hasText || interestingId || n.isScrollable())) {
            Rect r = new Rect();
            n.getBoundsInScreen(r);
            Log.i(TAG, String.format("N d=%02d vis=%b scr=%b cls=%s id=%s b=[%d,%d][%d,%d] t=%s desc=%s",
                    depth, n.isVisibleToUser(), n.isScrollable(),
                    shortCls(n.getClassName()),
                    rid == null ? "" : rid.replace("com.instagram.android:id/", ""),
                    r.left, r.top, r.right, r.bottom,
                    clean(t), clean(d)));
        }
        for (int i = 0; i < n.getChildCount(); i++) {
            walk(n.getChild(i), depth + 1, count, onlyText);
        }
    }

    private String shortCls(CharSequence c) {
        if (c == null) return "";
        String s = c.toString();
        int idx = s.lastIndexOf('.');
        return idx >= 0 ? s.substring(idx + 1) : s;
    }

    private String clean(CharSequence c) {
        if (c == null) return "";
        return "\"" + c.toString().replace("\n", "\\n") + "\"";
    }
}
