"""Researcher tool-calling loop for Reframe.

The model chooses web searches (at most 3), reads the passages returned by Exa,
and submits a draft finding for the independent Verifier Agent to check.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, get_args
from urllib.parse import unquote, urlsplit

from schemas import TieCategory

MAX_SEARCHES = 3
MAX_TURNS = 7

SEARCH_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "Search the web. Returns the matching passages of the best pages.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
}

FINDING_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "submit_finding",
        "description": "Submit the final draft finding once research is done.",
        "parameters": {
            "type": "object",
            "properties": {
                "level": {"type": "integer", "enum": [0, 1, 2, 3]},
                "organization": {
                    "type": ["string", "null"],
                    "description": "The company, payer, group, or campaign tied to the creator.",
                },
                "badge": {
                    "type": ["string", "null"],
                    "description": "2 to 4 plain words naming the actual org/payer. Mark former roles clearly. null only at level 0.",
                },
                "takeaway": {"type": "string"},
                "tie_category": {"type": "string", "enum": list(get_args(TieCategory))},
                "gate2_relevant": {"type": "boolean"},
                "identity_resolved": {"type": "boolean"},
                "receipts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "url": {"type": "string"},
                            "date": {"type": ["string", "null"]},
                            "detail": {"type": ["string", "null"]},
                        },
                        "required": ["title", "url"],
                    },
                },
            },
            "required": [
                "level",
                "organization",
                "badge",
                "takeaway",
                "tie_category",
                "gate2_relevant",
                "identity_resolved",
                "receipts",
            ],
        },
    },
}

Ask = Callable[[list[dict[str, Any]], list[dict[str, Any]]], dict[str, Any]]
Search = Callable[[str], list[dict[str, str]]]


def _read_arguments(text: Any) -> dict[str, Any]:
    """The JSON object in the text, or {} if there is none."""
    text = str(text or "")
    try:
        data = json.loads(text[text.find("{") : text.rfind("}") + 1])
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def clean_badge(badge: Any) -> str | None:
    """The badge as text, or None if the model gave none."""
    text = " ".join(badge.split()) if isinstance(badge, str) else ""
    filler = text.strip(" .\"'-\u200b").lower() in ("", "null", "none", "n/a", "unknown", "no badge")
    return None if filler else text


def _same_org(first: str, second: str) -> bool:
    a = " ".join(first.lower().split())
    b = " ".join(second.lower().split())
    if not a or not b:
        return True
    return a == b or a in b or b in a


def _with_badge(
    ask: Ask,
    messages: list[dict[str, Any]],
    unanswered: list[dict[str, Any]],
    finding: dict[str, Any],
) -> dict[str, Any]:
    """Ask once more if a finding has no badge, or one longer than four words."""
    if str(finding["level"]) == "0" or 1 <= len((clean_badge(finding.get("badge")) or "").split()) <= 4:
        return finding
    request = (
        "This finding needs a specific badge of 2 to 4 words naming the actual org or payer. "
        "People see it before the takeaway, so it must be true on its own: "
        "if the tie is over or is a dispute, say so. Call submit_finding again with the same finding and the badge."
    )
    if unanswered:
        messages += [{"role": "tool", "tool_call_id": call.get("id"), "content": request} for call in unanswered]
    else:
        messages.append({"role": "user", "content": request})
    try:
        message = ask(messages, [FINDING_TOOL])
        answers = [call["function"].get("arguments") for call in message.get("tool_calls") or []]
        found = [_read_arguments(answer) for answer in [*answers, message.get("content")]]
    except Exception:  # noqa: BLE001 - whatever went wrong, the first finding is already in hand.
        return finding
    second = next((answer for answer in found if "badge" in answer or "level" in answer), {})
    level = str(second.get("level", finding["level"]))
    if level == "0":
        return second
    if not _same_org(str(finding.get("organization") or ""), str(second.get("organization") or "")):
        return finding
    if level == "1" and str(finding["level"]) != "1":
        return finding
    return {**finding, "badge": second.get("badge") or finding.get("badge")}


def _same_page_key(url: str) -> str:
    """Normalized host + path key for matching URLs across trailing slashes and www."""
    parts = urlsplit(unquote(url.strip()))
    return (parts.hostname or "").removeprefix("www.") + parts.path.rstrip("/")


def run_research(
    ask: Ask,
    search: Search,
    system_prompt: str,
    user_prompt: str,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Let the model search until it submits a draft finding.

    Returns the finding and the Exa passage text shown to the model for each page, by URL.
    """
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    pages: dict[str, str] = {}
    searches = 0
    for _ in range(MAX_TURNS):
        message = ask(messages, [SEARCH_TOOL, FINDING_TOOL])
        calls = message.get("tool_calls") or []
        messages.append({"role": "assistant", "content": message.get("content") or ""})
        if not calls:
            finding = _read_arguments(message.get("content"))
            if "level" in finding and searches:
                return _with_badge(ask, messages, [], finding), pages
            messages.append({"role": "user", "content": "Search first, then answer by calling submit_finding."})
            continue

        messages[-1]["tool_calls"] = calls
        for index, call in enumerate(calls):
            name = str(call["function"].get("name") or "")
            arguments = _read_arguments(call["function"].get("arguments"))
            if "level" in arguments:
                if searches:
                    return _with_badge(ask, messages, calls[index:], arguments), pages
                answer = "Search first. Call web_search before submit_finding."
            elif name.endswith("web_search") and arguments.get("query"):
                if searches < MAX_SEARCHES:
                    searches += 1
                    results = search(str(arguments["query"]))
                    for result in results:
                        shown = pages.get(result["url"])
                        pages[result["url"]] = f"{shown}\n...\n{result['text']}" if shown else result["text"]
                    answer = json.dumps(results, ensure_ascii=False)
                else:
                    answer = "No searches left. Call submit_finding with what you have."
            else:
                answer = f"There is no tool called {name}. Use web_search or submit_finding."
            messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": answer})
    raise ValueError("The model never submitted a finding.")
