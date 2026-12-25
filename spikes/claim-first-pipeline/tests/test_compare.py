import argparse
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import option_c
import compare_verifiers as cv


class ComparisonTests(unittest.TestCase):
    def test_eval(self):
        parser = argparse.ArgumentParser()
        option_c.add_role_arguments(parser, default_provider="gemini")
        args = option_c.parse_role_args(parser, [
            "--research-provider", "openrouter", "--research-model", "@luna",
            "--verifier-provider", "openrouter", "--verifier-model", "@qwen"])
        self.assertEqual(args.research_model, "openai/gpt-6-luna")
        self.assertTrue(args.verifier_model.startswith("qwen/"))
        with self.assertRaises(SystemExit):
            option_c.parse_role_args(parser, ["--research-model", "@luna"])

    def test_price(self):
        self.assertAlmostEqual(cv.estimate("@qwen", 10000, 500), .00078)

    @patch("verifier.fetch_url", side_effect=AssertionError)
    @patch("llm.chat_with_tools", side_effect=AssertionError)
    def test_replay(self, chat, fetch):
        case = cv.CASES[0]
        seen = []

        def ask(messages, tools):
            seen.append(json.loads(messages[1]["content"]))
            if len(messages) == 2:
                return {"tool_calls": [{"id":"1", "function":{"name":"fetch_url",
                        "arguments":json.dumps({"url":case["url"]})}}]}
            return {"content": '{"supported":true}'}

        result = cv.replay(case, ask)
        self.assertEqual(result.status, "approved")
        self.assertEqual(set(seen[0]), {"creator_name","handle","badge","takeaway","cited_urls"})
        chat.assert_not_called()
        fetch.assert_not_called()

    def test_summary(self):
        rows = [(True,"approved",1), (False,"approved",2), (True,"rejected",3),
                (True,"error",4), (False,"invalid",5), (False,"rejected",6)]
        report = cv.summary(rows, [{"prompt_tokens":5,"cost":.01}, {"prompt_tokens":4}])
        self.assertEqual(report["misses"], 1)
        self.assertEqual(report["false_approvals"], 1)
        self.assertEqual(report["precision"], .5)
        self.assertEqual(report["recall"], .5)
        self.assertEqual(report["median_ms"], 3.5)
        self.assertEqual(report["p95_ms"], 6)
        self.assertEqual(report["prompt_tokens"], 9)
        self.assertIsNone(report["cost"])
        self.assertIsNone(report["completion_tokens"])

    @patch("llm.time.sleep")
    @patch("llm.urllib.request.urlopen")
    def test_retry_usage(self, urlopen, sleep):
        from io import BytesIO
        from urllib.error import HTTPError
        from unittest.mock import MagicMock
        import llm

        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"usage":{"cost":0.02}}'
        urlopen.side_effect = [HTTPError("https://example.test", 503, "", {}, BytesIO(b"{}")), response]
        usage = []
        llm.post_json_with_retry("https://example.test", {}, {}, usage=usage)
        self.assertEqual(usage, [{}, {"cost": .02}])

    @patch("llm.urllib.request.urlopen", side_effect=AssertionError)
    def test_saved_run(self, network):
        saved = {case["url"]: {"ms": 20, "turns": [
            {"message": {"content": '{"supported":false}'}, "usage": {"cost": .001}}
        ]} for case in cv.CASES}
        saved[cv.CASES[0]["url"]]["turns"] = [{"error": True}]
        report = cv.compare("@luna", saved)
        self.assertEqual(report["errors"], 1)
        self.assertEqual(report["misses"], 4)
        self.assertEqual(report["median_ms"], 20)
        self.assertIsNone(report["cost"])
        self.assertAlmostEqual(report["reported_cost"], .009)
        network.assert_not_called()

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "fixture"}, clear=True)
    @patch("llm.urllib.request.urlopen")
    def test_comparison_routing(self, send):
        from io import BytesIO
        send.side_effect = [BytesIO(b'{"choices":[{"message":{}}]}') for _ in cv.CASES]
        report = cv.compare("@glm", live=True)
        self.assertEqual(report["invalid"], len(cv.CASES))
        for call in send.call_args_list:
            payload = json.loads(call.args[0].data)
            self.assertFalse(payload["provider"]["allow_fallbacks"])
            self.assertEqual(payload["model"], "z-ai/glm-5.3-flash")

    def test_turn_limit_is_not_a_provider_failure(self):
        report = cv.summary([(True, "turn_limit", 10)], [])
        self.assertEqual(report["invalid"], 1)
        self.assertEqual(report["errors"], 0)
        self.assertIsNone(report["recall"])
