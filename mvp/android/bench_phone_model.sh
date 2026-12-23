#!/usr/bin/env bash
# Runs the app's own Stage 1 code and model file on a labelled Reel dataset, on a desktop JVM.
# Usage: bench_phone_model.sh MODEL.litertlm [DATASET.json] [v]    ("v" prints every Reel)
# Run build.sh once first: it downloads the shared libraries.
set -euo pipefail

# The sha256sum that comes with macOS has different options, so use shasum there.
[[ "$(uname)" != Darwin ]] || sha256sum() { shasum -a 256 "$@"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIBS="$SCRIPT_DIR/build/libs"
OUT="$SCRIPT_DIR/build/bench"
DATASET="${2:-$SCRIPT_DIR/../../spikes/claim-first-pipeline/dataset_unseen.json}"
JAR="litertlm-jvm-0.19.1.jar"
SHA="e0ec77de3a2c570af13045d0d514ecea5f5d22463647b1c52584934e16687bbe"

mkdir -p "$OUT/classes" "$OUT/cache"
if ! echo "$SHA  $OUT/$JAR" | sha256sum -c --status 2>/dev/null; then
    curl -fsSL --retry 3 -o "$OUT/$JAR" \
        "https://dl.google.com/dl/android/maven2/com/google/ai/edge/litertlm/litertlm-jvm/0.19.1/$JAR"
    echo "$SHA  $OUT/$JAR" | sha256sum -c --status || { echo "ERROR: checksum mismatch" >&2; exit 1; }
fi
CP="$OUT/$JAR:$LIBS/*"
javac -encoding UTF-8 -cp "$CP" -d "$OUT/classes" \
    "$SCRIPT_DIR"/src/com/reframe/app/core/*.java \
    "$SCRIPT_DIR/src/com/reframe/app/LiteRtModel.java" "$SCRIPT_DIR/bench/PhoneModelBench.java"
java -cp "$OUT/classes:$CP" PhoneModelBench "$1" "$OUT/cache" "$DATASET" ${3:+"$3"}
