#!/usr/bin/env bash
# Starts the Android emulator, installs Reframe, turns it on, and runs the lookup server.
# Usage: run_emulator.sh [AVD_NAME]     (default: reframe_ig_test)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AVD="${1:-reframe_ig_test}"
APK="$SCRIPT_DIR/build/reframe-mvp-debug.apk"
SERVICE="com.reframe.app/com.reframe.app.ReframeAccessibilityService"
MIN_MEMORY_KB=5400000
MIN_FREE_KB=3600000

if [[ -z "${ANDROID_HOME:-}" ]]; then
    for dir in "$HOME/Library/Android/sdk" "$HOME/Android/Sdk" /opt/android-sdk; do
        [[ -d "$dir" ]] && ANDROID_HOME="$dir" && break
    done
fi
export ANDROID_HOME="${ANDROID_HOME:?Android SDK not found. Set ANDROID_HOME to its folder.}"
ADB="$ANDROID_HOME/platform-tools/adb"
EMULATOR="$ANDROID_HOME/emulator/emulator"
adb_emu() { "$ADB" -e "$@"; }

# Always build: the first build downloads the model runtime, later ones reuse it.
bash "$SCRIPT_DIR/build.sh"

if ! adb_emu get-state >/dev/null 2>&1; then
    if ! "$EMULATOR" -list-avds | grep -qx "$AVD"; then
        echo "No emulator called '$AVD'. Pass one of these names instead:" >&2
        "$EMULATOR" -list-avds >&2
        exit 1
    fi
    echo "Starting $AVD..."
    # The model needs more memory than an emulator gets by default.
    nohup "$EMULATOR" -avd "$AVD" -memory 8192 -no-snapshot-load > "$SCRIPT_DIR/build/emulator.log" 2>&1 &
fi
for ((i = 0; i < 150; i++)); do
    [[ "$(adb_emu shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == 1 ]] && break
    sleep 2
done
if ((i == 150)); then
    echo "The emulator did not start within 5 minutes. See $SCRIPT_DIR/build/emulator.log" >&2
    exit 1
fi

memory_kb="$(adb_emu shell cat /proc/meminfo | awk '/MemTotal/ {print $2}')"
if ((memory_kb < MIN_MEMORY_KB)); then
    echo "This emulator has too little memory for the model. Close it, then run this script again." >&2
    exit 1
fi
free_kb="$(adb_emu shell df -k /data | awk 'NR == 2 {print $4}')"
if ((free_kb < MIN_FREE_KB)); then
    echo "WARNING: only $((free_kb / 1024)) MB free in the emulator; the model download needs about 3500 MB."
    echo "Raise its internal storage in Android Studio > Device Manager > Edit."
fi

if ! install_output="$(adb_emu install -r "$APK" 2>&1)"; then
    if [[ "$install_output" != *UPDATE_INCOMPATIBLE* ]]; then
        echo "$install_output" >&2
        exit 1
    fi
    echo "Replacing an older Reframe that was signed with a different debug key."
    adb_emu uninstall com.reframe.app
    adb_emu install "$APK"
fi

# Turn Reframe on without switching other accessibility services off.
enabled="$(adb_emu shell settings get secure enabled_accessibility_services | tr -d '\r')"
case ":$enabled:" in
    *":$SERVICE:"*) ;;
    ::|:null:) adb_emu shell settings put secure enabled_accessibility_services "$SERVICE" ;;
    *) adb_emu shell settings put secure enabled_accessibility_services "$enabled:$SERVICE" ;;
esac
adb_emu shell settings put secure accessibility_enabled 1
adb_emu reverse tcp:8765 tcp:8765
adb_emu shell am start -n com.reframe.app/.MainActivity >/dev/null

MODE=offline
if [[ -n "${EXA_API_KEY:-}" && -n "${GEMINI_API_KEY:-}${GROQ_API_KEY:-}" ]]; then
    MODE=live
else
    echo "EXA_API_KEY and a model key (GEMINI_API_KEY or GROQ_API_KEY) are not both set: lookups use public registries only, so fewer Reels get a badge."
fi
echo
echo "Reframe is installed and on. In the emulator, tap 'Download model', wait for 'Installed',"
echo "then open Instagram. Keep this window open; press Ctrl+C to stop the lookup server."
echo
exec python3 "$SCRIPT_DIR/../server/app.py" --mode "$MODE"
