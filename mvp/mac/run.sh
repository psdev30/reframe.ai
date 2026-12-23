#!/usr/bin/env bash
# Builds and opens Reframe for the Mac.
# Usage: run.sh [--mock] [--log] [--scroll N]
#   --mock      show sample findings instead of looking anything up
#   --log       save each Reel's handle, steps and times to results.log in the app's data folder
#   --scroll N  press the down arrow N times (10 at most), 20 seconds apart
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

MOCK=""
unset REFRAME_LOG REFRAME_SCROLL
while (( $# )); do
    case "$1" in
        --mock) MOCK=1 ;;
        --log) export REFRAME_LOG=1 ;;
        --scroll)
            [[ "${2:-}" =~ ^[0-9]+$ ]] || { echo "--scroll needs a number" >&2; exit 2; }
            export REFRAME_SCROLL="$2"
            shift ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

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
python3 -c 'import pydantic' 2>/dev/null || {
    echo "The lookup server needs pydantic: python3 -m pip install pydantic" >&2
    exit 1
}

if [[ -n "$MOCK" ]]; then
    export REFRAME_SERVER_MODE=mock
elif [[ -n "${EXA_API_KEY:-}" && -n "${GEMINI_API_KEY:-}${GROQ_API_KEY:-}" ]]; then
    export REFRAME_SERVER_MODE=live
else
    export REFRAME_SERVER_MODE=offline
    echo "EXA_API_KEY and a model key (GEMINI_API_KEY or GROQ_API_KEY) are not both set: lookups use public registries only, so fewer Reels get a badge."
fi

bash "$SCRIPT_DIR/build_engine.sh"
cd "$SCRIPT_DIR"
[[ node_modules/.package-lock.json -nt package-lock.json ]] || npm ci --no-audit --no-fund
exec npm start --silent
