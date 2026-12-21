# Reframe — Thin Android MVP (Subthread #7)

CLI-only debug APK (`com.reframe.app`, `minSdk=26`, `targetSdk=35`) pairing a passive `AccessibilityService` (`isAccessibilityTool="false"`) and `TYPE_ACCESSIBILITY_OVERLAY` UI with the pure-Java `com.reframe.app.core` claim-first engine and local Stage 2 bridge server.

Only `android.permission.INTERNET` is requested — no `SYSTEM_ALERT_WINDOW`, no audio capture, and no screenshot permissions.

## 1. Build APK

Requires JDK 11+ (tested with OpenJDK 21), `zip`, and Android SDK (`platforms;android-35` + `build-tools;35.0.0`):

```bash
bash mvp/android/build.sh
```

Output: `mvp/android/build/reframe-mvp-debug.apk` (aligned and debug-signed). Override `ANDROID_HOME` if your SDK is not under `/opt/android-sdk`.

## 2. Install & Connect to the Local Stage 2 Server

```bash
adb install -r mvp/android/build/reframe-mvp-debug.apk
```

- **Physical phone over USB:**
  ```bash
  adb reverse tcp:8765 tcp:8765
  ```
  Keep the server URL in the app set to `http://127.0.0.1:8765` (tap **USB 127.0.0.1** → **Save & Ping Server**).
- **Android Emulator:**
  Tap **Emulator 10.0.2.2** (`http://10.0.2.2:8765`) → **Save & Ping Server**.

> **Network security note:** `res/xml/network_security_config.xml` permits cleartext HTTP for dev sideloading against a local/LAN server. Production Google Play builds must restrict traffic to HTTPS.

## 3. Enable Accessibility Service (Android 13–16 Restricted Settings)

Open **Reframe** → **Open Accessibility Settings** → enable **Reframe**.

- Installing via `adb install -r` skips Android 13–16's Restricted Settings block.
- If sideloaded via a browser or file manager, open **App Info** → **⋮** → **Allow restricted settings** first, then return to Accessibility Settings to toggle Reframe on.

## 4. Instagram Closed Captions Onboarding

Inside Instagram:

`Instagram → Settings → Accessibility → Captions → Turn on closed captions`

Native IG closed captions cover roughly **~65%–74% of spoken English organic Reels** at zero audio cost. Reels without native captions stay silent unless the line-1 caption/Ad label contains a disclosure or you tap the passive right-edge mark.

By default, raw caption text stays on-device; the optional **Dev: Use local server Groq Stage 1** switch is **OFF** by default.

## 5. Debug Broadcast Commands

Preview overlays directly (works inside the Reframe app or over Instagram once the Accessibility Service is enabled):

```bash
# Built-in presets: l3 | l2 | l1 | l0 | clear
adb shell am broadcast -p com.reframe.app -a com.reframe.app.INJECT_VERDICT --es preset l3
adb shell am broadcast -p com.reframe.app -a com.reframe.app.INJECT_VERDICT --es preset l2
adb shell am broadcast -p com.reframe.app -a com.reframe.app.INJECT_VERDICT --es preset l1
adb shell am broadcast -p com.reframe.app -a com.reframe.app.INJECT_VERDICT --es preset l0
adb shell am broadcast -p com.reframe.app -a com.reframe.app.INJECT_VERDICT --es preset clear

# Custom verdict payload
adb shell am broadcast -p com.reframe.app -a com.reframe.app.INJECT_VERDICT \
  --ei level 2 \
  --es handle examplecreator \
  --es badge "Pharma payments" \
  --es takeaway "Received \$18,400 in consulting fees from Novo Nordisk (CMS Open Payments, 2025)." \
  --es url "https://openpaymentsdata.cms.gov/"
```

Dump controller debug summary (active handle, state, dwell ms, chunk count — never raw CC text):

```bash
adb shell am broadcast -p com.reframe.app -a com.reframe.app.DUMP_STATE
adb logcat -d -s ReframeMVP:I
```
