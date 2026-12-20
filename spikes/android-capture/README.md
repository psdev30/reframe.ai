# REFR-4 spike: Android capture of Instagram Reels (throwaway)

- `app/` – spike app: AccessibilityService (handle/caption, Reel boundary), MediaProjection AudioPlaybackCapture + Vosk streaming ASR, TYPE_APPLICATION_OVERLAY bubble.
- `fakereels/` – stand-in for Instagram (ViewPager2 vertical pager, MediaPlayer USAGE_MEDIA, TTS speech clips). NOT Instagram.
- `scripts/` – emulator drivers + `analyze.py` (ground truth from FAKE logcat vs REFRAME logcat).
- `analysis/` – raw logs and the Instagram 459.1.0.56.68 `aapt2` manifest dump.

Build: `gradle :app:assembleDebug :fakereels:assembleDebug` (ANDROID_HOME in local.properties). Vosk model `vosk-model-small-en-us-0.15` must be copied to the app's `files/model`.
Full findings: ~/.capy/artifacts/captain-captain/reports/REFR-4.md
