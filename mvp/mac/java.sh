# Sourced by run.sh and build_engine.sh. Makes sure they use Java 21 or newer.
# An older JAVA_HOME, common when other projects need one, is replaced for this run only.
java_is_new() {
    local version
    version="$("${JAVA_HOME:+$JAVA_HOME/bin/}javac" -version 2>&1 | sed -n 's/^javac \([0-9]*\).*/\1/p')" || true
    (( ${version:-0} >= 21 ))
}
if ! java_is_new; then
    JAVA_HOME="$("${JAVA_HOME_TOOL:-/usr/libexec/java_home}" -v 21+ 2>/dev/null || true)"
    if [[ -z "$JAVA_HOME" ]] || ! java_is_new; then
        echo "Java 21 or newer is needed: https://adoptium.net" >&2
        exit 1
    fi
fi
export JAVA_HOME="${JAVA_HOME:-}"
