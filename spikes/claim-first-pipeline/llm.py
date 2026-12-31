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
import time
from collections.abc import Callable
from functools import lru_cache
from types import SimpleNamespace
from typing import Any, Literal

import httpx2
import openai

import monitoring

LLMProvider = Literal["groq", "gemini", "openrouter"]
CHAT_TIMEOUT_SEC = 12.0  # Someone is watching. grade_clips.py --patient raises it.
OPENROUTER_BASE = "https://openrouter.ai/api/v1"
PROVIDERS: tuple[LLMProvider, ...] = ("gemini", "groq", "openrouter")

GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"
USER_AGENT = "ReframeSpike/0.1 (contact@reframe.ai)"
# All three speak OpenAI's format, so one SDK serves them all.
BASE_URLS: dict[LLMProvider, str] = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "groq": "https://api.groq.com/openai/v1/",
    "openrouter": OPENROUTER_BASE + "/",
}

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


@lru_cache(maxsize=8)
def _client(provider: LLMProvider, key: str) -> openai.OpenAI:
    """One client per provider, so that calls reuse its connections."""
    return openai.OpenAI(
        api_key=key,
        base_url=BASE_URLS[provider],
        max_retries=0,  # _complete decides, because a live lookup must not wait.
        default_headers={
            "User-Agent": USER_AGENT,
            # The SDK would otherwise send these settings, meant for OpenAI, to other companies.
            "OpenAI-Organization": openai.Omit(),
            "OpenAI-Project": openai.Omit(),
        },
    )


def _reported_usage(body: str) -> dict[str, Any]:
    try:
        usage = json.loads(body).get("usage")
    except (ValueError, AttributeError, RecursionError):
        return {}
    return usage if isinstance(usage, dict) else {}


