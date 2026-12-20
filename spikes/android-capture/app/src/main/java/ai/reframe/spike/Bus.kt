package ai.reframe.spike

import android.os.SystemClock
import android.util.Log

object Bus {
    @Volatile var handle: String = "-"
    @Volatile var caption: String = ""
    @Volatile var resetAsr = false
    @Volatile var transcript: String = ""
    @Volatile var onChange: (() -> Unit)? = null
    fun log(kind: String, vararg kv: Pair<String, Any?>) {
        val t = SystemClock.elapsedRealtime()
        Log.i("REFRAME", "t=$t kind=$kind " + kv.joinToString(" ") { "${it.first}=${it.second}" })
    }
}
