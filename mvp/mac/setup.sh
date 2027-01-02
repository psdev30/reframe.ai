# Sourced by the Mac app's run.sh and the browser extension's. Loads the keys, checks what is needed and builds the
# engine. Source ../server/mode.sh and read the options first: they pick the lookup server's mode.
MAC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

CHOSEN_MODE="$(asked_mode)"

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

no_other_mode "$CHOSEN_MODE"
REFRAME_SERVER_MODE="$(server_mode "$CHOSEN_MODE")"
export REFRAME_SERVER_MODE

bash "$MAC_DIR/build_engine.sh"
