# The live or sandbox setting, for both launchers (PRA-161). Source this file, then call the functions.

# Prints "live" or "sandbox" from REFRAME_MODE, in ~/.reframe.env or in the shell. If either says sandbox, it is
# sandbox, so that an old value can never start the paid mode. Call this before loading ~/.reframe.env.
chosen_mode() {
    local in_shell="${REFRAME_MODE:-}" in_file="" value mode=live
    if [[ -f "$HOME/.reframe.env" ]]; then
        # shellcheck disable=SC1091
        in_file="$(set +eu; unset REFRAME_MODE; source "$HOME/.reframe.env" >/dev/null 2>&1; printf '%s' "${REFRAME_MODE:-}")"
    fi
    for value in "$in_shell" "$in_file"; do
        case "$value" in
            ""|live) ;;
            sandbox) mode=sandbox ;;
            *) echo "REFRAME_MODE must be live or sandbox, not '$value'. Nothing was started." >&2; return 1 ;;
        esac
    done
    echo "$mode"
}

# Prints the server's mode: the chosen one, or "offline" if its keys are missing.
server_mode() {
    if [[ "$1" == sandbox ]]; then
        if [[ -n "${EXA_API_KEY:-}" && -n "${GEMINI_LIVE_API_KEY:-}${GEMINI_API_KEY:-}${GROQ_API_KEY:-}" ]]; then
            echo sandbox
            return
        fi
        echo "Sandbox lookups need EXA_API_KEY, and GEMINI_API_KEY or GROQ_API_KEY. Set them and restart." >&2
    else
        if [[ -n "${EXA_API_KEY:-}" && -n "${OPENROUTER_API_KEY:-}" ]]; then
            echo live
            return
        fi
        echo "Live lookups need EXA_API_KEY and OPENROUTER_API_KEY. Set both and restart." >&2
    fi
    echo offline
}

# All apps share a server that is already running. Stops if it is in the other mode, or sandbox could use paid models.
# Pass "mock" for sample findings, which must be free: then any server that looks things up is the wrong one.
no_other_mode() {
    local running
    running="$(curl -s --noproxy '*' --max-time 2 "${2:-http://127.0.0.1:8765}/health" 2>/dev/null || true)"
    case "$1:$running" in
        sandbox:*'"mode": "live"'*|live:*'"mode": "sandbox"'*)
            echo "A Reframe server is already running in the other mode. Close it, then start again in $1." >&2
            return 1 ;;
        mock:*'"mode": "live"'*|mock:*'"mode": "sandbox"'*)
            echo "A Reframe server that looks things up is already running, so sample findings would not be free. Close it, then start again." >&2
            return 1 ;;
    esac
}
