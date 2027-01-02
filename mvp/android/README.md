# Reframe — Thin Android MVP (Subthread #7)

CLI-only debug APK (`com.reframe.app`, `minSdk=26`, `targetSdk=35`) pairing a passive `AccessibilityService` (`isAccessibilityTool="false"`) and `TYPE_ACCESSIBILITY_OVERLAY` UI with the pure-Java `com.reframe.app.core` claim-first engine and local Stage 2 bridge server.

Only `android.permission.INTERNET` is requested — no `SYSTEM_ALERT_WINDOW`, no audio capture, and no screenshot permissions.

## Quick start on an emulator

```bash
bash mvp/android/run_emulator.sh
```

Builds and installs Reframe on the `reframe_ig_test` emulator (pass another name to override), turns it on, and runs the lookup server. It starts with made-up samples, which are free. For real lookups, load the keys and add `--sandbox` or `--live`, which costs money ([what they do](../server/README.md#sample-sandbox-or-live)). In sandbox mode, when a cap is reached, only the Terminal window says so. Setup commands for a Mac are in [`AGENTS.md`](../../AGENTS.md).

If the installed Reframe was signed with another key, the script stops and says how to share the key. It uninstalls Reframe, which deletes its settings, only if you pass `--delete-app`, and only from the emulator you named.

## 1. Build APK

Requires JDK 21, `zip`, and Android SDK (`platforms;android-35` + `build-tools;35.0.0`):

```bash
bash mvp/android/build.sh
```

Output: `mvp/android/build/reframe-mvp-debug.apk` (aligned and debug-signed). Override `ANDROID_HOME` if your SDK is not under `/opt/android-sdk`. It is signed with `~/.reframe-debug.keystore` if that exists, else with a key made in `mvp/android/build/`.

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

For each Reel you stay on, the post caption and the closed captions so far go to your server, which asks an AI model whether there is a claim. The server does not store or log them. Nothing is sent for Instagram's own ads, approved news outlets or Reels without words, unless you tap.

## 5. What the server does

The server decides whether a Reel makes a claim worth looking up, and then looks it up. While it cannot be reached, Reframe stays silent unless you tap the edge mark, and a tap says that the lookup failed.

`STAGE1` in the log shows why each check ended as it did and how long it took, never caption text. `why` is the server's reason in fixed words. `silent_banter` means no claim, `silent_model_error` means the check failed, with the kind of failure in `error`.

Older versions ran a model on the phone. If one is still there, this deletes the unused file (2.4 GB):

```bash
adb shell rm -f /sdcard/Android/data/com.reframe.app/files/gemma-4-E2B-it.litertlm
```

### Testing without an Instagram login

`test_reels/` is a small stand-in for emulators. It shows four made-up Reels, with the screen structure recorded from real ones. It borrows Instagram's package name because Reframe reads no other app, so it cannot be installed beside Instagram. Never put it on a real phone or share it. Swipe up for the next Reel.

```bash
bash mvp/android/test_reels/build.sh      # after build.sh
adb install mvp/android/build/test_reels/test-reels.apk
adb shell am start -n com.instagram.android/.TestReelsActivity --ei reel 2   # which Reel to start with, from 0
```

With `python3 mvp/server/app.py --mode mock`, Reel 2 shows a claim note and Reel 3 a claim note with a strong tie. This also runs in a cloud session without hardware acceleration, in about five minutes. Use an `aosp_atd` image, set `ANDROID_I_WANT_MY_TCG=yes`, start the emulator with `-accel off -no-window`, and turn drawing on with `adb root` and `adb shell setprop debug.hwui.drawing_enabled 1`.

## 6. Debug Broadcast Commands

Preview overlays directly (works inside the Reframe app or over Instagram once the Accessibility Service is enabled):

```bash
# Made-up findings, to see how the badge looks and moves: claim | tie | both | gray | several | checking
adb shell am broadcast -p com.reframe.app -a com.reframe.app.INJECT_VERDICT --es preset both

# Older presets: l3 | l2 | l1 | l0 | clear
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