def _consume_stream(stream: Any, on_tool_args: Callable[[str, str], None]) -> dict[str, Any]:
    """Assemble an OpenAI SSE chat-completion stream into the same dict shape as a non-streamed reply."""
    role = "assistant"
    content_parts: list[str] = []
    tool_calls: dict[int, dict[str, Any]] = {}
    usage_dict: dict[str, Any] | None = None
    saw_choice = False
    for chunk in stream:
        data = chunk.to_dict(warnings=False) if hasattr(chunk, "to_dict") else (chunk if isinstance(chunk, dict) else {})
        if isinstance(data.get("usage"), dict):
            usage_dict = data["usage"]
        choices = data.get("choices") or []
        if not choices:
            continue
        saw_choice = True
        delta = choices[0].get("delta") or {}
        if delta.get("role"):
            role = delta["role"]
        if delta.get("content"):
            content_parts.append(delta["content"])
        for tc in delta.get("tool_calls") or []:
            idx = int(tc.get("index", 0))
            slot = tool_calls.setdefault(idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
            if tc.get("id"):
                slot["id"] = tc["id"]
            if tc.get("type"):
                slot["type"] = tc["type"]
            for extra_key, extra_val in tc.items():
                if extra_key not in ("index", "id", "type", "function") and extra_val is not None:
                    slot[extra_key] = extra_val
            fn = tc.get("function") or {}
            if fn.get("name"):
                slot["function"]["name"] += fn["name"]
            if fn.get("arguments"):
                slot["function"]["arguments"] += fn["arguments"]
                if slot["function"]["name"]:
                    on_tool_args(slot["function"]["name"], slot["function"]["arguments"])
    if not saw_choice:
        return {"choices": []}
    message: dict[str, Any] = {"role": role, "content": "".join(content_parts) or None}
    if tool_calls:
        message["tool_calls"] = [tool_calls[i] for i in sorted(tool_calls)]
    result: dict[str, Any] = {"choices": [{"message": message}]}
    if usage_dict is not None:
        result["usage"] = usage_dict
    return result


def _complete(
    provider: LLMProvider,
    request: dict[str, Any],
    label: str,
    wait_for_quota: bool = True,
    usage: list[dict[str, Any]] | None = None,
    on_tool_args: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    """Send a request through the SDK, with bounded waits on HTTP 429/503 (respects Retry-After).

    A reply from the model that the provider could not read is asked for once more, without waiting.

    Pass wait_for_quota=False when someone is waiting: the shortest wait outlasts a Reel.

    The SDK's own errors come out as RuntimeError, OSError or ValueError, which callers
    take as the sign to try the backup provider.
    """
    client = _client(provider, provider_key(provider))
    backoffs = (12.0, 25.0, 40.0, 55.0)
    asked_again = False
    attempt = 0
    while True:
        can_wait = wait_for_quota and attempt < len(backoffs)
        # Keep an empty entry for attempts without reported usage, including timeouts.
        if usage is not None:
            usage.append({})
        try:
            with monitoring.step("generation", "model call", model=request["model"], provider=provider,
                                 prompt=monitoring.prompt_version(request["messages"])) as step:
                if on_tool_args is not None:
                    stream_req = {**request, "stream": True, "stream_options": {"include_usage": True}}
                    with client.chat.completions.create(**stream_req, timeout=CHAT_TIMEOUT_SEC) as reply_stream:
                        content_type = getattr(getattr(reply_stream, "response", None), "headers", {}).get("content-type", "")
                        if "text/event-stream" in content_type.lower():
                            result = _consume_stream(reply_stream, on_tool_args)
                        else:
                            resp = getattr(reply_stream, "response", None)
                            if resp is not None:
                                resp.read()
                                raw = resp.json()
                            else:
                                raw = None
                            if not isinstance(raw, dict):
                                raise ValueError(f"{label} did not answer with JSON")
                            result = raw
                    usage_obj = result.get("usage")
                    step.tokens(SimpleNamespace(**usage_obj) if isinstance(usage_obj, dict) else usage_obj)
                else:
                    reply = client.chat.completions.create(**request, timeout=CHAT_TIMEOUT_SEC)
                    step.tokens(getattr(reply, "usage", None))
                    if not isinstance(reply, openai.BaseModel):
                        raise ValueError(f"{label} did not answer with JSON")
                    # As the provider sent it, with extras such as Gemini's thought signatures.
                    result = reply.to_dict(warnings=False)
        except openai.APIStatusError as exc:
            status, body = exc.status_code, exc.response.text
            if usage is not None:
                usage[-1] = _reported_usage(body)
            if not asked_again and _is_unreadable_reply(status, body):
                asked_again = True
            elif can_wait and status in {429, 503}:
                try:
                    asked_wait = min(65.0, float(exc.response.headers.get("Retry-After", 0)))
                except ValueError:
                    asked_wait = 0.0
                time.sleep(max(backoffs[attempt], asked_wait))
            else:
                raise _error_type(status, body)(f"{label} HTTP {status}: {body[:350]}") from exc
        except openai.APIConnectionError as exc:  # Includes timeouts.
            if not can_wait:
                kind = TimeoutError if isinstance(exc, openai.APITimeoutError) else ConnectionError
                raise kind(f"{label}: {exc}") from exc
            time.sleep(4.0)
        except openai.OpenAIError as exc:
            raise RuntimeError(f"{label}: {exc}") from exc
        else:
            if usage is not None and isinstance(result.get("usage"), dict):
                usage[-1] = result["usage"]
            return result
        attempt += 1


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
        response = httpx2.get(url, headers={"User-Agent": USER_AGENT, **headers}, timeout=timeout, follow_redirects=True)
    except httpx2.HTTPError:  # Includes timeouts and a missing connection.
        return "no_answer"
    if response.is_success:
        return "reachable"
    kind = _error_type(response.status_code, response.text)
    return {NetworkRefusedError: "network_refused", KeyRefusedError: "key_refused", QuotaError: "reachable"}.get(kind, "no_answer")


def chat_with_tools(
    provider: LLMProvider,
    model: str | None,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    wait_for_quota: bool = True,
    usage: list[dict[str, Any]] | None = None,
    isolate_route: bool = False,
    on_tool_args: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    """Send one turn of a conversation and return the model's message.

    All three providers accept OpenAI-compatible tool messages.
    """
    if not has_key(provider):
        raise RuntimeError(f"Missing {provider} key")
    chosen_model = model or default_model_for(provider, "stage2")
    request: dict[str, Any] = {"model": chosen_model, "messages": messages, "tools": tools}
    # `extra_body` carries settings that are not part of OpenAI's own API.
    if provider == "openrouter":
        request["max_tokens"] = 2048
        if isolate_route:
            request["extra_body"] = {"provider": {"allow_fallbacks": False, "require_parameters": True}}
    else:
        request.update(reasoning_effort="low", max_completion_tokens=2048)
    if provider == "groq":
        # Otherwise Groq throws the whole reply away when the model misnames a tool.
        request["extra_body"] = {"disable_tool_validation": True}
    result = _complete(provider, request, f"{provider} ({chosen_model})", wait_for_quota, usage, on_tool_args=on_tool_args)
    if not result.get("choices"):
        raise ValueError(f"{provider} ({chosen_model}) sent no answer")
    return result["choices"][0]["message"]


def chat_json(provider: LLMProvider, model: str, messages: list[dict[str, Any]],
              extra_body: dict[str, Any] | None = None) -> str:
    """One short answer as JSON text. Never waits for allowance: someone is watching.

    `extra_body` carries settings that are not part of OpenAI's own API. Its `reasoning` replaces low effort."""
    request: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0, "reasoning_effort": "low",
               "max_completion_tokens": 900, "response_format": {"type": "json_object"}}
    if extra_body:
        request["extra_body"] = extra_body
        if "reasoning" in extra_body:
            del request["reasoning_effort"]
    result = _complete(provider, request, f"{provider} ({model})", wait_for_quota=False)
    if not result.get("choices"):
        raise ValueError(f"{provider} ({model}) sent no answer")
    return result["choices"][0]["message"].get("content") or ""
