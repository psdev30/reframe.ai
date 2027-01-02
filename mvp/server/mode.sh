# Sample, sandbox or live, for all three launchers (PRA-161, PRA-189). Source this file, then call the functions.

REFRAME_ASKED=""

# Takes one option, such as --live. Fails if it is not about the mode. Stops the launch if two modes are asked for.
mode_option() {
    case "$1" in
        --sample|--sandbox|--live)
            if [[ -n "$REFRAME_ASKED" && "$REFRAME_ASKED" != "${1#--}" ]]; then
                echo "Choose one of --sample, --sandbox and --live. Nothing was started." >&2
                exit 2
            fi
            REFRAME_ASKED="${1#--}" ;;
        --mock) echo "--mock is now called --sample. Nothing was started." >&2; exit 2 ;;
        *) return 1 ;;
    esac
}

# Prints the mode that was asked for, or "sample", which is free. Call this before loading ~/.reframe.env.
# REFRAME_MODE used to pick sandbox, also with --live. If it still does, --live would now cost money, so it stops.
asked_mode() {
    local in_file=""
    if [[ "$REFRAME_ASKED" == live ]]; then
        if [[ -f "$HOME/.reframe.env" ]]; then
            # shellcheck disable=SC1091
            in_file="$(set +eu; unset REFRAME_MODE; source "$HOME/.reframe.env" >/dev/null 2>&1; printf '%s' "${REFRAME_MODE:-}")"
        fi
        if [[ "$in_file" == sandbox || "${REFRAME_MODE:-}" == sandbox ]]; then
            echo "Your old setting REFRAME_MODE says sandbox, but --live costs money. Nothing was started." >&2
            echo "For the free models, use --sandbox. For live, first remove REFRAME_MODE from ~/.reframe.env." >&2
            return 1
        fi
    fi
    echo "${REFRAME_ASKED:-sample}"
}

# Prints the server's --mode: "mock" for samples, and "offline" if the keys are missing.
server_mode() {
    if [[ "$1" == sample ]]; then
        echo mock
        return
    elif [[ "$1" == sandbox ]]; then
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

# All apps share a server that is already running. Stops if it is in another mode: samples must be free, sandbox must
# never use paid models, and real lookups must not turn out to be samples.
no_other_mode() {
    local running found=""
    running="$(curl -s --noproxy '*' --max-time 2 "${2:-http://127.0.0.1:8765}/health" 2>/dev/null || true)"
    case "$running" in
        *'"mode": "live"'*) found=live ;;
        *'"mode": "sandbox"'*) found=sandbox ;;
        *'"mode": "mock"'*) found=sample ;;
    esac
    if [[ -n "$found" && "$found" != "$1" ]]; then
        echo "A Reframe server is already running in $found mode. Close it, then start again in $1." >&2
        return 1
    fi
}
