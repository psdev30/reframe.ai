"""Offline OpenRouter transport and routing checks."""
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import llm


class OpenRouterTests(unittest.TestCase):
    def test_key_is_isolated(self):
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "fixture"}, clear=True):
            self.assertTrue(llm.has_key("openrouter"))
            self.assertFalse(llm.has_key("groq"))
            self.assertFalse(llm.has_key("gemini"))
        with patch.dict("os.environ", {"GROQ_API_KEY": "fixture"}, clear=True):
            self.assertFalse(llm.has_key("openrouter"))
            with patch.object(llm.urllib.request, "urlopen") as send:
                with self.assertRaises(RuntimeError):
                    llm.chat_with_tools("openrouter", "vendor/model", [], [])
                send.assert_not_called()

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "fixture"}, clear=True)
    def test_tool_round_trip(self):
        messages = [{"role": "user", "content": "Check the source."}]
        tools = [{"type": "function", "function": {"name": "fetch_url"}}]
        reply = {"role": "assistant", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "fetch_url", "arguments": "{}"}}
        ]}
        response = io.BytesIO(json.dumps({"choices": [{"message": reply}]}).encode())
        with patch.object(llm.urllib.request, "urlopen", return_value=response) as send:
            self.assertEqual(llm.chat_with_tools("openrouter", "vendor/model", messages, tools), reply)
        req = send.call_args.args[0]
        self.assertEqual(req.full_url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer fixture")
        body = json.loads(req.data)
        self.assertEqual(body["model"], "vendor/model")
        self.assertEqual(body["messages"], messages)
        self.assertEqual(body["tools"], tools)
        self.assertNotIn("reasoning_effort", body)
        self.assertNotIn("disable_tool_validation", body)

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "fixture"}, clear=True)
    def test_probe_uses_key_endpoint_without_inference(self):
        with patch.object(llm.urllib.request, "urlopen", return_value=io.BytesIO()) as send:
            self.assertEqual(llm.check_service("openrouter"), "reachable")
        req = send.call_args.args[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.full_url, "https://openrouter.ai/api/v1/key")
        self.assertEqual(req.get_header("Authorization"), "Bearer fixture")

    def test_never_auto_select_openrouter(self):
        self.assertEqual(llm.provider_order("gemini", True), ["gemini", "groq"])
        self.assertEqual(llm.provider_order("groq", True), ["groq", "gemini"])
        self.assertEqual(llm.provider_order("openrouter", False), ["openrouter"])
        self.assertEqual(llm.provider_order("openrouter", True), ["openrouter", "gemini", "groq"])
