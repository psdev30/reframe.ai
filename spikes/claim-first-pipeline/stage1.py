"""Stage 1 on the server: is anything in this Reel worth looking up?

Four plain questions, in order: is it unserious, is it openly just an ad, is it making a claim or
trying to convince the viewer of something, and would it matter if it were wrong. Common-sense advice and plain news reports are skipped. Fixed code turns the
answers into yes or no, so the reason is always visible. The caption and speech go to the model only, and are never logged or stored.

The main model won a comparison on the owner's labelled clips (PRA-83, D104 and D105).
"""

from __future__ import annotations

import json
import time
from concurrent import futures
from concurrent.futures import ThreadPoolExecutor
from typing import Any, get_args

import llm
import monitoring
import research
# Safety limits far above any Reel, the same as for lookups, so the model reads all of it.
from schemas import MAX_CAPTION_CHARS, MAX_CLAIMS, MAX_SPEECH_CHARS, DomainType

# Without thinking first, and always at the same hosting company, as they were compared.
def _at(host: str) -> dict[str, Any]:
    return {"reasoning": {"enabled": False}, "provider": {"only": [host]}}


# Tried in this order: the main one, the same model at another company, then the runner-up. All are paid. There is no
# free model at the end (the owner's choice, D117): a failed check is better than a weaker answer.
MODELS: tuple[tuple[llm.LLMProvider, str, dict[str, Any]], ...] = (
    ("openrouter", "deepseek/deepseek-v4.1-flash-1214", _at("together")),
    ("openrouter", "deepseek/deepseek-v4.1-flash-1214", _at("deepinfra")),
    ("openrouter", "qwen/qwen4-35b-a3b", _at("primeintellect/fp8")),
)
TRY_SEC = 2.5  # Then the next one is asked. The last gets whatever is left of TOTAL_SEC.
TOTAL_SEC = 7.5  # The apps stop waiting after 8 (CLAIM_TIMEOUT_MS).
DOMAINS = tuple(d for d in get_args(DomainType) if d != "none")

PROMPT = f"""You watch Instagram Reels the way a sensible, relaxed viewer would. Return JSON only.
Rules:
- unserious: "yes" if it is a joke, satire, a skit or people just messing around, including made-up news told with a straight face and accounts known for it. "no" if the speaker means it, even in a funny or casual video.
- only_an_ad: "yes" if the post openly plugs a sponsor, or the speaker's own product, app, class or program by name, and everything it says ties back to that, including advice that leads into it. Viewers can already tell. "no" if nothing is plugged, if the plug has little to do with the video, if it is asking viewers to support a cause, or if it also makes a claim about something else.
- claims: a list of every separate thing the speaker claims or wants the viewer to believe or do. Go through the whole caption and speech and leave none out, including claims made in passing. Strongest first, at most 15 words each, up to {MAX_CLAIMS} (abstract, no copied sentences). Put claims that say the same thing together as one, and leave out small talk and what the speaker says about their own life, unless it is offered as proof. Keep how far each claim goes, such as what it is said to beat, cure or guarantee, or that it has no downside. Never tone it down or make it stronger. Use [] if there are none.
- claim_queries: one short neutral web search query for each claim in claims (same order and length), searching for the best primary evidence on it in your own words (never copy 5 or more consecutive words from the caption or speech). Use [] if claims is empty.
- pushing: is it trying to make a claim, or convince the viewer of anything? Judge the point of the whole Reel, not single sentences, and do not judge whether it is true.
  "claim": says something is true that a reasonable person might doubt or want to check.
  "convince": tries to win the viewer over to a belief, a side, a product, or the speaker's own method or business.
  "common_sense": ordinary advice that nearly everyone already agrees with, and nothing is being sold. A topic such as money or health does not make ordinary advice a claim.
  "report": simply tells viewers that something happened, such as a launch, a vote, a match result or a survey, the way a news bulletin would, whoever posts it. Use "claim" or "convince" instead if the speaker draws their own conclusion from it, takes a side, blames someone, gives viewers information to act on, on any topic, or tells a story a reasonable person would doubt.
  "neither": chat, stories, entertainment, everyday life, or someone sharing an opinion.
  Expressing an opinion is not the same as trying to convince anyone of it. Ask what the speaker wants from the viewer. If they are only saying what they think, feel or prefer, it is "neither", however strongly they say it. A statement of fact that could be checked is still a "claim", even if it starts with "I think".
  A sponsor or plug that has little to do with the video does not matter here. Judge what is being said.
- matters: go through each claim in the list. If someone believed it and it was wrong, would it matter, to the viewer or to the person it is about? "yes" if at least one of them could affect health, money, safety, politics or someone's reputation, or leave people misled about history, science, or real people, companies or events. Rumors about a real person matter, celebrities included, even with "allegedly". "no" if nobody is worse off, such as bragging or hype about a recipe, a favorite team or a nice place. These are examples, so judge anything else by the question itself.
- transcript_summary: up to 60 words summarizing the speaker's boldest claims first, then their reasoning, stance, and context, from the speech heard so far, paraphrased in your own words (never copy 5 or more consecutive words from the transcript; use "" if there is no speech).
- mentioned_entities: up to 4 specific proper nouns ONLY (named people, companies, products, agencies, or brands — never generic job titles or common nouns such as doctor, physician, coach, scientist, or company).
Answer with one JSON object with keys in this order: unserious, only_an_ad, claims, claim_queries, pushing, matters, domain ({", ".join(DOMAINS[:-1])} or {DOMAINS[-1]}), transcript_summary, mentioned_entities. Always include unserious, only_an_ad, claims, pushing and matters."""

