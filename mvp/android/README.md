# Reframe — Thin Android MVP (Subthread #7)

CLI-only debug APK (`com.reframe.app`, `minSdk=26`, `targetSdk=35`) pairing a passive `AccessibilityService` (`isAccessibilityTool="false"`) and `TYPE_ACCESSIBILITY_OVERLAY` UI with the pure-Java `com.reframe.app.core` claim-first engine and local Stage 2 bridge server.

Only `android.permission.INTERNET` is requested — no `SYSTEM_ALERT_WINDOW`, no audio capture, and no screenshot permissions.

## Quick start on an emulator

```bash
bash mvp/android/run_emulator.sh
```

Builds and installs Reframe on the `reframe_ig_test` emulator (pass another name to override), turns it on, and runs the lookup server. Load the API keys first for full lookups. Setup commands for a Mac are in [`AGENTS.md`](../../AGENTS.md). The emulator's simulated GPU loads the model but fails on every question, so on emulators only, Reframe uses the CPU. Phones use the GPU, with no CPU fallback.

If the installed Reframe was signed with another key, the script stops and says how to share the key. It uninstalls Reframe, which deletes the model, only if you pass `--delete-app-and-model`, and only from the emulator you named.

## 1. Build APK

Requires JDK 21, `curl`, `zip`, and Android SDK (`platforms;android-35` + `build-tools;35.0.0`):

```bash
bash mvp/android/build.sh
```

Output: `mvp/android/build/reframe-mvp-debug.apk` (aligned and debug-signed). Override `ANDROID_HOME` if your SDK is not under `/opt/android-sdk`. The first build downloads the on-device model runtime (LiteRT-LM), pinned by checksum. It is signed with `~/.reframe-debug.keystore` if that exists, else with a key made in `mvp/android/build/`.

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

The model decides on the phone whether to look a Reel up. Only then are the post caption and the closed captions so far sent to your lookup server. The optional **Dev: Use local server Groq Stage 1** switch is **OFF** by default.

## 5. Install the Claim Detection Model

Open **Reframe** → **Claim Detection Model** → **Download model (2.4 GB)**. It downloads once, over Wi-Fi only, and is checked before use. It needs 6 GB of memory and about 3.5 GB of free storage.

The model (Gemma 4 E2B, Apache-2.0) runs only on the phone. It loads when you open Instagram and is unloaded two minutes after you leave. There is no keyword fallback: until the model is loaded, or if it cannot run, Reframe stays silent unless you tap the edge mark.

To see which one is active, run `DUMP_STATE` below and look for `stage1=`: `litert_gpu` or `litert_cpu` is the model, `no_model` means it is not loaded. `MODEL_LOADED` in the log shows how long loading took. `STAGE1` shows why each check ended as it did and how long it took, never caption text: `silent_banter` means no claim, while `silent_model_error` and `silent_bad_answer` mean the model failed.

`bench_phone_model.sh MODEL.litertlm` scores the same code and model file on the test Reels on a computer.

### Testing without an Instagram login

`test_reels/` is a small stand-in for emulators. It shows two made-up Reels, a joke and a claim, with the screen structure recorded from real ones. It borrows Instagram's package name because Reframe reads no other app, so it cannot be installed beside Instagram. Never put it on a real phone or share it. Swipe up for the next Reel.

```bash
bash mvp/android/test_reels/build.sh      # after build.sh
adb install mvp/android/build/test_reels/test-reels.apk
adb shell am start -n com.instagram.android/.TestReelsActivity
```

## 6. Debug Broadcast Commands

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
