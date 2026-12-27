#!/usr/bin/env bash
# Stops with the install command if a Python package the lookup server needs is missing.
SERVER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 -c 'import bs4, exa_py, httpx2, openai, pydantic, safehttpx' 2>/dev/null || {
    echo "The lookup server is missing Python packages (it needs Python 3.10 or newer). Install them with:" >&2
    echo "  python3 -m pip install -r \"$SERVER_DIR/requirements.txt\"" >&2
    exit 1
}
