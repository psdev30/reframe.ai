#!/usr/bin/env bash
set -euo pipefail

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
    -classpath "$ANDROID_JAR" \
    -d "$BUILD_DIR/classes" \
    "${JAVA_FILES[@]}"

# 4. Dex compiled classes for minSdk 26.
CLASS_FILES=()
while IFS= read -r f; do
    CLASS_FILES+=("$f")
done < <(find "$BUILD_DIR/classes" -name '*.class' | sort)
"$BUILD_TOOLS/d8" \
    --min-api 26 \
    --lib "$ANDROID_JAR" \
    --output "$BUILD_DIR/dex" \
    "${CLASS_FILES[@]}"

# 5. Package the dex files at the root of unaligned.apk.
zip -q -j "$BUILD_DIR/unaligned.apk" "$BUILD_DIR"/dex/*.dex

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
