"""Sandbox mode: which models are free, and how many Reels and Exa searches are left (PRA-161, D162).

Off unless the server starts it, so live mode never touches this. The count is kept in a file, so a restart or a new day
does not reset it. Only `mvp/server/more_sandbox.py` does, and only the owner runs that. The file holds two numbers and
nothing about the Reels.
"""

from __future__ import annotations

import fcntl
import json
import threading
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

MAX_REELS = 50
MAX_SEARCHES = 200  # About $0.80 of Exa's $10 free credit a month. 50 Reels need roughly 125 (D161).
COUNTS = Path.home() / ".reframe-sandbox.json"

GEMINI = "gemini-3.5-flash-lite"
# Tried in this order. Safeguard did best of the free models on the owner's clips (D104), but allows only 100 checks a day.
STAGE1_MODELS = (("gemini", GEMINI, {}), ("groq", "openai/gpt-oss-safeguard-20b", {}))
FREE_MODELS = {
    "gemini": frozenset({GEMINI}),
    "groq": frozenset({"openai/gpt-oss-20b", "openai/gpt-oss-120b", "openai/gpt-oss-safeguard-20b"}),
}


class SandboxStop(Exception):
    """Sandbox may not go on. Not a RuntimeError, so that no backup model is tried."""


class SandboxReelLimit(SandboxStop):
    pass


class SandboxSearchLimit(SandboxStop):
    pass


class SandboxCountError(SandboxStop):
    """The count cannot be read or saved, so we cannot know how much is left."""


class Session:
    """What this server process knows. The numbers are in the file, which other processes share."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.seen: set[UUID] = set()  # Viewings already counted. In memory only.


session: Session | None = None  # Set while sandbox mode is on.


def start() -> None:
    global session
    session = Session()


def stop() -> None:
    global session
    session = None


def is_free(provider: str, model: str) -> bool:
    return model in FREE_MODELS.get(provider, ())


def _change(change: Callable[[dict[str, int]], None]) -> dict[str, int]:
    """Read the count, change it and save it, while no other process can. No file means that nothing was used yet."""
    try:
        with open(COUNTS, "a+", encoding="utf-8") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            file.seek(0)
            text = file.read()
            used = json.loads(text) if text else {"reels": 0, "searches": 0}
            if not isinstance(used, dict) or set(used) != {"reels", "searches"} \
                    or any(type(n) is not int or n < 0 for n in used.values()):
                raise ValueError
            before = dict(used)
            change(used)
            if used != before or not text:
                file.truncate(0)
                file.write(json.dumps(used))
            return used
    except (OSError, ValueError) as exc:
        raise SandboxCountError from exc


def used() -> dict[str, int]:
    return _change(lambda _: None)


def start_over() -> None:
    """Allow another 50 Reels and 200 searches. Only for more_sandbox.py, which asks the owner first."""
    with open(COUNTS, "a", encoding="utf-8") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        file.truncate(0)
        file.write(json.dumps({"reels": 0, "searches": 0}))


def admit(visit: UUID | None) -> None:
    """Count a Reel the first time it is checked or looked up. Raises SandboxStop if no work may start on it.

    The app checks a Reel every few seconds under one random ID. Without an ID, every check counts as a new Reel."""
    if session is None:
        return

    def count(used: dict[str, int]) -> None:
        if used["searches"] >= MAX_SEARCHES:
            raise SandboxSearchLimit
        if visit is not None and visit in session.seen:
            return
        if used["reels"] >= MAX_REELS:
            raise SandboxReelLimit
        used["reels"] += 1

    with session.lock:
        _change(count)
        if visit is not None:
            session.seen.add(visit)


def take_search() -> None:
    """Count one Exa search before it is sent. Raises SandboxSearchLimit if none are left."""
    if session is None:
        return

    def count(used: dict[str, int]) -> None:
        if used["searches"] >= MAX_SEARCHES:
            raise SandboxSearchLimit
        used["searches"] += 1

    _change(count)
