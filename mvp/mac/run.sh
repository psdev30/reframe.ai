#!/usr/bin/env bash
# Builds and opens Reframe for the Mac.
# Usage: run.sh [--mock] [--log]
#   --mock      show sample findings instead of looking anything up
#   --log       save each Reel's handle, steps and times to results.log in the app's data folder
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

MOCK=""
unset REFRAME_LOG
while (( $# )); do
    case "$1" in
        --mock) MOCK=1 ;;
        --log) export REFRAME_LOG=1 ;;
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
bash "$SCRIPT_DIR/../server/check_packages.sh"

if [[ -n "$MOCK" ]]; then
    export REFRAME_SERVER_MODE=mock
elif [[ -n "${EXA_API_KEY:-}" && ( -n "${GEMINI_API_KEY:-}${GEMINI_LIVE_API_KEY:-}${GROQ_API_KEY:-}" ||
      ( -n "${OPENROUTER_API_KEY:-}" && "${REFRAME_RESEARCH_PROVIDER:-}" == openrouter &&
        "${REFRAME_VERIFIER_PROVIDER:-}" == openrouter ) ) ]]; then
    export REFRAME_SERVER_MODE=live
    [[ -n "${OPENROUTER_API_KEY:-}" ]] || echo "The claim check needs OPENROUTER_API_KEY. Without it, Reframe cannot spot claims."
else
    export REFRAME_SERVER_MODE=offline
    echo "Live lookups need Exa and a model key for both roles. Check the provider settings and restart."
fi

bash "$SCRIPT_DIR/build_engine.sh"
cd "$SCRIPT_DIR"
[[ node_modules/.package-lock.json -nt package-lock.json ]] || npm ci --no-audit --no-fund
exec npm start --silent
