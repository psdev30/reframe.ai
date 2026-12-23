package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Pure-Java snapshot of an AccessibilityNodeInfo so tree parsing runs identically on JVM and Android.
 */
public final class NodeView {
    public final String viewId;
    public final String className;
    public final String text;
    public final String contentDesc;
    public final String parentDesc;
    public final boolean visibleToUser;
    public final int left;
    public final int top;
    public final int right;
    public final int bottom;
    public final List<NodeView> children;

    public NodeView(
            String viewId,
            String className,
            String text,
            String contentDesc,
            String parentDesc,
            boolean visibleToUser,
            int left,
            int top,
            int right,
            int bottom,
            List<NodeView> children) {
        this.viewId = viewId == null ? "" : viewId;
        this.className = className == null ? "" : className;
        this.text = text == null ? "" : text;
        this.contentDesc = contentDesc == null ? "" : contentDesc;
        this.parentDesc = parentDesc == null ? "" : parentDesc;
        this.visibleToUser = visibleToUser;
        this.left = left;
        this.top = top;
        this.right = right;
        this.bottom = bottom;
        if (children == null || children.isEmpty()) {
            this.children = Collections.emptyList();
        } else {
            List<NodeView> copy = new ArrayList<NodeView>(children.size());
            for (NodeView child : children) {
                if (child != null) {
                    copy.add(child);
                }
            }
            this.children = copy.isEmpty()
                    ? Collections.<NodeView>emptyList()
                    : Collections.unmodifiableList(copy);
        }
    }
}
