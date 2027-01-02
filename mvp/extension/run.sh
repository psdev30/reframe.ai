#!/usr/bin/env bash
# Starts what the browser extension needs on this computer: the engine, speech to text and the lookup server.
# Without options it is free: it shows sample findings and looks nothing up. A test line at the bottom of Instagram
# says what Reframe is doing, also when it stays silent.
# Usage: run.sh [--sample | --sandbox | --live] [--dev | --no-dev] [--log]
#   --sample    made-up findings, free. The default
#   --sandbox   real lookups with free models. Uses Exa credit
#   --live      real lookups with the best models. COSTS MONEY
#   --dev       the test line. The default
#   --no-dev    leave out the test line, as a real user would see it
#   --log       save each Reel's handle, steps and times to a new file in mvp/extension/logs
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck source=../server/mode.sh
source "$SCRIPT_DIR/../server/mode.sh"
export REFRAME_DEV=1
unset REFRAME_LOG
while (( $# )); do
    case "$1" in
        --dev) export REFRAME_DEV=1 ;;
        --no-dev) unset REFRAME_DEV ;;
        --log) export REFRAME_LOG="$SCRIPT_DIR/logs" ;;
        *) mode_option "$1" || { echo "Unknown option: $1" >&2; exit 2; } ;;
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
