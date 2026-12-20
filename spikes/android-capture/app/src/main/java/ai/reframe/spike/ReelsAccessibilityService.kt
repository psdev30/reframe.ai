package ai.reframe.spike

import android.accessibilityservice.AccessibilityService
import android.graphics.Rect
import android.os.SystemClock
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

class ReelsAccessibilityService : AccessibilityService() {
    data class N(val id: String, val text: String, val r: Rect, val visible: Boolean)

    override fun onAccessibilityEvent(e: AccessibilityEvent) {
        val t0 = SystemClock.elapsedRealtime()
        val root = rootInActiveWindow ?: return
        val all = ArrayList<N>()
        walk(root, all)
        val screen = resources.displayMetrics.let { Rect(0, 0, it.widthPixels, it.heightPixels) }
        fun area(n: N): Long { val i = Rect(n.r); return if (i.intersect(screen)) i.width().toLong() * i.height() else 0L }
        val handles = all.filter { it.text.startsWith("@") || it.id.contains("author") || it.id.contains("username") }
        val best = handles.maxByOrNull { area(it) }
        val handle = best?.text
        val prefetched = handles.filter { it !== best }.map { it.text + ":" + area(it) }
        val cap = all.filter { it.id.contains("caption") || it.text.contains("#") }.maxByOrNull { area(it) }?.text ?: ""
        if (handle != null && handle != Bus.handle) {
            Bus.log("reel_change", "from" to Bus.handle, "to" to handle, "ev" to AccessibilityEvent.eventTypeToString(e.eventType),
                "readMs" to (SystemClock.elapsedRealtime() - t0), "nodes" to all.size, "bestArea" to area(best!!), "others" to prefetched)
            Bus.handle = handle; Bus.caption = cap; Bus.transcript = ""; Bus.resetAsr = true
            Bus.onChange?.invoke()
        } else if (cap != Bus.caption) { Bus.caption = cap; Bus.onChange?.invoke() }
    }

    private fun walk(n: AccessibilityNodeInfo, out: MutableList<N>) {
        val txt = (n.text ?: n.contentDescription)?.toString()
        if (!txt.isNullOrBlank()) { val r = Rect(); n.getBoundsInScreen(r); out += N(n.viewIdResourceName ?: "", txt, r, n.isVisibleToUser) }
        for (i in 0 until n.childCount) n.getChild(i)?.let { walk(it, out) }
    }
    override fun onInterrupt() {}
}
