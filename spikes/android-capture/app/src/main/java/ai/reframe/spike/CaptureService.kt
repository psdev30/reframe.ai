package ai.reframe.spike

import android.app.*
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.media.*
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.IBinder
import android.os.SystemClock
import android.view.Gravity
import android.view.WindowManager
import android.widget.TextView
import org.vosk.Model
import org.vosk.Recognizer
import org.json.JSONObject
import java.io.File
import kotlin.concurrent.thread

class CaptureService : Service() {
    private var projection: MediaProjection? = null
    @Volatile private var running = false
    private var overlay: TextView? = null

    override fun onBind(i: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel("cap", "capture", NotificationManager.IMPORTANCE_LOW))
        startForeground(1, Notification.Builder(this, "cap").setContentTitle("Reframe capturing").setSmallIcon(android.R.drawable.ic_btn_speak_now).build(),
            android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
        val code = intent!!.getIntExtra("code", 0)
        val data = intent.getParcelableExtra<Intent>("data")!!
        projection = (getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager).getMediaProjection(code, data)
        projection!!.registerCallback(object : MediaProjection.Callback() { override fun onStop() { Bus.log("projection_stopped") } }, null)
        showOverlay()
        Bus.onChange = { overlay?.post { render() } }
        running = true
        thread { runAsr() }
        return START_NOT_STICKY
    }

    private fun showOverlay() {
        val tv = TextView(this).apply { setBackgroundColor(0xCC000000.toInt()); setTextColor(0xFFFFFFFF.toInt()); textSize = 13f; setPadding(16, 12, 16, 12); text = "Reframe: waiting" }
        val lp = WindowManager.LayoutParams(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE, PixelFormat.TRANSLUCENT)
        lp.gravity = Gravity.TOP
        getSystemService(WindowManager::class.java).addView(tv, lp)
        overlay = tv
    }
    private fun render() { overlay?.text = "${Bus.handle}\n${Bus.caption.take(80)}\n\u201C${Bus.transcript.takeLast(160)}\u201D" }

    private fun runAsr() {
        val modelDir = File(filesDir, "model")
        val model = Model(modelDir.absolutePath)
        val rate = 16000
        val rec = Recognizer(model, rate.toFloat())
        rec.setPartialWords(true)
        val cfg = AudioPlaybackCaptureConfiguration.Builder(projection!!)
            .addMatchingUsage(AudioAttributes.USAGE_MEDIA).addMatchingUsage(AudioAttributes.USAGE_GAME).addMatchingUsage(AudioAttributes.USAGE_UNKNOWN).build()
        val fmt = AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(rate).setChannelMask(AudioFormat.CHANNEL_IN_MONO).build()
        val ar = AudioRecord.Builder().setAudioPlaybackCaptureConfig(cfg).setAudioFormat(fmt).setBufferSizeInBytes(rate * 2).build()
        ar.startRecording()
        Bus.log("audio_started", "state" to ar.recordingState)
        val buf = ShortArray(rate / 10)
        val bytes = ByteArray(buf.size * 2)
        var lastPartial = ""
        var totalSamples = 0L; var nonSilent = 0L; var loudChunkLogged = false
        while (running) {
            val n = ar.read(buf, 0, buf.size)
            if (n <= 0) { Thread.sleep(10); continue }
            var peak = 0
            for (i in 0 until n) { val v = Math.abs(buf[i].toInt()); if (v > peak) peak = v; bytes[2*i] = (buf[i].toInt() and 0xff).toByte(); bytes[2*i+1] = (buf[i].toInt() shr 8).toByte() }
            totalSamples += n; if (peak > 300) nonSilent += n
            if (peak > 300 && !loudChunkLogged) { loudChunkLogged = true; Bus.log("audio_first_nonsilent", "peak" to peak) }
            if (Bus.resetAsr) { Bus.resetAsr = false; rec.reset(); lastPartial = "" }
            if (rec.acceptWaveForm(bytes, n * 2)) {
                val txt = JSONObject(rec.result).optString("text")
                if (txt.isNotBlank()) { Bus.log("final", "handle" to Bus.handle, "text" to txt); Bus.transcript += " " + txt; Bus.onChange?.invoke(); lastPartial = "" }
            } else {
                val p = JSONObject(rec.partialResult).optString("partial")
                if (p.isNotBlank() && p != lastPartial) { lastPartial = p; Bus.log("partial", "handle" to Bus.handle, "text" to p, "peak" to peak); overlay?.post { overlay?.text = "${Bus.handle}\n${Bus.caption.take(80)}\n\u201C${(Bus.transcript + " " + p).takeLast(160)}\u201D" } }
            }
        }
        ar.stop(); ar.release(); Bus.log("audio_stopped", "total" to totalSamples, "nonSilent" to nonSilent)
    }

    override fun onDestroy() { running = false; overlay?.let { getSystemService(WindowManager::class.java).removeView(it) }; projection?.stop(); super.onDestroy() }
}
