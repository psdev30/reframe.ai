"""Runs pretend claim checks and lookups with Langfuse's real package and prints everything it would send.

A separate program, because the package changes the whole process. test_monitoring.py runs it.
"""

from __future__ import annotations

import json
import os
import socket
import sys
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import UUID

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1]), str(Path(__file__).parents[3] / "mvp/server")]
os.environ.update(LANGFUSE_PUBLIC_KEY="pk-lf-0", LANGFUSE_SECRET_KEY="sk-lf-0", LANGFUSE_BASE_URL="http://127.0.0.1:9",
                  GEMINI_API_KEY="KEYGEMINI", GROQ_API_KEY="KEYGROQ", OPENROUTER_API_KEY="KEYOPENROUTER",
                  EXA_API_KEY="KEYEXA")
os.environ.pop("GEMINI_LIVE_API_KEY", None)

import httpx2  # noqa: E402
import langfuse  # noqa: E402
from fake_http import answering  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402

import app  # noqa: E402
import monitoring  # noqa: E402
import stage1  # noqa: E402
import verifier  # noqa: E402
import web_search  # noqa: E402
from schemas import Stage1TriageOutput, Stage2Verdict  # noqa: E402

PAGE = "https://example.org/SECRET-page?q=SECRET"
HEARD = "PRIVATEA PRIVATEB PRIVATEC PRIVATED PRIVATEE PRIVATEF"  # Words from the Reel, which the pretend model copies.
USAGE = {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18, "cost": 0.0002,
         "prompt_tokens_details": {"cached_tokens": 4}, "completion_tokens_details": {"reasoning_tokens": 2}}
VISIT = UUID("5f0c8a52-3f0e-4c0b-9b8e-0d5a4c1f7e21")  # One viewing of a Reel, from the first check to the lookup.


def model_turn(request: httpx2.Request) -> httpx2.Response:
    body = json.loads(request.content)
    if "tools" not in body:
        system, user = (m["content"] for m in body["messages"])
        if system != stage1.PROMPT:  # The question of how closely the tie fits the claim.
            answer = {"claim": 1, "gain": "a clinic", "next_step": HEARD, "strength": "background" if "loose" in user else "direct"}
        else:
            answer = {"unserious": "SECRET" if "unusable" in user else "no", "only_an_ad": "no",
                      "claim_query": "SECRET claim", "pushing": "neither" if "chat" in user else "claim", "matters": "SECRET",
                      "transcript_summary": "PRIVATEG summary", "mentioned_entities": ["SECRET entity"]}
        return httpx2.Response(200, json={
            "id": "1", "object": "chat.completion", "created": 1, "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": json.dumps(answer)}}],
            "usage": USAGE})
    tools = [t["function"]["name"] for t in body["tools"]]
    used_a_tool = any(m["role"] == "tool" for m in body["messages"])
    if "submit_claim_context" in tools and request.url.host != "api.groq.com":
        return httpx2.Response(429, json={"error": {"message": "SECRET error"}})
    if "submit_verification" in tools:
        name, arguments = ("submit_verification", {"details": [{"words": "x", "proof": "x"}], "supported": True, "reason": "SECRET reason", "verified_urls": [PAGE]})
        if not used_a_tool:
            name, arguments = "search_page", {"url": PAGE}
    elif not used_a_tool:
        name, arguments = "web_search", {"query": "SECRET query"}
    elif "submit_claim_context" in tools:
        name, arguments = "submit_claim_context", {"decision": "no_note_needed", "main_point": "SECRET point"}
    else:
        name, arguments = "submit_finding", {
            "level": 2, "badge": "SECRET badge", "takeaway": f"SECRET takeaway, said {HEARD}", "identity_resolved": True,
            "gate2_relevant": True, "tie_category": "paid_sponsorship", "receipts": [{"url": PAGE, "title": "SECRET"}],
        }
    message = {"role": "assistant", "content": "SECRET reply", "tool_calls": [
        {"id": "1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}]}
    return httpx2.Response(200, json={
        "id": "1", "object": "chat.completion", "created": 1, "model": body["model"],
        "choices": [{"index": 0, "finish_reason": "tool_calls", "message": message}],
        "usage": USAGE})


def web(request: httpx2.Request) -> httpx2.Response:
    if not request.url.path.endswith("/chat/completions"):
        return httpx2.Response(200, headers={"Content-Type": "text/html"}, content=b"<p>SECRET page text</p>")
    return model_turn(request)


def main() -> None:
    outbox = InMemorySpanExporter()  # Nothing leaves this program.
    with patch.object(langfuse, "Langfuse", partial(langfuse.Langfuse, span_exporter=outbox)):
        assert monitoring.start(), "Langfuse did not start"
    sent: dict[str, list[dict[str, Any]]] = {}

    def record(name: str) -> None:
        monitoring._langfuse.flush()
        sent[name] = [json.loads(span.to_json()) for span in outbox.get_finished_spans()]
        outbox.clear()

    def look_up(claim: str) -> Stage2Verdict:
        return app._investigate(Stage1TriageOutput(
            should_investigate=True, trigger_reason="claim_detected", trigger_time_sec=1, handle="SECRET_handle",
            display_name="SECRET name", is_ad=False, in_post_brand=None, domain="health_pharma",
            claim_query=claim, caption="PRIVATEH " + HEARD, speech=HEARD, mentioned_entities=["SECRET entity"], latency_ms=1, visit=VISIT if claim == "SECRET claim" else None,
            seconds_in=16 if claim == "SECRET claim" else None), config)

    # The free models with a verifier, because that setup has the most steps.
    config = app.ServerConfig(no_cache=True, log_requests=False, llm_provider="gemini", verify=True)
    address = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
    found = SimpleNamespace(results=[SimpleNamespace(url=PAGE, title="SECRET", highlights=["SECRET text"])],
                            cost_dollars=SimpleNamespace(total=0.004))
    levels, statuses = {}, {}
    with (answering(web), patch.object(web_search.Exa, "search", return_value=found),
          patch.object(verifier.socket, "getaddrinfo", return_value=address),
          patch.object(verifier, "getproxies", return_value={})):
        for name, claim in {"lookup": "SECRET claim", "loose": "SECRET loose claim"}.items():
            levels[name] = look_up(claim).level
            record(name)
        for name, speech in {"yes": f"{HEARD} PRIVATEI", "no": "PRIVATEI chat", "failed": "PRIVATEI unusable"}.items():
            reel = app.Reel(handle="SECRET_handle", name="SECRET name", caption=f"PRIVATEH {HEARD}", speech=speech,
                            visit=VISIT if name != "failed" else None, seconds_in={"yes": 15, "no": 4}.get(name))
            statuses[name] = app._check_claim(reel, config)[0]
            record(name)
    print(json.dumps({"levels": levels, "statuses": statuses, "sent": sent}), flush=True)
    os._exit(0)  # Skips Langfuse's own work on the way out.


main()
