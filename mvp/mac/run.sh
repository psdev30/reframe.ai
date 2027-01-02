#!/usr/bin/env bash
# Builds and opens Reframe for the Mac.
# Usage: run.sh [--sample | --sandbox | --live] [--log], or run.sh --demo
#   --sample    made-up findings, free. The default
#   --sandbox   real lookups with free models. Uses Exa credit
#   --live      real lookups with the best models. COSTS MONEY
#   --demo      show the badge on made-up Reels. Needs only Node: no Instagram, server or keys
#   --log       save each Reel's handle, steps and times to a new file in mvp/mac/logs
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck source=../server/mode.sh
source "$SCRIPT_DIR/../server/mode.sh"
DEMO=""
unset REFRAME_DEMO
unset REFRAME_LOG
while (( $# )); do
    case "$1" in
        --demo) DEMO=1 ;;
        --log) export REFRAME_LOG="$SCRIPT_DIR/logs" ;;
        *) mode_option "$1" || { echo "Unknown option: $1" >&2; exit 2; } ;;
    esac
    shift
done

start() {
    command -v npm >/dev/null || { echo "Node 22 or newer is needed: brew install node" >&2; exit 1; }
    cd "$SCRIPT_DIR"
    [[ node_modules/.package-lock.json -nt package-lock.json ]] || npm ci --no-audit --no-fund
    exec npm start --silent
}

if [[ -n "$DEMO" ]]; then
    export REFRAME_DEMO=1
    start
fi

# shellcheck source=setup.sh
source "$SCRIPT_DIR/setup.sh"
start
