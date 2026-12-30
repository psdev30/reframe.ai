#!/usr/bin/env bash
# Builds the engine: the Android app's own core and server code, plus a small main program.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANDROID_SRC="$SCRIPT_DIR/../android/src/com/reframe/app"
CLASSES="$SCRIPT_DIR/build/classes"
# shellcheck source=java.sh
source "$SCRIPT_DIR/java.sh"
JAVAC="${JAVA_HOME:+$JAVA_HOME/bin/}javac"

rm -rf "$CLASSES" && mkdir -p "$CLASSES"
"$JAVAC" -encoding UTF-8 -Xlint:all,-options -d "$CLASSES" \
    "$ANDROID_SRC"/core/*.java "$ANDROID_SRC/PipelineClient.java" "$ANDROID_SRC/ServerClaimModel.java" \
    "$SCRIPT_DIR/engine/src/com/reframe/mac/EngineMain.java"
