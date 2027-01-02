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
from functools import lru_cache
from typing import Any, Literal

import httpx2
import openai

import monitoring
import sandbox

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

# Does all of Stage 2 (D148). Paid, so a caller has to choose OpenRouter to get it.
KIMI = "moonshotai/kimi-k3.2-flash"
# As each model was tested. `provider` is the hosting company.
MODEL_SETTINGS: dict[str, dict[str, Any]] = {KIMI: {"reasoning": {"effort": "low"}, "provider": {"only": ["moonshotai"]}}}

DEFAULT_MODELS: dict[LLMProvider, dict[str, str]] = {
    "groq": {
        "stage1": "openai/gpt-oss-20b",
        "stage2": "openai/gpt-oss-120b",
    },
    "gemini": {
        "stage1": "gemini-3.5-flash-lite",
        "stage2": "gemini-3.5-flash-lite",
    },
    "openrouter": {"stage1": KIMI, "stage2": KIMI},
}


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


class QuotaError(RuntimeError):
    """The provider refused because our allowance is used up for now."""


class CreditError(QuotaError):
    """A paid provider refused because the account is out of credit, or the key reached its own spending limit."""


class RateLimitError(QuotaError):
    """A paid provider refused because we sent too many requests in a short time."""


class NetworkRefusedError(RuntimeError):
    """The provider does not serve the network we are on. A VPN can cause this."""


class PaidModelError(RuntimeError):
    """Sandbox mode refused to call a model that is not on its free list."""


class KeyRefusedError(RuntimeError):
    """The provider does not accept our key."""


def _hit_spending_limit(body: str) -> bool:
    """OpenRouter also answers 403 once a key's limit is spent, and then names the limit in `limit_source`."""
    try:
        return bool(json.loads(body)["error"]["metadata"]["limit_source"])
    except (ValueError, KeyError, TypeError, RecursionError):
        return False


def _error_type(provider: LLMProvider, status: int, body: str) -> type[RuntimeError]:
    text = body.lower()
    if provider == "openrouter":
        if status == 402 or (status == 403 and _hit_spending_limit(body)):
            return CreditError
        if status == 429:
            return RateLimitError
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


def _complete(
    provider: LLMProvider,
    request: dict[str, Any],
    label: str,
    wait_for_quota: bool = True,
    usage: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Send a request through the SDK, with bounded waits on HTTP 429/503 (respects Retry-After).

    A reply from the model that the provider could not read is asked for once more, without waiting.

    Pass wait_for_quota=False when someone is waiting: the shortest wait outlasts a Reel.

    The SDK's own errors come out as RuntimeError, OSError or ValueError, which callers
    take as the sign to try the backup provider.
    """
    # Every model call goes through here, so this is what keeps sandbox off paid models.
    if sandbox.session is not None and not sandbox.is_free(provider, request["model"]):
        raise PaidModelError(f"{label} is not allowed in sandbox mode")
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
                step.call(request)
                try:
                    reply = client.chat.completions.create(**request, timeout=CHAT_TIMEOUT_SEC)
                except openai.APIStatusError as exc:  # Some failed calls are charged for.
                    step.usage(_reported_usage(exc.response.text))
                    raise
                step.call(request, reply)
                if isinstance(reply, openai.BaseModel):
                    step.usage(reply.to_dict(warnings=False).get("usage"), free=sandbox.session is not None)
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
                raise _error_type(provider, status, body)(f"{label} HTTP {status}: {body[:350]}") from exc
        except openai.APIConnectionError as exc:  # Includes timeouts.
            if not can_wait:
                kind = TimeoutError if isinstance(exc, openai.APITimeoutError) else ConnectionError
                raise kind(f"{label}: {exc}") from exc
            time.sleep(4.0)
        except openai.OpenAIError as exc:
            raise RuntimeError(f"{label}: {exc}") from exc
        else:
            if not isinstance(reply, openai.BaseModel):
                raise ValueError(f"{label} did not answer with JSON")
            # As the provider sent it, with extras such as Gemini's thought signatures.
            result = reply.to_dict(warnings=False)
            if usage is not None and isinstance(result.get("usage"), dict):
                usage[-1] = result["usage"]
            return result
        attempt += 1


def provider_order(first: LLMProvider, allow_backup: bool) -> list[LLMProvider]:
    # OpenRouter may incur charges. Only an explicit primary can use it. It gets no free backup either, because
    # their answers were only ever tested with a verifier (D148).
    backups = [p for p in ("gemini", "groq") if p != first] if allow_backup and first != "openrouter" else []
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
    if sandbox.session is not None and provider not in sandbox.FREE_MODELS:
        return False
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
    kind = _error_type(provider, response.status_code, response.text)
    if issubclass(kind, QuotaError):
        return "reachable"
    return {NetworkRefusedError: "network_refused", KeyRefusedError: "key_refused"}.get(kind, "no_answer")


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
    if not has_key(provider):
        raise RuntimeError(f"Missing {provider} key")
    chosen_model = model or default_model_for(provider, "stage2")
    request: dict[str, Any] = {"model": chosen_model, "messages": messages, "tools": tools}
    # `extra_body` carries settings that are not part of OpenAI's own API.
    if provider == "openrouter":
        request["max_tokens"] = 2048
        if chosen_model in MODEL_SETTINGS:
            request["extra_body"] = MODEL_SETTINGS[chosen_model]
        if isolate_route:
            request["extra_body"] = {"provider": {"allow_fallbacks": False, "require_parameters": True}}
    else:
        request.update(reasoning_effort="low", max_completion_tokens=2048)
    if provider == "groq":
        # Otherwise Groq throws the whole reply away when the model misnames a tool.
        request["extra_body"] = {"disable_tool_validation": True}
    result = _complete(provider, request, f"{provider} ({chosen_model})", wait_for_quota, usage)
    if not result.get("choices"):
        raise ValueError(f"{provider} ({chosen_model}) sent no answer")
    return result["choices"][0]["message"]


def chat_json(provider: LLMProvider, model: str, messages: list[dict[str, Any]],
              extra_body: dict[str, Any] | None = None) -> str:
    """One short answer as JSON text. Never waits for allowance: someone is watching.

    `extra_body` carries settings that are not part of OpenAI's own API. Its `reasoning` replaces low effort."""
    request: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0, "reasoning_effort": "low",
               "max_completion_tokens": 900, "response_format": {"type": "json_object"}}
    extra_body = extra_body or (MODEL_SETTINGS.get(model) if provider == "openrouter" else None)
    if extra_body:
        request["extra_body"] = extra_body
        if "reasoning" in extra_body:
            del request["reasoning_effort"]
    result = _complete(provider, request, f"{provider} ({model})", wait_for_quota=False)
    if not result.get("choices"):
        raise ValueError(f"{provider} ({model}) sent no answer")
    return result["choices"][0]["message"].get("content") or ""
