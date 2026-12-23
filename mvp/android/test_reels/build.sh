#!/usr/bin/env bash
# Builds the emulator-only Reels stand-in. Run ../build.sh first: it creates the signing key.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANDROID_HOME="${ANDROID_HOME:-/opt/android-sdk}"
TOOLS="$ANDROID_HOME/build-tools/35.0.0"
JAR="$ANDROID_HOME/platforms/android-35/android.jar"
OUT="$DIR/../build/test_reels"
rm -rf "$OUT" && mkdir -p "$OUT/gen" "$OUT/classes"
"$TOOLS/aapt2" compile --dir "$DIR/res" -o "$OUT/res.zip"
"$TOOLS/aapt2" link -I "$JAR" --manifest "$DIR/AndroidManifest.xml" --java "$OUT/gen" -o "$OUT/raw.apk" "$OUT/res.zip"
javac -source 11 -target 11 -encoding UTF-8 -classpath "$JAR" -d "$OUT/classes" $(find "$DIR/src" "$OUT/gen" -name '*.java')
"$TOOLS/d8" --min-api 26 --lib "$JAR" --output "$OUT" $(find "$OUT/classes" -name '*.class')
zip -q -j "$OUT/raw.apk" "$OUT/classes.dex"
"$TOOLS/zipalign" -f 4 "$OUT/raw.apk" "$OUT/aligned.apk"
KEYSTORE="$HOME/.reframe-debug.keystore"   # the same choice as ../build.sh
[[ -f "$KEYSTORE" ]] || KEYSTORE="$DIR/../build/debug.keystore"
"$TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-pass pass:android --key-pass pass:android --out "$OUT/test-reels.apk" "$OUT/aligned.apk"
echo "Built $OUT/test-reels.apk"
