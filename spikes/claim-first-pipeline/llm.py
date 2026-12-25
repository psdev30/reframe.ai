"""Shared pluggable LLM client for Reframe's Claim-First pipeline spike.

Supports:
- OpenRouter (explicit Stage 2 model ID, never an automatic backup)
- `gemini` (needs a key from a Google project without billing to be free):
    - Stage 1: `gemini-3.5-flash-lite` (`thinkingLevel="MINIMAL"`)
    - Stage 2: `gemini-3.5-flash-lite`
- `groq` ($0 Free Tier, no card):
    - Stage 1: `openai/gpt-oss-20b` (`reasoning_effort="low"`)
    - Stage 2: `openai/gpt-oss-120b` (`reasoning_effort="low"`)
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Literal

LLMProvider = Literal["groq", "gemini", "openrouter"]
OPENROUTER_BASE = "https://openrouter.ai/api/v1"
PROVIDERS: tuple[LLMProvider, ...] = ("gemini", "groq", "openrouter")

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"
USER_AGENT = "ReframeSpike/0.1 (contact@reframe.ai)"
GEMINI_CHAT_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

DEFAULT_MODELS: dict[LLMProvider, dict[str, str]] = {
    "groq": {
        "stage1": "openai/gpt-oss-20b",
        "stage2": "openai/gpt-oss-120b",
    },
    "gemini": {
        "stage1": "gemini-3.5-flash-lite",
        "stage2": "gemini-3.5-flash-lite",
    },
}

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)


def default_model_for(provider: LLMProvider, stage: Literal["stage1", "stage2"]) -> str:
    if provider == "openrouter":
        raise ValueError("OpenRouter requires an explicit model ID.")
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


class NetworkRefusedError(RuntimeError):
    """The provider does not serve the network we are on. A VPN can cause this."""


class KeyRefusedError(RuntimeError):
    """The provider does not accept our key."""


def _error_type(status: int, body: str) -> type[RuntimeError]:
    text = body.lower()
    if status in {402, 429}:
        return QuotaError
    if status == 403 and "network" in text:
        return NetworkRefusedError
    if status in {401, 403} or (status == 400 and "api key" in text):
        return KeyRefusedError
    return RuntimeError


def _is_unreadable_reply(status: int, body: str) -> bool:
    """True if the provider could not read the model's own reply, which may work the next time.

    Groq then sends HTTP 400 with the reply it could not read in `failed_generation`.
    """
    if status != 400:
        return False
    try:
        error = json.loads(body)["error"]
    except (ValueError, KeyError, TypeError):
        return False
    return isinstance(error, dict) and "failed_generation" in error


def post_json_with_retry(
    endpoint: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float = 25.0,
    label: str = "LLM",
    wait_for_quota: bool = True,
    usage: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """POST JSON with bounded retry/backoff on HTTP 429/503 (respects Retry-After).

    A reply from the model that the provider could not read is asked for once more, without waiting.

    Pass wait_for_quota=False when someone is waiting: the shortest wait outlasts a Reel.
    """
    body = json.dumps(payload).encode("utf-8")
    backoffs = (12.0, 25.0, 40.0, 55.0)
    merged_headers = {
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        **headers,
    }
    last_exc: Exception | None = None
    asked_again = False
    for attempt in range(len(backoffs) + 1):
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers=merged_headers,
            method="POST",
        )
        # Keep an empty entry for attempts without reported usage, including timeouts.
        if usage is not None:
            usage.append({})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                if usage is not None and isinstance(result.get("usage"), dict):
                    usage[-1] = result["usage"]
                return result
        except urllib.error.HTTPError as exc:
            answer = exc.read().decode("utf-8", errors="replace")
            if usage is not None:
                try:
                    reported = json.loads(answer).get("usage")
                    if isinstance(reported, dict):
                        usage[-1] = reported
                except (ValueError, AttributeError):
                    pass
            detail = answer[:350]
            last_exc = _error_type(exc.code, answer)(f"{label} HTTP {exc.code}: {detail}")
            if not asked_again and _is_unreadable_reply(exc.code, answer):
                asked_again = True
                continue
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


def provider_order(first: LLMProvider, allow_backup: bool) -> list[LLMProvider]:
    # OpenRouter may incur charges. Only an explicit primary can use it.
    backups = [p for p in ("gemini", "groq") if p != first] if allow_backup else []
    return [first, *backups]


def provider_key(provider: LLMProvider) -> str:
    if provider == "openrouter":
        return os.environ.get("OPENROUTER_API_KEY", "").strip()
    if provider == "gemini":
        return get_gemini_api_key()
    if provider == "groq":
        return get_groq_api_key()
    raise ValueError("Unknown provider")


def has_key(provider: LLMProvider) -> bool:
    return bool(provider_key(provider))


def check_service(provider: LLMProvider, timeout: float = 5.0) -> str:
    """Say whether a provider can be reached, without running inference. This uses no allowance.

    "reachable" does not mean that a lookup will work: Gemini also lists its models without credits.
    """
    if provider == "openrouter":
        url, headers = OPENROUTER_BASE + "/key", {"Authorization": f"Bearer {provider_key(provider)}"}
    elif provider == "groq":
        url, headers = GROQ_MODELS_URL, {"Authorization": f"Bearer {get_groq_api_key()}"}
    else:
        url, headers = GEMINI_MODELS_URL, {"x-goog-api-key": get_gemini_api_key()}
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
        with urllib.request.urlopen(request, timeout=timeout):
            return "reachable"
    except urllib.error.HTTPError as exc:
        kind = _error_type(exc.code, exc.read().decode("utf-8", errors="replace"))
        return {NetworkRefusedError: "network_refused", KeyRefusedError: "key_refused", QuotaError: "reachable"}.get(kind, "no_answer")
    except OSError:  # Includes timeouts and a missing connection.
        return "no_answer"


def chat_with_tools(
    provider: LLMProvider,
    model: str | None,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    wait_for_quota: bool = True,
    usage: list[dict[str, Any]] | None = None,
    isolate_route: bool = False,
) -> dict[str, Any]:
    """Send one turn of a conversation and return the model's message.

    All three providers accept OpenAI-compatible tool messages.
    """
    chosen_model = model or default_model_for(provider, "stage2")
    payload: dict[str, Any] = {
        "model": chosen_model,
        "messages": messages,
        "tools": tools,
    }
    if provider == "openrouter":
        if not has_key(provider):
            raise RuntimeError("Missing OpenRouter key")
        endpoint = OPENROUTER_BASE + "/chat/completions"
        payload["max_tokens"] = 2048
        if isolate_route:
            payload["provider"] = {"allow_fallbacks": False, "require_parameters": True}
    else:
        endpoint = GROQ_CHAT_URL if provider == "groq" else GEMINI_CHAT_URL
        payload.update(reasoning_effort="low", max_completion_tokens=2048)
    if provider == "groq":
        # Otherwise Groq throws the whole reply away when the model misnames a tool.
        payload["disable_tool_validation"] = True
    raw = post_json_with_retry(
        endpoint,
        payload,
        headers={"Authorization": f"Bearer {provider_key(provider)}"},
        timeout=12.0,
        label=f"{provider} ({chosen_model})",
        wait_for_quota=wait_for_quota,
        **({"usage": usage} if usage is not None else {}),
    )
    return raw["choices"][0]["message"]


def call_llm_json(
    provider: LLMProvider,
    model: str | None,
    system_prompt: str,
    user_prompt: str,
) -> dict[str, Any]:
    """Call configured LLM provider and return parsed JSON object (Stage 1)."""
    chosen_model = model or default_model_for(provider, "stage1")

    if provider == "groq":
        api_key = get_groq_api_key()
        if not api_key:
            raise RuntimeError("GROQ_API_KEY is not set; required for llm_provider='groq'.")
        payload = build_groq_payload(
            model=chosen_model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_completion_tokens=1024,
            reasoning_effort="low",
        )
        raw = post_json_with_retry(
            GROQ_CHAT_URL,
            payload,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=25.0,
            label=f"Groq stage1 ({chosen_model})",
        )
        content = raw["choices"][0]["message"]["content"]
        return parse_json_response(str(content or ""))

    if provider == "gemini":
        api_key = get_gemini_api_key()
        if not api_key:
            raise RuntimeError(
                "GEMINI_LIVE_API_KEY / GEMINI_API_KEY is not set; required for llm_provider='gemini'."
            )
        combined = f"{system_prompt}\n\n{user_prompt}".strip() if system_prompt.strip() else user_prompt
        payload = build_gemini_stage1_payload(combined)
        raw = post_json_with_retry(
            gemini_endpoint(chosen_model),
            payload,
            headers={"x-goog-api-key": api_key},
            timeout=25.0,
            label=f"Gemini stage1 ({chosen_model})",
        )
        return parse_json_response(extract_gemini_text(raw))

    raise ValueError(f"Unsupported LLM provider: {provider}")
