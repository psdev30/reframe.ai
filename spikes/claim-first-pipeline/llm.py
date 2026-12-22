"""Shared pluggable LLM client for Reframe's Claim-First pipeline spike.

Supports:
- `groq` (default, $0 Free Tier, no card):
    - Stage 1: `openai/gpt-oss-20b` (`reasoning_effort="low"`)
    - Stage 2: `openai/gpt-oss-120b` (`reasoning_effort="low"`)
- `gemini` (fallback if a non-depleted AI Studio key is provided):
    - Stage 1: `gemini-3.5-flash-lite` (`thinkingLevel="MINIMAL"`)
    - Stage 2: `gemini-helium` (`thinkingLevel="LOW"`)
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Literal

LLMProvider = Literal["groq", "gemini"]

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

DEFAULT_MODELS: dict[LLMProvider, dict[str, str]] = {
    "groq": {
        "stage1": "openai/gpt-oss-20b",
        "stage2": "openai/gpt-oss-120b",
    },
    "gemini": {
        "stage1": "gemini-3.5-flash-lite",
        "stage2": "gemini-helium",
    },
}

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)


def default_model_for(provider: LLMProvider, stage: Literal["stage1", "stage2"]) -> str:
    return DEFAULT_MODELS[provider][stage]


def get_gemini_api_key() -> str:
    """Return GEMINI_LIVE_API_KEY if set, otherwise fall back to GEMINI_API_KEY."""
    return (
        os.environ.get("GEMINI_LIVE_API_KEY", "").strip()
        or os.environ.get("GEMINI_API_KEY", "").strip()
    )


def get_groq_api_key() -> str:
    return os.environ.get("GROQ_API_KEY", "").strip()


def gemini_endpoint(model: str) -> str:
    return f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def build_gemini_stage1_payload(prompt: str, thinking_level: str = "MINIMAL") -> dict[str, Any]:
    """Build Gemini 3.5+ Stage 1 payload (no deprecated temperature param)."""
    return {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "maxOutputTokens": 512,
            "thinkingConfig": {"thinkingLevel": thinking_level},
        },
    }


def build_gemini_stage2_payload(
    system_rules: str,
    user_prompt: str,
    thinking_level: str = "LOW",
) -> dict[str, Any]:
    """Build Gemini 4 Helium payload (no deprecated temperature param)."""
    return {
        "systemInstruction": {"parts": [{"text": system_rules}]},
        "contents": [{"parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "maxOutputTokens": 2048,
            "thinkingConfig": {"thinkingLevel": thinking_level},
        },
    }


def extract_gemini_text(payload: dict[str, Any]) -> str:
    """Extract final response text, skipping internal thought summary parts."""
    parts = payload["candidates"][0]["content"]["parts"]
    text_parts = [
        str(p.get("text", ""))
        for p in parts
        if isinstance(p, dict) and not p.get("thought", False) and "text" in p
    ]
    return "".join(text_parts).strip()


def build_groq_payload(
    model: str,
    system_prompt: str,
    user_prompt: str,
    max_completion_tokens: int = 1024,
    reasoning_effort: str = "low",
) -> dict[str, Any]:
    """Build Groq OpenAI-compatible JSON-mode payload.

    Avoids `reasoning_format="raw"` because Groq rejects it with JSON mode.
    Sets `reasoning_effort` (valid values: low/medium/high) for gpt-oss / qwen.
    """
    messages: list[dict[str, str]] = []
    if system_prompt.strip():
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_prompt})
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "response_format": {"type": "json_object"},
        "max_completion_tokens": max_completion_tokens,
    }
    low_model = model.lower()
    if "gpt-oss" in low_model or "qwen" in low_model:
        payload["reasoning_effort"] = reasoning_effort
    return payload


def parse_json_response(raw_text: str) -> dict[str, Any]:
    """Parse JSON string, stripping optional markdown code fences."""
    cleaned = raw_text.strip()
    m = _FENCE_RE.match(cleaned)
    if m:
        cleaned = m.group(1).strip()
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object from LLM, got {type(data).__name__}.")
    return data


class QuotaError(RuntimeError):
    """The provider refused because our allowance is used up for now."""


def post_json_with_retry(
    endpoint: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float = 25.0,
    label: str = "LLM",
    wait_for_quota: bool = True,
) -> dict[str, Any]:
    """POST JSON with bounded retry/backoff on HTTP 429/503 (respects Retry-After).

    Pass wait_for_quota=False when someone is waiting: the shortest wait outlasts a Reel.
    """
    body = json.dumps(payload).encode("utf-8")
    backoffs = (12.0, 25.0, 40.0, 55.0)
    merged_headers = {
        "Content-Type": "application/json",
        "User-Agent": "ReframeSpike/0.1 (contact@reframe.ai)",
        **headers,
    }
    last_exc: Exception | None = None
    for attempt in range(len(backoffs) + 1):
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers=merged_headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:350]
            error_type = QuotaError if exc.code == 429 else RuntimeError
            last_exc = error_type(f"{label} HTTP {exc.code}: {detail}")
            if wait_for_quota and exc.code in {429, 503} and attempt < len(backoffs):
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                wait_sec = backoffs[attempt]
                if retry_after:
                    try:
                        wait_sec = max(wait_sec, min(65.0, float(retry_after)))
                    except ValueError:
                        pass
                time.sleep(wait_sec)
                continue
            raise last_exc from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            last_exc = exc
            if wait_for_quota and attempt < len(backoffs):
                time.sleep(4.0)
                continue
            raise
    raise last_exc or RuntimeError(f"{label} request failed")


def call_groq_browser(
    model: str,
    system_prompt: str,
    user_prompt: str,
    answer_tool: dict[str, Any],
    wait_for_quota: bool = True,
) -> dict[str, Any]:
    """Let the model search and read the web, then return Groq's raw reply.

    Groq runs the searches itself. It rejects JSON mode together with tools, so the model
    answers by calling `answer_tool`.
    """
    api_key = get_groq_api_key()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set; required for llm_provider='groq'.")
    payload = build_groq_payload(model, system_prompt, user_prompt, max_completion_tokens=2048)
    del payload["response_format"]
    payload["tools"] = [{"type": "browser_search"}, answer_tool]

    def ask() -> dict[str, Any]:
        return post_json_with_retry(
            GROQ_CHAT_URL,
            payload,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=25.0,
            label=f"Groq browser ({model})",
            wait_for_quota=wait_for_quota,
        )

    try:
        return ask()
    except RuntimeError as exc:
        # Now and then the model calls a tool wrongly. A second try usually works.
        if "tool_use_failed" not in str(exc):
            raise
        return ask()


def call_llm_json(
    provider: LLMProvider,
    model: str | None,
    system_prompt: str,
    user_prompt: str,
    stage: Literal["stage1", "stage2"] = "stage1",
    wait_for_quota: bool = True,
) -> dict[str, Any]:
    """Call configured LLM provider and return parsed JSON object."""
    chosen_model = model or default_model_for(provider, stage)

    if provider == "groq":
        api_key = get_groq_api_key()
        if not api_key:
            raise RuntimeError("GROQ_API_KEY is not set; required for llm_provider='groq'.")
        max_tokens = 1024 if stage == "stage1" else 2048
        payload = build_groq_payload(
            model=chosen_model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_completion_tokens=max_tokens,
            reasoning_effort="low",
        )
        raw = post_json_with_retry(
            GROQ_CHAT_URL,
            payload,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=25.0,
            label=f"Groq {stage} ({chosen_model})",
            wait_for_quota=wait_for_quota,
        )
        content = raw["choices"][0]["message"]["content"]
        return parse_json_response(str(content or ""))

    if provider == "gemini":
        api_key = get_gemini_api_key()
        if not api_key:
            raise RuntimeError(
                "GEMINI_LIVE_API_KEY / GEMINI_API_KEY is not set; required for llm_provider='gemini'."
            )
        if stage == "stage1":
            combined = f"{system_prompt}\n\n{user_prompt}".strip() if system_prompt.strip() else user_prompt
            payload = build_gemini_stage1_payload(combined)
        else:
            payload = build_gemini_stage2_payload(system_prompt, user_prompt)
        raw = post_json_with_retry(
            gemini_endpoint(chosen_model),
            payload,
            headers={"x-goog-api-key": api_key},
            timeout=25.0,
            label=f"Gemini {stage} ({chosen_model})",
            wait_for_quota=wait_for_quota,
        )
        return parse_json_response(extract_gemini_text(raw))

    raise ValueError(f"Unsupported LLM provider: {provider}")
