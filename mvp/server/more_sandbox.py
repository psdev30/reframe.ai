#!/usr/bin/env python3
"""Allow another 50 Reels and 200 web searches in sandbox mode.

ONLY THE OWNER RUNS THIS. A coding agent must never run it, type its phrase, or change the count in another way.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "spikes" / "claim-first-pipeline"))

import sandbox  # noqa: E402

PHRASE = "50 more reels"


def main() -> int:
    if not sys.stdin.isatty():
        print("Run this yourself, in a Terminal window.", file=sys.stderr)
        return 1
    try:
        used = sandbox.used()
        print(f"Used so far: {used['reels']} of {sandbox.MAX_REELS} Reels and {used['searches']} of {sandbox.MAX_SEARCHES} searches.")
    except sandbox.SandboxCountError:
        print(f"The count in {sandbox.COUNTS} cannot be read, so sandbox is stopped. This starts a new one.")
    print(f"This starts a new count: up to {sandbox.MAX_REELS} Reels and {sandbox.MAX_SEARCHES} searches, which is about "
          "$0.80 of Exa's $10 free credit a month. Live lookups use the same credit, and after it searches cost money.")
    try:
        typed = input(f'Type "{PHRASE}" to allow it: ')
    except (EOFError, KeyboardInterrupt):
        typed = ""
    if typed.strip().lower() != PHRASE:
        print("Nothing changed.")
        return 1
    sandbox.start_over()
    print("Done. A running Reframe carries on by itself.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
