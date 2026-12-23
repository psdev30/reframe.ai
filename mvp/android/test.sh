#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BUILD_DIR="$SCRIPT_DIR/build/jvm-tests"
SRC_DIR="$SCRIPT_DIR/src/com/reframe/app/core"
TEST_DIR="$SCRIPT_DIR/tests"

# Enforce zero android.* or org.json.* imports in core and tests.
if grep -rnE '^\s*import\s+(android\.|org\.json\.)' "$SRC_DIR" "$TEST_DIR"; then
  echo "ERROR: Forbidden android.* or org.json.* import detected in core/ or tests/" >&2
  exit 1
fi

rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

JAVA_FILES=()
while IFS= read -r f; do
  JAVA_FILES+=("$f")
done < <(find "$SRC_DIR" "$TEST_DIR" -name '*.java' | sort)
javac -source 11 -target 11 -encoding UTF-8 -Xlint:all,-options -Werror -d "$BUILD_DIR" "${JAVA_FILES[@]}"

java -cp "$BUILD_DIR" CoreTestRunner "$@"
python3 "$TEST_DIR/test_scripts.py"