_LOOK_UP = {"claim": "makes a claim", "convince": "trying to convince you"}
_SKIP = {"common_sense": "common-sense advice", "report": "just reporting news", "neither": "no claim"}


def _decide(answer: dict[str, Any]) -> tuple[bool, str]:
    """Yes or no, and why. Raises ValueError on an answer outside the choices we gave."""
    if answer.get("unserious") == "yes":
        return False, "not serious"
    pushing = answer.get("pushing")
    if answer.get("unserious") != "no" or answer.get("only_an_ad") not in {"yes", "no"} or not isinstance(pushing, str):
        raise ValueError("unusable answer")
    if answer["only_an_ad"] == "yes":
        return False, "openly an ad"
    if pushing in _LOOK_UP and answer.get("matters") == "no":
        return False, "claim doesn't matter"
    if pushing in _LOOK_UP:
        return True, _LOOK_UP[pushing]
    if pushing in _SKIP:
        return False, _SKIP[pushing]
    raise ValueError("unusable answer")


def _safe_queries(raw: Any, count: int, said: str) -> list[str]:
    """Aligned search queries for the kept claims, or [] if missing, mismatched, or copying the Reel."""
    if not isinstance(raw, list) or len(raw) < count:
        return []
    queries = [q.strip() if isinstance(q, str) else "" for q in raw[:count]]
    if len(queries) != count or any(not q for q in queries):
        return []
    if said and any(research.has_verbatim_overlap(q, said, 5) for q in queries):
        return []
    return queries


def _read(text: str, said: str = "") -> dict[str, Any]:
    answer = json.loads(text)
    if not isinstance(answer, dict):
        raise ValueError("unusable answer")
    questions = ("unserious", "only_an_ad", "pushing", "matters")
    monitoring.note(**{q: answer[q] for q in questions if isinstance(answer.get(q), str)})
    flagged, why = _decide(answer)
    if not flagged:
        return {"should_investigate": False, "why": why}
    claims, summary, names = (answer.get(k) for k in ("claims", "transcript_summary", "mentioned_entities"))
    if claims is None:
        claims = [answer.get("claim_query")]  # Older wordings asked for one, and saved answers still have it.
    claims = [c.strip() for c in claims if isinstance(c, str) and c.strip()][:MAX_CLAIMS] if isinstance(claims, list) else []
    if not claims:
        raise ValueError("unusable answer")
    return {
        "should_investigate": True,
        "why": why,
        "domain": answer.get("domain") if answer.get("domain") in DOMAINS else "general_claim",
        "claim_query": claims[0],  # The strongest. Only a starting point: the researcher goes through all of them.
        "claims": claims,
        "claim_queries": _safe_queries(answer.get("claim_queries"), len(claims), said),
        "transcript_summary": summary if isinstance(summary, str) else "",
        "mentioned_entities": [n for n in names if isinstance(n, str)][:4] if isinstance(names, list) else [],
    }


@monitoring.traced("chain", "claim check", outcome=lambda result: "yes" if result["should_investigate"] else "no",
                   reason=lambda result: result["why"],
                   takes=lambda given: {"handle": given["handle"], "name": given["name"]},
                   # Not the summary, which retells the speech.
                   gives=lambda result: {key: result.get(key) for key in ("claims", "claim_queries", "domain", "mentioned_entities")})
def judge(handle: str, name: str, caption: str, speech: str, *, allow_backup: bool = True) -> dict[str, Any]:
    """Raises if no model gave a usable answer, so that a failure is never mistaken for "no claim"."""
    said = f"{caption}\n{speech}".strip()
    messages = [
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": f"Handle: @{handle}\nName: {name}\nCaption: {caption[:MAX_CAPTION_CHARS]}"
                                    f"\nSpeech: {speech[:MAX_SPEECH_CHARS]}"},
    ]
    error: Exception = llm.KeyRefusedError("No key for the claim check.")
    tries = MODELS if allow_backup else MODELS[:1]
    give_up = time.monotonic() + TOTAL_SEC
    # In threads, because a call's own timeout starts again with every byte that a slow host sends.
    pool = ThreadPoolExecutor(max_workers=len(tries))
    try:
        for number, (provider, model, extra_body) in enumerate(tries, 1):
            if not llm.has_key(provider):
                continue
            left = give_up - time.monotonic()
            call = pool.submit(llm.chat_json, provider, model, messages, **({"extra_body": extra_body} if extra_body else {}))
            try:
                return _read(call.result(timeout=left if number == len(tries) else min(TRY_SEC, left)), said=said)
            except futures.TimeoutError:  # Python 3.10 does not count this one as an OSError.
                error = TimeoutError(f"{provider} ({model}) took too long")
            except (RuntimeError, OSError, ValueError) as exc:
                error = exc
        raise error
    finally:
        pool.shutdown(wait=False)
