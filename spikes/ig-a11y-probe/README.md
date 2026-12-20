# Instagram Reels Accessibility Probe (Throwaway Spike)

Minimal 1-service Android APK (`com.reframe.probe/.ProbeService`) used on 2026-12-20 against real Instagram Reels on an `android-35` (`google_apis_playstore;arm64-v8a`) emulator to verify what Android's `AccessibilityService` can read and how it behaves across fast swipes.

See [`docs/context.md`](../../docs/context.md) for the recorded findings.

## Build & Run (CLI-only, no Gradle/Android Studio required)
Requires JDK 17+ and Android SDK `platforms;android-35` + `build-tools;35.0.0` + `platform-tools`:
1. `aapt2 compile` + `aapt2 link` resources & manifest against `android.jar`
2. `javac --release 11` + `d8` to produce `classes.dex`
3. Add `classes.dex` to APK, `zipalign`, sign with `apksigner`, `adb install -r`
4. Enable via:
   ```bash
   adb shell settings put secure enabled_accessibility_services com.reframe.probe/com.reframe.probe.ProbeService
   adb shell settings put secure accessibility_enabled 1
   ```
5. Trigger a live tree dump while a Reel plays:
   ```bash
   adb shell am broadcast -a com.reframe.probe.DUMP --es label reel_live
   adb logcat -d -s ReframeProbe:I
   ```
