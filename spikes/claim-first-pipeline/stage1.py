"""Stage 1 on the server: is anything in this Reel worth looking up?

Three plain questions, in order: is it a joke, what kind of statement is it, and what could go
wrong for someone who believes it. Fixed code turns the answers into yes or no, so the reason is
always visible. The caption and speech go to the model only, and are never logged or stored.

Placeholder models: tried on 87 dev clips with unconfirmed labels, not properly compared yet (PRA-81).
"""

from __future__ import annotations

import json
from typing import Any, get_args

import llm
from schemas import DomainType

# Tried in this order. The first is the main one; the others step in when it fails or is used up.
MODELS: tuple[tuple[llm.LLMProvider, str], ...] = (
    ("groq", "openai/gpt-oss-safeguard-20b"),
    ("groq", "openai/gpt-oss-20b"),
    ("gemini", "gemini-3.5-flash-lite"),
)
DOMAINS = tuple(d for d in get_args(DomainType) if d != "none")

PROMPT = f"""You classify Instagram Reels for Reframe. Return JSON only.
Rules:
- joke: "yes" if this is comedy, a skit, parody or satire, including made-up news told with a straight face and accounts known for it. "no" if the speaker means what they say, even in a funny or casual video.
- claim_query: at most 10 words, the main thing the speaker claims, argues or recommends (abstract, no copied sentences).
- kind: what claim_query is. "fact" (says how something is, works or happened), "advice" (tells people what to do), "product" (recommends a product, brand or treatment), "stance" (takes a side on politics, law, a company or a public issue), "taste" (personal preference, ranking or prediction) or "everyday" (personal life, chat, music, sports talk). Do not judge whether it is true.
- could_affect: for a fact or advice, what a viewer who believes it could get wrong: "health", "money", "safety", "voting" (politics, laws or public issues) or "reputation" (what people think of a real person, company or event). "nothing" if believing it does no real harm.
- transcript_summary: up to 60 words summarizing the speaker's reasoning, stance, and context from the speech heard so far, paraphrased in your own words (never copy 5 or more consecutive words from the transcript; use "" if there is no speech).
- mentioned_entities: up to 4 specific proper nouns ONLY (named people, companies, products, agencies, or brands — never generic job titles or common nouns such as doctor, physician, coach, scientist, or company).
Answer with one JSON object with keys in this order: joke, claim_query, kind, could_affect, domain ({", ".join(DOMAINS[:-1])} or {DOMAINS[-1]}), transcript_summary, mentioned_entities. Always include joke, claim_query and kind."""

MAX_CAPTION_CHARS, MAX_SPEECH_CHARS = 400, 1500
_AFFECTS = ("health", "money", "safety", "voting", "reputation")
_ALWAYS = {"product": "recommends a product", "stance": "takes a side"}
_NEVER = {"taste": "personal taste", "everyday": "everyday life"}
_IF_IT_MATTERS = {"fact": "a fact", "advice": "advice"}


def _decide(answer: dict[str, Any]) -> tuple[bool, str]:
    """Yes or no, and why. Raises ValueError on an answer outside the choices we gave."""
    if answer.get("joke") == "yes":
        return False, "a joke"
    kind, affects = answer.get("kind"), answer.get("could_affect")
    if answer.get("joke") != "no" or not isinstance(kind, str):
        raise ValueError("unusable answer")
    if kind in _NEVER:
        return False, _NEVER[kind]
    if kind in _ALWAYS:
        return True, _ALWAYS[kind]
    if kind in _IF_IT_MATTERS and affects == "nothing":
        return False, f"{_IF_IT_MATTERS[kind]} that does no harm if wrong"
    if kind in _IF_IT_MATTERS and affects in _AFFECTS:
        return True, f"{_IF_IT_MATTERS[kind]} that could affect {affects}"
    raise ValueError("unusable answer")


def _read(text: str) -> dict[str, Any]:
    answer = json.loads(text)
    if not isinstance(answer, dict):
        raise ValueError("unusable answer")
    flagged, why = _decide(answer)
    if not flagged:
        return {"should_investigate": False, "why": why}
    claim, summary, names = (answer.get(k) for k in ("claim_query", "transcript_summary", "mentioned_entities"))
    if not isinstance(claim, str) or not claim.strip():
        raise ValueError("unusable answer")
    return {
        "should_investigate": True,
        "why": why,
        "domain": answer.get("domain") if answer.get("domain") in DOMAINS else "general_claim",
        "claim_query": claim,
        "transcript_summary": summary if isinstance(summary, str) else "",
        "mentioned_entities": [n for n in names if isinstance(n, str)][:4] if isinstance(names, list) else [],
    }


def judge(handle: str, name: str, caption: str, speech: str, *, allow_backup: bool = True) -> dict[str, Any]:
    """Raises if no model gave a usable answer, so that a failure is never mistaken for "no claim"."""
    messages = [
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": f"Handle: @{handle}\nName: {name}\nCaption: {caption[:MAX_CAPTION_CHARS]}"
                                    f"\nSpeech: {speech[:MAX_SPEECH_CHARS]}"},
    ]
    error: Exception = llm.KeyRefusedError("No key for the claim check.")
    for provider, model in MODELS if allow_backup else MODELS[:1]:
        if not llm.has_key(provider):
            continue
        try:
            return _read(llm.chat_json(provider, model, messages))
        except (RuntimeError, OSError, ValueError) as exc:
            error = exc
    raise error
