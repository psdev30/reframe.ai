#!/usr/bin/env bash
# Builds and opens Reframe for the Mac.
# Usage: run.sh [--mock]     (--mock shows sample findings instead of looking anything up)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# The API keys, if they are where AGENTS.md says. Only the lookup server uses them.
if [[ -f "$HOME/.reframe.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "$HOME/.reframe.env"
    set +a
fi
if [[ -z "${JAVA_HOME:-}" && -x /usr/libexec/java_home ]]; then
    JAVA_HOME="$(/usr/libexec/java_home -v 21+ 2>/dev/null || true)"
    [[ -n "$JAVA_HOME" ]] && export JAVA_HOME
fi
java_version="$("${JAVA_HOME:+$JAVA_HOME/bin/}javac" -version 2>&1 | sed -n 's/^javac \([0-9]*\).*/\1/p')"
if (( ${java_version:-0} < 21 )); then
    echo "Java 21 or newer is needed. If it is installed, set JAVA_HOME to its folder." >&2
    exit 1
fi
command -v npm >/dev/null || { echo "Node 22 or newer is needed: brew install node" >&2; exit 1; }
python3 -c 'import pydantic' 2>/dev/null || {
    echo "The lookup server needs pydantic: python3 -m pip install pydantic" >&2
    exit 1
}

if [[ "${1:-}" == "--mock" ]]; then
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
