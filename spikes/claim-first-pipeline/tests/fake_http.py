"""Answers every httpx2 request, including the OpenAI SDK's, without a network."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import httpx2


def answering(reply: Callable[[httpx2.Request], httpx2.Response] | Any) -> Any:
    """Patch the transport under every client. `reply` is a response, an exception, or a function of the request."""

    def handle(_transport: httpx2.HTTPTransport, request: httpx2.Request) -> httpx2.Response:
        request.read()
        answer = reply(request) if callable(reply) else reply
        if isinstance(answer, Exception):
            raise answer
        answer.request = request
        return answer

    return patch.object(httpx2.HTTPTransport, "handle_request", handle)


def no_network() -> Any:
    return answering(AssertionError("This test must not use the network"))
