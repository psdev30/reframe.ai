import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paired_eval as pe
from model_catalog import CATALOG
from review_clips import load_split


class PlanningTests(unittest.TestCase):
    def test_price_and_weight_links(self):
        self.assertEqual(CATALOG['@deepseek'][1:3], (.02, .1))
        self.assertEqual({a for a,c in CATALOG.items() if c.weights},
                         {'@glm','@deepseek','@mistral','@oss120b','@oss20b'})

    def test_existing_app_models_are_available_in_both_roles(self):
        import full_eval
        import llm
        current = {
            '@oss120b': (llm.default_model_for('groq', 'stage2'), .09, .36),
            '@oss20b': (llm.default_model_for('groq', 'stage1'), .03, .13),
            '@gemini': ('google/' + llm.default_model_for('gemini', 'stage2'), .30, 2.50),
        }
        for alias, expected in current.items():
            self.assertEqual(CATALOG[alias][:3], expected)
            for model in CATALOG.values():
                self.assertIn((expected[0], model.model), full_eval.model_pairs())
                self.assertIn((model.model, expected[0]), full_eval.model_pairs())

    def test_pilot_is_pinned_and_fails_on_missing_case(self):
        ids = pe.pilot_ids()
        self.assertEqual(len(set(ids)), 12)
        cases = [(i, None, None) for i in reversed(ids)]
        self.assertEqual([x[0] for x in pe.select_pilot(cases)], ids)
        with self.assertRaises(ValueError):
            pe.select_pilot(cases[1:])

    @patch('llm.chat_with_tools', side_effect=AssertionError)
    @patch('verifier.fetch_url', side_effect=AssertionError)
    def test_plan_is_offline_and_reuses_drafts(self, fetch, chat):
        from phase1_plan import plan
        record = next(r for r in load_split('dev') if r.stage1_input.should_investigate)
        t = record.stage1_input
        rows = [('case', t, None)]
        pages = {t.handle: {'https://example.org/about': 'Company background.'}}
        result = plan(rows, pages, len)
        self.assertEqual(result['research']['calls'], 2)
        self.assertEqual(result['verification']['calls'], 2)
        self.assertEqual(result['verification']['output_tokens'], 1024)
        self.assertGreater(result['research']['input_tokens'], 2000)
        price = result['models']['@deepseek']
        self.assertAlmostEqual(price['paired_usd'], price['research_usd'] + price['verification_usd'])
        self.assertEqual(result['open_weight_grid']['research_batches'],5)
        self.assertEqual(result['open_weight_grid']['verification_batches'],25)
        self.assertNotIn(t.claim_query, json.dumps(result))
        chat.assert_not_called()
        fetch.assert_not_called()
