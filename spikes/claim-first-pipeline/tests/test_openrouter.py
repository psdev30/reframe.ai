"""Offline OpenRouter transport and routing checks."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import llm
from fake_http import answering, no_network


class OpenRouterTests(unittest.TestCase):
    def test_key_is_isolated(self):
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "fixture"}, clear=True):
            self.assertTrue(llm.has_key("openrouter"))
            self.assertFalse(llm.has_key("groq"))
            self.assertFalse(llm.has_key("gemini"))
        with patch.dict("os.environ", {"GROQ_API_KEY": "fixture"}, clear=True):
            self.assertFalse(llm.has_key("openrouter"))
            with no_network(), self.assertRaisesRegex(RuntimeError, "Missing openrouter key"):
                llm.chat_with_tools("openrouter", "vendor/model", [], [])

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "fixture"}, clear=True)
    def test_tool_round_trip(self):
        messages = [{"role": "user", "content": "Check the source."}]
        tools = [{"type": "function", "function": {"name": "search_page"}}]
        reply = {"role": "assistant", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "search_page", "arguments": "{}"}}
        ]}
        sent = []

        def server(request):
            sent.append(request)
            return httpx2.Response(200, json={"choices": [{"message": reply}]})

        with answering(server):
            self.assertEqual(llm.chat_with_tools("openrouter", "vendor/model", messages, tools), reply)
        self.assertEqual(str(sent[0].url), "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(sent[0].headers["Authorization"], "Bearer fixture")
        body = json.loads(sent[0].content)
        self.assertEqual(body["model"], "vendor/model")
        self.assertEqual(body["messages"], messages)
        self.assertEqual(body["tools"], tools)
        self.assertNotIn("reasoning_effort", body)
        self.assertNotIn("disable_tool_validation", body)

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "fixture"}, clear=True)
    def test_probe_uses_key_endpoint_without_inference(self):
        sent = []

        def server(request):
            sent.append(request)
            return httpx2.Response(200)

        with answering(server):
            self.assertEqual(llm.check_service("openrouter"), "reachable")
        self.assertEqual((sent[0].method, str(sent[0].url)), ("GET", "https://openrouter.ai/api/v1/key"))
        self.assertEqual(sent[0].headers["Authorization"], "Bearer fixture")

    def test_never_auto_select_openrouter(self):
        self.assertEqual(llm.provider_order("gemini", True), ["gemini", "groq"])
        self.assertEqual(llm.provider_order("groq", True), ["groq", "gemini"])
        self.assertEqual(llm.provider_order("openrouter", False), ["openrouter"])
        # Kimi does all of Stage 2 (D148). A weaker free model must not show something in its place.
        self.assertEqual(llm.provider_order("openrouter", True), ["openrouter"])

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "fixture"}, clear=True)
    def test_kimi_is_set_up_as_it_was_tested(self):
        sent = []

        def server(request):
            sent.append(json.loads(request.content))
            return httpx2.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "{}"}}]})

        with answering(server):
            llm.chat_with_tools("openrouter", None, [{"role": "user", "content": "x"}], [])
            llm.chat_json("openrouter", llm.KIMI, [{"role": "user", "content": "x"}])
        for body in sent:
            self.assertEqual((body["model"], body["reasoning"], body["provider"]),
                             (llm.KIMI, {"effort": "low"}, {"only": ["moonshotai"]}))
            self.assertNotIn("reasoning_effort", body)
