#!/usr/bin/env bash
# Builds and opens Reframe for the Mac.
# Usage: run.sh [--demo] [--mock] [--log]
#   --demo      show the badge on made-up Reels. Needs only Node: no Instagram, server or keys
#   --mock      show sample findings instead of looking anything up
#   --log       save each Reel's handle, steps and times to a new file in mvp/mac/logs
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

MOCK=""
DEMO=""
unset REFRAME_DEMO
unset REFRAME_LOG
while (( $# )); do
    case "$1" in
        --demo) DEMO=1 ;;
        --mock) MOCK=1 ;;
        --log) export REFRAME_LOG="$SCRIPT_DIR/logs" ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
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

# shellcheck source=../server/mode.sh
source "$SCRIPT_DIR/../server/mode.sh"
REFRAME_MODE_CHOSEN="$(chosen_mode)"  # Before the file below is loaded, which could replace it.

# The API keys, if they are where AGENTS.md says. Only the lookup server uses them.
if [[ -f "$HOME/.reframe.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "$HOME/.reframe.env"
    set +a
fi
# shellcheck source=java.sh
source "$SCRIPT_DIR/java.sh"
bash "$SCRIPT_DIR/../server/check_packages.sh"

if [[ -n "$MOCK" ]]; then
    export REFRAME_SERVER_MODE=mock
else
    REFRAME_SERVER_MODE="$(server_mode "$REFRAME_MODE_CHOSEN")"
    export REFRAME_SERVER_MODE
fi
export REFRAME_MODE="$REFRAME_MODE_CHOSEN"
no_other_mode "$REFRAME_MODE"

bash "$SCRIPT_DIR/build_engine.sh"
start
