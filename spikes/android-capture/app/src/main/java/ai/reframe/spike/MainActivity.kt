package ai.reframe.spike

import android.app.Activity
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout

class MainActivity : Activity() {
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val l = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        l.addView(Button(this).apply { text = "Start capture"; setOnClickListener {
            startActivityForResult(getSystemService(MediaProjectionManager::class.java).createScreenCaptureIntent(), 1) } })
        setContentView(l)
        if (intent.getBooleanExtra("auto", false)) l.getChildAt(0).performClick()
    }
    override fun onActivityResult(rc: Int, code: Int, data: Intent?) {
        if (rc == 1 && code == RESULT_OK) startForegroundService(Intent(this, CaptureService::class.java).putExtra("code", code).putExtra("data", data))
        else Bus.log("projection_denied", "code" to code)
    }
}
