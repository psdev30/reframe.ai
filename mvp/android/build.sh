#!/usr/bin/env bash
set -euo pipefail

# The sha256sum that comes with macOS has different options, so use shasum there.
[[ "$(uname)" != Darwin ]] || sha256sum() { shasum -a 256 "$@"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANDROID_HOME="${ANDROID_HOME:-/opt/android-sdk}"
BUILD_TOOLS="$ANDROID_HOME/build-tools/35.0.0"
ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar"

if [[ ! -f "$ANDROID_JAR" ]]; then
    echo "ERROR: Missing android.jar at $ANDROID_JAR" >&2
    exit 1
fi
if [[ ! -x "$BUILD_TOOLS/aapt2" || ! -x "$BUILD_TOOLS/d8" || ! -x "$BUILD_TOOLS/zipalign" || ! -x "$BUILD_TOOLS/apksigner" ]]; then
    echo "ERROR: Missing Android build-tools 35.0.0 under $BUILD_TOOLS" >&2
    exit 1
fi

BUILD_DIR="$SCRIPT_DIR/build"
rm -rf "$BUILD_DIR/gen" "$BUILD_DIR/classes" "$BUILD_DIR/dex" \
       "$BUILD_DIR/res.zip" "$BUILD_DIR/unaligned.apk" "$BUILD_DIR/aligned.apk" \
       "$BUILD_DIR/reframe-mvp-debug.apk" "$BUILD_DIR/reframe-mvp-debug.apk.idsig"
mkdir -p "$BUILD_DIR/gen" "$BUILD_DIR/classes" "$BUILD_DIR/dex"

# 0. Fetch the on-device model runtime (LiteRT-LM and what it needs), pinned by checksum.
# LiteRT-LM 0.20+ is compiled for Java 25; 0.19.1 is the newest that builds with Java 21.
LIB_DIR="$BUILD_DIR/libs"
GOOGLE="https://dl.google.com/dl/android/maven2"
CENTRAL="https://repo.maven.apache.org/maven2"
mkdir -p "$LIB_DIR"
fetch() {
    local out="$LIB_DIR/${2##*/}"
    if ! echo "$1  $out" | sha256sum -c --status - 2>/dev/null; then
        curl -fsSL --retry 3 -o "$out" "$2"
        echo "$1  $out" | sha256sum -c --status - || { echo "ERROR: checksum mismatch for $out" >&2; exit 1; }
    fi
}
fetch 341f66349ac962e0b6733b8da419b045a4834fca2f7db0bd13e049ce1cfcca72 "$GOOGLE/com/google/ai/edge/litertlm/litertlm-android/0.19.1/litertlm-android-0.19.1.aar"
fetch 2cbd119bf1961c28788310963dc80ba65f58cdeec1dd139c8bdb1240faa2c36f "$CENTRAL/com/google/code/gson/gson/2.14.0/gson-2.14.0.jar"
fetch ccb14ff83fabcb11458b798dbc9824748ccdffeec79c9aba789e6ed1cda86b1c "$CENTRAL/org/jetbrains/kotlin/kotlin-stdlib/2.4.0/kotlin-stdlib-2.4.0.jar"
fetch f0d8e8908624eb4478bb131e9f887366680d2e239741195e548fa5c906963b90 "$CENTRAL/org/jetbrains/kotlin/kotlin-reflect/2.4.0/kotlin-reflect-2.4.0.jar"
fetch d1d75aa01dffbb4d1c520e67e4c4e7f5f6174718e7cb4632412503f2f0e604fa "$CENTRAL/org/jetbrains/kotlinx/kotlinx-coroutines-core-jvm/1.11.0/kotlinx-coroutines-core-jvm-1.11.0.jar"
fetch c2cb206d27017c7d1bf5ff179787397543d13748dbabb0d7237e1585e0b29044 "$CENTRAL/org/jetbrains/kotlinx/kotlinx-coroutines-android/1.11.0/kotlinx-coroutines-android-1.11.0.jar"
AAR="$LIB_DIR/litertlm-android-0.19.1.aar"
unzip -q -o "$AAR" classes.jar 'jni/*' -d "$LIB_DIR/litertlm"
LIB_JARS=("$LIB_DIR/litertlm/classes.jar" "$LIB_DIR"/*.jar)
LIB_CLASSPATH="$(IFS=:; echo "${LIB_JARS[*]}")"

# 1. Compile resources.
"$BUILD_TOOLS/aapt2" compile \
    --dir "$SCRIPT_DIR/res" \
    -o "$BUILD_DIR/res.zip"

# 2. Link manifest + resources and generate R.java.
"$BUILD_TOOLS/aapt2" link \
    -I "$ANDROID_JAR" \
    --manifest "$SCRIPT_DIR/AndroidManifest.xml" \
    --java "$BUILD_DIR/gen" \
    -o "$BUILD_DIR/unaligned.apk" \
    "$BUILD_DIR/res.zip"

# 3. Compile Java sources (do NOT use --release 11 with Android android.jar).
JAVA_FILES=()
while IFS= read -r f; do
    JAVA_FILES+=("$f")
done < <(find "$SCRIPT_DIR/src" "$BUILD_DIR/gen" -name '*.java' | sort)
if [[ "${#JAVA_FILES[@]}" -eq 0 ]]; then
    echo "ERROR: No Java sources found" >&2
    exit 1
fi

javac \
    -source 11 \
    -target 11 \
    -encoding UTF-8 \
    -classpath "$ANDROID_JAR:$LIB_CLASSPATH" \
    -d "$BUILD_DIR/classes" \
    "${JAVA_FILES[@]}"

# 4. Dex compiled classes for minSdk 26. d8 35 warns at length about newer Kotlin metadata, which
# this app does not use, so its output is shown only on failure.
CLASS_FILES=()
while IFS= read -r f; do
    CLASS_FILES+=("$f")
done < <(find "$BUILD_DIR/classes" -name '*.class' | sort)
"$BUILD_TOOLS/d8" \
    --min-api 26 \
    --lib "$ANDROID_JAR" \
    --output "$BUILD_DIR/dex" \
    "${CLASS_FILES[@]}" "${LIB_JARS[@]}" > "$BUILD_DIR/d8.log" 2>&1 || { cat "$BUILD_DIR/d8.log" >&2; exit 1; }

# 5. Package the dex files at the root of unaligned.apk and native code under lib/.
zip -q -j "$BUILD_DIR/unaligned.apk" "$BUILD_DIR"/dex/*.dex
rm -rf "$BUILD_DIR/native" && mkdir -p "$BUILD_DIR/native"
cp -r "$LIB_DIR/litertlm/jni" "$BUILD_DIR/native/lib"
(cd "$BUILD_DIR/native" && zip -q -r "$BUILD_DIR/unaligned.apk" lib)

# 6. Align BEFORE signing.
"$BUILD_TOOLS/zipalign" -f -p 4 "$BUILD_DIR/unaligned.apk" "$BUILD_DIR/aligned.apk"

# 7. Sign with the shared key if there is one, else with this checkout's own. Android only updates an
# app signed with the same key, so the shared key must be a copy of the one that signed the installed
# app. Never create it here: a new key would not match.
KEYSTORE="$HOME/.reframe-debug.keystore"
[[ -f "$KEYSTORE" ]] || KEYSTORE="$BUILD_DIR/debug.keystore"
if [[ ! -f "$KEYSTORE" ]]; then
    keytool -genkeypair \
        -keystore "$KEYSTORE" \
        -storepass android \
        -keypass android \
        -alias androiddebugkey \
        -keyalg RSA \
        -keysize 2048 \
        -validity 10000 \
        -dname "CN=Android Debug,O=Android,C=US"
fi

OUT_APK="$BUILD_DIR/reframe-mvp-debug.apk"
"$BUILD_TOOLS/apksigner" sign \
    --ks "$KEYSTORE" \
    --ks-pass pass:android \
    --key-pass pass:android \
    --out "$OUT_APK" \
    "$BUILD_DIR/aligned.apk"

# 8. Verify signature.
"$BUILD_TOOLS/apksigner" verify "$OUT_APK"

APK_SIZE="$(du -h "$OUT_APK" | awk '{print $1}')"
echo "Built and verified: $OUT_APK ($APK_SIZE)"
