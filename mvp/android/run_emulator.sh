#!/usr/bin/env bash
# Starts the Android emulator, installs Reframe, turns it on, and runs the lookup server.
# Usage: run_emulator.sh [--sample | --sandbox | --live] [--delete-app] [AVD_NAME]     (default: reframe_ig_test)
#   --sample    made-up findings, free. The default
#   --sandbox   real lookups with free models. Uses Exa credit
#   --live      real lookups with the best models. COSTS MONEY
# It never uninstalls Reframe, which would delete its settings, unless given that option.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../server/mode.sh
source "$SCRIPT_DIR/../server/mode.sh"
AVD=""
MAY_UNINSTALL=false
for arg in "$@"; do
    if [[ "$arg" == --delete-app ]]; then
        MAY_UNINSTALL=true
    elif mode_option "$arg"; then
        :
    elif [[ "$arg" == -* || -n "$AVD" ]]; then
        echo "Usage: run_emulator.sh [--sample | --sandbox | --live] [--delete-app] [AVD_NAME]" >&2
        exit 2
    else
        AVD="$arg"
    fi
done
AVD="${AVD:-reframe_ig_test}"
APK="$SCRIPT_DIR/build/reframe-mvp-debug.apk"
SERVICE="com.reframe.app/com.reframe.app.ReframeAccessibilityService"

if [[ -z "${ANDROID_HOME:-}" ]]; then
    for dir in "$HOME/Library/Android/sdk" "$HOME/Android/Sdk" /opt/android-sdk; do
        [[ -d "$dir" ]] && ANDROID_HOME="$dir" && break
    done
fi
export ANDROID_HOME="${ANDROID_HOME:?Android SDK not found. Set ANDROID_HOME to its folder.}"
ADB="$ANDROID_HOME/platform-tools/adb"
EMULATOR="$ANDROID_HOME/emulator/emulator"
adb_emu() { "$ADB" -e "$@"; }

bash "$SCRIPT_DIR/../server/check_packages.sh"
CHOSEN_MODE="$(asked_mode)"
no_other_mode "$CHOSEN_MODE"

bash "$SCRIPT_DIR/build.sh"

if ! adb_emu get-state >/dev/null 2>&1; then
    if ! "$EMULATOR" -list-avds | grep -qx "$AVD"; then
        echo "No emulator called '$AVD'. Pass one of these names instead:" >&2
        "$EMULATOR" -list-avds >&2
        exit 1
    fi
    echo "Starting $AVD..."
    nohup "$EMULATOR" -avd "$AVD" -no-snapshot-load > "$SCRIPT_DIR/build/emulator.log" 2>&1 &
fi
for ((i = 0; i < 150; i++)); do
    [[ "$(adb_emu shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == 1 ]] && break
    sleep 2
done
if ((i == 150)); then
    echo "The emulator did not start within 5 minutes. See $SCRIPT_DIR/build/emulator.log" >&2
    exit 1
fi

if ! install_output="$(adb_emu install -r "$APK" 2>&1)"; then
    if [[ "$install_output" != *UPDATE_INCOMPATIBLE* ]]; then
        echo "$install_output" >&2
        exit 1
    fi
    if [[ "$MAY_UNINSTALL" != true ]]; then
        cat >&2 <<'EXPLANATION'

Stopped: the Reframe on this emulator was signed with a different key, so Android will not update it.
Nothing on the emulator was changed.

To update it, go to the checkout that installed it and copy its key once:

    cp -i mvp/android/build/debug.keystore ~/.reframe-debug.keystore

Every checkout signs with that copy from then on. Then run this script again here.

If that key is gone, the only way is to uninstall Reframe, which also deletes its settings:

    bash mvp/android/run_emulator.sh --delete-app [AVD_NAME]
EXPLANATION
        exit 1
    fi
    # adb talks to whichever emulator is running, which may not be the one that was named.
    running="$(adb_emu emu avd name 2>/dev/null | sed -n 1p | tr -d '\r')" || running=""
    if [[ "$running" != "$AVD" ]]; then
        echo "Stopped: the running emulator is '${running:-unknown}', not '$AVD'. Reframe was not uninstalled." >&2
        exit 1
    fi
    echo "Uninstalling Reframe from $AVD, as asked."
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

MODE="$(server_mode "$CHOSEN_MODE")"
echo
echo "Reframe is installed and on. Open Instagram in the emulator. Keep this window open, because"
echo "Reframe cannot spot claims without this server. Press Ctrl+C to stop it."
echo
SAMPLES=()
[[ "$MODE" != mock ]] || SAMPLES=(--sample-everyone)
exec python3 "$SCRIPT_DIR/../server/app.py" --mode "$MODE" ${SAMPLES[@]+"${SAMPLES[@]}"}
