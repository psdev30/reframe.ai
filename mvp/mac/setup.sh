# Sourced by the Mac app's run.sh and the browser extension's. Loads the keys, picks the lookup server's mode,
# checks what is needed and builds the engine. Set MOCK=1 first for sample findings.
MAC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck source=../server/mode.sh
source "$MAC_DIR/../server/mode.sh"
REFRAME_MODE_CHOSEN="$(chosen_mode)"  # Before the file below is loaded, which could replace it.

# The API keys, if they are where AGENTS.md says. Only the lookup server uses them.
if [[ -f "$HOME/.reframe.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "$HOME/.reframe.env"
    set +a
fi
# shellcheck source=java.sh
source "$MAC_DIR/java.sh"
bash "$MAC_DIR/../server/check_packages.sh"

if [[ -n "$MOCK" ]]; then
    export REFRAME_SERVER_MODE=mock
    no_other_mode mock
else
    REFRAME_SERVER_MODE="$(server_mode "$REFRAME_MODE_CHOSEN")"
    export REFRAME_SERVER_MODE
fi
export REFRAME_MODE="$REFRAME_MODE_CHOSEN"
[[ -n "$MOCK" ]] || no_other_mode "$REFRAME_MODE"

bash "$MAC_DIR/build_engine.sh"
