#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BUILD_DIR="$SCRIPT_DIR/build/jvm-tests"
SRC_DIR="$SCRIPT_DIR/src/com/reframe/app/core"
TEST_DIR="$SCRIPT_DIR/tests"
BADGE_SHAPE="$SCRIPT_DIR/src/com/reframe/app/ui/BadgeShape.java"   # the one part of the badge that needs no phone

# Enforce zero android.* or org.json.* imports in core and tests.
if grep -rnE '^\s*import\s+(android\.|org\.json\.)' "$SRC_DIR" "$TEST_DIR" "$BADGE_SHAPE"; then
  echo "ERROR: Forbidden android.* or org.json.* import detected in core/, tests/ or BadgeShape.java" >&2
  exit 1
fi

rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

JAVA_FILES=()
while IFS= read -r f; do
  JAVA_FILES+=("$f")
done < <(find "$SRC_DIR" "$TEST_DIR" "$BADGE_SHAPE" -name '*.java' | sort)
javac -source 11 -target 11 -encoding UTF-8 -Xlint:all,-options -Werror -d "$BUILD_DIR" "${JAVA_FILES[@]}"

java -cp "$BUILD_DIR" CoreTestRunner "$@"
java -cp "$BUILD_DIR" BadgeShapeTest "$SCRIPT_DIR/../mac/src/overlay/badge.css"
python3 "$TEST_DIR/test_scripts.py"
