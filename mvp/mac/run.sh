#!/usr/bin/env bash
# Builds and opens Reframe for the Mac.
# Usage: run.sh [--mock] [--log]
#   --mock      show sample findings instead of looking anything up
#   --log       save each Reel's handle, steps and times to a new file in mvp/mac/logs
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

MOCK=""
unset REFRAME_LOG
while (( $# )); do
    case "$1" in
        --mock) MOCK=1 ;;
        --log) export REFRAME_LOG="$SCRIPT_DIR/logs" ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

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
command -v npm >/dev/null || { echo "Node 22 or newer is needed: brew install node" >&2; exit 1; }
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
cd "$SCRIPT_DIR"
[[ node_modules/.package-lock.json -nt package-lock.json ]] || npm ci --no-audit --no-fund
exec npm start --silent
