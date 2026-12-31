"""The OpenAI SDK sends our model calls. These check what goes out and how failures come back."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import llm  # noqa: E402
from fake_http import answering, no_network  # noqa: E402

KEYS = {"GROQ_API_KEY": "groq-k", "GEMINI_API_KEY": "gemini-k", "OPENROUTER_API_KEY": "router-k"}
OK = {"choices": [{"message": {"role": "assistant", "content": "hi"}}]}
UNREADABLE = (400, {"error": {"message": "x", "code": "output_parse_failed", "failed_generation": "We have " + "x" * 600}})


class ModelClientTests(unittest.TestCase):
    def chat(self, *replies, provider="groq", env=None, messages=None, **options):
        self.sent, waiting = [], list(replies)

        def server(request):
            self.sent.append(request)
            answer = waiting.pop(0)
            if isinstance(answer, (Exception, httpx2.Response)):
                return answer
            status, body = answer if isinstance(answer, tuple) else (200, answer)
            return httpx2.Response(status, **({"text": body} if isinstance(body, str) else {"json": body}))

        model = "vendor/model" if provider == "openrouter" else None
        with patch.dict("os.environ", {**KEYS, **(env or {})}, clear=True), answering(server), \
             patch.object(llm.time, "sleep") as self.sleep:
            return llm.chat_with_tools(provider, model, messages or [], [], **{"wait_for_quota": False, **options})

    def body(self, index=0):
        return json.loads(self.sent[index].content)

    def test_each_provider_gets_its_own_address_and_key(self):
        for provider, url, key in (
            ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "gemini-k"),
            ("groq", "https://api.groq.com/openai/v1/chat/completions", "groq-k"),
            ("openrouter", "https://openrouter.ai/api/v1/chat/completions", "router-k"),
        ):
            self.chat(OK, provider=provider)
            self.assertEqual(str(self.sent[0].url), url)
            self.assertEqual(self.sent[0].headers["authorization"], f"Bearer {key}")

    def test_openai_settings_on_the_computer_do_not_leak_to_other_providers(self):
        self.chat(OK, env={"OPENAI_API_KEY": "secret-openai", "OPENAI_ORG_ID": "org-1", "OPENAI_PROJECT_ID": "proj-1",
                           "OPENAI_BASE_URL": "https://elsewhere.test/v1"})
        self.assertEqual(self.sent[0].url.host, "api.groq.com")
        sent = str(self.sent[0].headers.raw)
        for value in ("secret-openai", "org-1", "proj-1"):
            self.assertNotIn(value, sent)

    def test_only_groq_gets_its_tool_setting(self):
        for provider in ("groq", "gemini", "openrouter"):
            self.chat(OK, provider=provider)
            self.assertEqual(self.body().get("disable_tool_validation"), True if provider == "groq" else None)

    def test_an_isolated_route_reaches_openrouter(self):
        self.chat(OK, provider="openrouter", isolate_route=True)
        self.assertEqual(self.body()["provider"], {"allow_fallbacks": False, "require_parameters": True})

    def test_a_short_answer_can_turn_thinking_off(self):
        def server(request):
            self.sent = [request]
            return httpx2.Response(200, json=OK)

        for extra, effort in ((None, "low"), ({"reasoning": {"enabled": False}, "provider": {"only": ["x"]}}, None)):
            with patch.dict("os.environ", KEYS, clear=True), answering(server):
                self.assertEqual(llm.chat_json("openrouter", "vendor/model", [], extra_body=extra), "hi")
            self.assertEqual(self.body().get("reasoning_effort"), effort)
            for key, value in (extra or {}).items():
                self.assertEqual(self.body()[key], value)

    def test_provider_extras_survive_the_round_trip(self):
        # Gemini needs its thought signature back on the next turn.
        message = {"role": "assistant", "content": None, "tool_calls": [{
            "id": "c1", "type": "function", "function": {"name": "web_search", "arguments": "{}"},
            "extra_content": {"google": {"thought_signature": "sig"}}}]}
        reply = self.chat({"choices": [{"message": message}]}, provider="gemini")
        self.assertEqual(reply, message)
        history = [reply, {"role": "tool", "tool_call_id": "c1", "content": "[]"}]
        self.chat(OK, provider="gemini", messages=history)
        self.assertEqual(self.body()["messages"], history)

    def test_a_live_lookup_never_waits_or_repeats_a_rate_limit(self):
        for reply, kind in (((429, {}), llm.QuotaError), ((429, "[" * 200_000), llm.QuotaError),
                            ((402, {}), llm.QuotaError), ((503, {}), RuntimeError), ((500, UNREADABLE[1]), RuntimeError)):
            with self.assertRaises(kind):
                self.chat(reply, OK)
            self.assertEqual(len(self.sent), 1)
            self.sleep.assert_not_called()

    def test_the_time_limit_can_change_while_running(self):
        # grade_clips.py --patient raises it after earlier calls may have made the client.
        self.chat(OK)
        self.assertEqual(self.sent[0].extensions["timeout"]["read"], 12.0)
        with patch.object(llm, "CHAT_TIMEOUT_SEC", 90.0):
            self.chat(OK)
        self.assertEqual(self.sent[0].extensions["timeout"]["read"], 90.0)

    def test_an_evaluation_waits_out_a_rate_limit(self):
        busy = httpx2.Response(429, headers={"Retry-After": "30"}, json={})
        usage = []
        self.chat(busy, {**OK, "usage": {"cost": 0.02}}, wait_for_quota=True, usage=usage)
        self.sleep.assert_called_once_with(30.0)
        self.assertEqual(usage, [{}, {"cost": 0.02}])

    def test_an_unreadable_reply_is_asked_for_again_once_without_waiting(self):
        for wait in (False, True):
            self.assertEqual(self.chat(UNREADABLE, OK, wait_for_quota=wait)["content"], "hi")
            self.assertEqual(self.body(0), self.body(1))
            self.sleep.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "output_parse_failed"):
                self.chat(UNREADABLE, UNREADABLE, OK, wait_for_quota=wait)
            self.assertEqual(len(self.sent), 2)
        with self.assertRaises(llm.QuotaError):
            self.chat(UNREADABLE, (429, {}), OK)

    def test_other_bad_requests_are_not_repeated(self):
        for body in ({"error": {"message": "See 'failed_generation'"}}, [{"error": {"message": "bad"}}],
                     {"error": "failed_generation"}, "not json", "", "null"):
            with self.assertRaises(RuntimeError):
                self.chat((400, body), OK)
            self.assertEqual(len(self.sent), 1, body)

    def test_says_what_kind_of_refusal_it_was(self):
        for reply, kind in (
            ((403, {"error": {"message": "Access denied. Please check your network settings."}}), llm.NetworkRefusedError),
            ((401, {}), llm.KeyRefusedError),
            ((403, {}), llm.KeyRefusedError),
            ((400, {"error": {"message": "API key not valid."}}), llm.KeyRefusedError),
        ):
            with self.assertRaises(kind):
                self.chat(reply)

    def test_every_failure_is_one_the_backup_model_can_take_over_from(self):
        # option_c, claim_context and the verifier only move on after these.
        for reply in (httpx2.ConnectError("down"), httpx2.ReadTimeout("slow"), httpx2.RemoteProtocolError("cut off"),
                      (200, "<html>not json</html>"), (200, {}), (200, {"choices": []}), (200, {"choices": None}),
                      httpx2.Response(200, headers={"content-type": "application/json"}, content=b"{broken")):
            with self.subTest(reply=reply), self.assertRaises((RuntimeError, OSError, ValueError, KeyError)):
                self.chat(reply)

    def test_a_missing_key_stops_before_the_network(self):
        with patch.dict("os.environ", {}, clear=True), no_network(), self.assertRaises(RuntimeError):
            llm.chat_with_tools("groq", None, [], [])

    def test_chat_with_tools_streams_tool_arguments_and_assembles_message(self):
        def sse(*events: dict) -> httpx2.Response:
            body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
            return httpx2.Response(200, headers={"content-type": "text/event-stream"}, text=body)

        stream_reply = sse(
            {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "vendor/model", "choices": [
                {"index": 0, "delta": {"role": "assistant", "tool_calls": [
                    {"index": 0, "id": "call_1", "type": "function",
                     "function": {"name": "submit_claim_context", "arguments": '{"decision": "write_note", '}}]}}]},
            {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "vendor/model", "choices": [
                {"index": 0, "delta": {"tool_calls": [
                    {"index": 0, "function": {"arguments": '"badge": "No trials", '}}]}}]},
            {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "vendor/model", "choices": [
                {"index": 0, "delta": {"tool_calls": [
                    {"index": 0, "function": {"arguments": '"other_notes": []}'}}]}}]},
            {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "vendor/model", "choices": [],
             "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "cost": 0.001}},
        )
        seen: list[tuple[str, str]] = []
        usage: list[dict] = []
        msg = self.chat(stream_reply, provider="openrouter", usage=usage,
                        on_tool_args=lambda name, args: seen.append((name, args)))
        self.assertTrue(self.body().get("stream"))
        self.assertEqual(self.body().get("stream_options"), {"include_usage": True})
        self.assertEqual(len(seen), 3)
        self.assertEqual(seen[0][0], "submit_claim_context")
        self.assertIn('"badge": "No trials"', seen[1][1])
        self.assertEqual(msg["tool_calls"][0]["id"], "call_1")
        self.assertEqual(msg["tool_calls"][0]["function"]["name"], "submit_claim_context")
        self.assertEqual(json.loads(msg["tool_calls"][0]["function"]["arguments"]),
                         {"decision": "write_note", "badge": "No trials", "other_notes": []})
        self.assertEqual(usage[0]["total_tokens"], 15)

    def test_chat_with_tools_stream_handles_429_and_unreadable_same_as_non_stream(self):
        with self.assertRaises(llm.QuotaError):
            self.chat((429, {}), provider="openrouter", on_tool_args=lambda *_: None)
        self.assertEqual(len(self.sent), 1)

    def test_chat_with_tools_stream_reads_unread_non_sse_json_response(self):
        class _UnreadJson(httpx2.SyncByteStream):
            def __iter__(self):
                yield json.dumps(OK).encode("utf-8")

        unread = httpx2.Response(200, headers={"content-type": "application/json"}, stream=_UnreadJson())
        msg = self.chat(unread, provider="openrouter", on_tool_args=lambda *_: None)
        self.assertEqual(msg["content"], "hi")


if __name__ == "__main__":
    unittest.main()
