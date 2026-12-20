package ai.reframe.fakereels

import android.app.Activity
import android.graphics.Color
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.os.Bundle
import android.os.SystemClock
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.TextView
import androidx.recyclerview.widget.RecyclerView
import androidx.viewpager2.widget.ViewPager2

class MainActivity : Activity() {
    private val raws = intArrayOf(R.raw.r1, R.raw.r2, R.raw.r3)
    private var mp: MediaPlayer? = null
    private fun play(pos: Int) {
        mp?.release()
        mp = MediaPlayer().apply {
            setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build())
            val afd = resources.openRawResourceFd(raws[pos % 3]); setDataSource(afd.fileDescriptor, afd.startOffset, afd.length); afd.close()
            isLooping = true; prepare(); start()
        }
        Log.i("FAKE", "t=${SystemClock.elapsedRealtime()} kind=play pos=$pos handle=@creator_${pos % 3 + 1}")
    }
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val vp = ViewPager2(this); vp.orientation = ViewPager2.ORIENTATION_VERTICAL; vp.offscreenPageLimit = 1
        vp.adapter = object : RecyclerView.Adapter<RecyclerView.ViewHolder>() {
            override fun getItemCount() = 1000
            override fun onCreateViewHolder(p: ViewGroup, t: Int): RecyclerView.ViewHolder {
                val f = FrameLayout(p.context).apply { layoutParams = ViewGroup.LayoutParams(-1, -1); setBackgroundColor(Color.DKGRAY) }
                f.addView(TextView(p.context).apply { id = 1; setTextColor(Color.WHITE); textSize = 20f; contentDescription = null }, FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM).apply { bottomMargin = 220; leftMargin = 24 })
                f.addView(TextView(p.context).apply { id = 2; setTextColor(Color.WHITE); textSize = 14f }, FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM).apply { bottomMargin = 120; leftMargin = 24 })
                return object : RecyclerView.ViewHolder(f) {}
            }
            override fun onBindViewHolder(h: RecyclerView.ViewHolder, pos: Int) {
                val f = h.itemView as FrameLayout; val n = pos % 3 + 1
                (f.findViewById<TextView>(1)).text = "@creator_$n"; (f.findViewById<TextView>(2)).text = "caption for reel $n #ad #sponsored sample"
            }
        }
        vp.registerOnPageChangeCallback(object : ViewPager2.OnPageChangeCallback() {
            override fun onPageSelected(position: Int) { play(position) }
            override fun onPageScrollStateChanged(s: Int) { Log.i("FAKE", "t=${SystemClock.elapsedRealtime()} kind=scrollstate s=$s") }
        })
        setContentView(vp)
    }
    override fun onDestroy() { mp?.release(); super.onDestroy() }
}
