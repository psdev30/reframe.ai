#!/usr/bin/env bash
# Builds the engine: the Android app's own core, model and server code, plus a small main program.
set -euo pipefail

# The sha256sum that comes with macOS has different options, so use shasum there.
[[ "$(uname)" != Darwin ]] || sha256sum() { shasum -a 256 "$@"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANDROID_SRC="$SCRIPT_DIR/../android/src/com/reframe/app"
LIBS="$SCRIPT_DIR/build/libs"
CLASSES="$SCRIPT_DIR/build/classes"
# shellcheck source=java.sh
source "$SCRIPT_DIR/java.sh"
JAVAC="${JAVA_HOME:+$JAVA_HOME/bin/}javac"

# The same versions as mvp/android/build.sh, with the desktop build of LiteRT-LM.
GOOGLE="https://dl.google.com/dl/android/maven2"
CENTRAL="https://repo.maven.apache.org/maven2"
mkdir -p "$LIBS"
fetch() {
    local out="$LIBS/${2##*/}"
    if ! echo "$1  $out" | sha256sum -c --status 2>/dev/null; then
        curl -fsSL --retry 3 -o "$out" "$2"
        echo "$1  $out" | sha256sum -c --status || { echo "ERROR: checksum mismatch for $out" >&2; exit 1; }
    fi
}
fetch e0ec77de3a2c570af13045d0d514ecea5f5d22463647b1c52584934e16687bbe "$GOOGLE/com/google/ai/edge/litertlm/litertlm-jvm/0.19.1/litertlm-jvm-0.19.1.jar"
fetch 2cbd119bf1961c28788310963dc80ba65f58cdeec1dd139c8bdb1240faa2c36f "$CENTRAL/com/google/code/gson/gson/2.14.0/gson-2.14.0.jar"
fetch ccb14ff83fabcb11458b798dbc9824748ccdffeec79c9aba789e6ed1cda86b1c "$CENTRAL/org/jetbrains/kotlin/kotlin-stdlib/2.4.0/kotlin-stdlib-2.4.0.jar"
fetch f0d8e8908624eb4478bb131e9f887366680d2e239741195e548fa5c906963b90 "$CENTRAL/org/jetbrains/kotlin/kotlin-reflect/2.4.0/kotlin-reflect-2.4.0.jar"
fetch d1d75aa01dffbb4d1c520e67e4c4e7f5f6174718e7cb4632412503f2f0e604fa "$CENTRAL/org/jetbrains/kotlinx/kotlinx-coroutines-core-jvm/1.11.0/kotlinx-coroutines-core-jvm-1.11.0.jar"

rm -rf "$CLASSES" && mkdir -p "$CLASSES"
"$JAVAC" -encoding UTF-8 -Xlint:all,-options -cp "$LIBS/*" -d "$CLASSES" \
    "$ANDROID_SRC"/core/*.java "$ANDROID_SRC/LiteRtModel.java" "$ANDROID_SRC/PipelineClient.java" \
    "$SCRIPT_DIR/engine/src/com/reframe/mac/EngineMain.java"
