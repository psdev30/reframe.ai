import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import compare_stage2
import llm
from schemas import Stage2Verdict


class ComparisonTests(unittest.TestCase):
    def test_examples_outside_both_datasets(self):
        for filename in ("dataset.json", "dataset_unseen.json"):
            handles = {row["handle"].lower().lstrip("@") for row in json.loads((ROOT / filename).read_text())}
            for case in compare_stage2.CASES:
                self.assertNotIn(case.handle, handles)

    @patch.dict(os.environ, {"GEMINI_LIVE_API_KEY": "live", "GEMINI_API_KEY": "regular",
                             "GROQ_API_KEY": "groq", "EXA_API_KEY": "exa"}, clear=True)
    def test_failure_cannot_switch_models_or_expose_error_body(self):
        def fail(case, **options):
            provider = options["llm_provider"]
            self.assertTrue(llm.has_key(provider))
            self.assertFalse(llm.has_key("groq" if provider == "gemini" else "gemini"))
            raise llm.QuotaError("private detail")

        with patch.object(compare_stage2, "run_stage2_with_meta", side_effect=fail):
            for provider in ("gemini", "groq"):
                result = compare_stage2.lookup(compare_stage2.CASES[0], provider)
                self.assertEqual(result["error"], "QuotaError")
                self.assertNotIn("private detail", str(result))
                self.assertEqual(llm.get_gemini_api_key(), "live")
                self.assertEqual(llm.get_groq_api_key(), "groq")

    @patch.dict(os.environ, {"GEMINI_API_KEY": "key", "GROQ_API_KEY": "key"}, clear=True)
    def test_missing_search_key_stops_before_lookup(self):
        with patch.object(compare_stage2, "run_stage2_with_meta") as lookup:
            with self.assertRaisesRegex(SystemExit, "EXA_API_KEY"):
                compare_stage2.main()
            lookup.assert_not_called()

    @patch.object(compare_stage2, "run_stage2_with_meta")
    def test_report_distinguishes_silence_rejection_and_wrong_provider(self, run):
        verdict = Stage2Verdict(level=0, timing_ms={"research_ms": 45})
        meta = {"model_provider": "gemini", "pages_read": []}
        run.return_value = verdict, meta
        case = compare_stage2.CASES[0]
        self.assertEqual(compare_stage2.lookup(case, "gemini")["level"], 0)
        verdict.validation_errors = ["bad_source"]
        rejected = compare_stage2.lookup(case, "gemini")
        self.assertEqual(rejected["rejected"], ["bad_source"])
        self.assertNotIn("takeaway", rejected)
        meta["model_provider"] = "groq"
        self.assertEqual(compare_stage2.lookup(case, "gemini")["error"], "UnexpectedProvider")
