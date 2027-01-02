#!/usr/bin/env bash
# Starts what the browser extension needs on this computer: the engine, speech to text and the lookup server.
# Usage: run.sh [--mock] [--dev] [--log]
#   --mock      show sample findings instead of looking anything up. Free
#   --dev       for testing: a line at the bottom of Instagram says what Reframe is doing, also when it stays silent
#   --log       save each Reel's handle, steps and times to a new file in mvp/extension/logs
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

MOCK=""
unset REFRAME_LOG REFRAME_DEV
while (( $# )); do
    case "$1" in
        --mock) MOCK=1 ;;
        --dev) export REFRAME_DEV=1 ;;
        --log) export REFRAME_LOG="$SCRIPT_DIR/logs" ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

command -v npm >/dev/null || { echo "Node 22 or newer is needed: brew install node" >&2; exit 1; }

# shellcheck source=../mac/setup.sh
source "$SCRIPT_DIR/../mac/setup.sh"

# Speech to text comes with the Mac app's packages.
for folder in "$SCRIPT_DIR/../mac" "$SCRIPT_DIR"; do
    [[ "$folder/node_modules/.package-lock.json" -nt "$folder/package-lock.json" ]] || (cd "$folder" && npm ci --no-audit --no-fund)
done
exec node "$SCRIPT_DIR/helper/main.js"
