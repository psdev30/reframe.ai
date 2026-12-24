import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import feed_eval as feed


class FeedTests(unittest.TestCase):
    def test_new_creators_and_same_creator_controls(self):
        old = {
            r["handle"]
            for f in ("dataset.json", "dataset_unseen.json")
            for r in json.loads((ROOT / f).read_text())
        }
        self.assertFalse(old & {r["handle"] for r in feed.CASES})
        self.assertTrue(
            any(
                a["handle"] == b["handle"] and a["expected"] != b["expected"]
                for a in feed.CASES
                for b in feed.CASES
            )
        )

    @patch("feed_eval.registries.fetch_wikidata")
    def test_web_only_skips_identity(self, wd):
        self.assertFalse(feed.lookup(feed.fixture(feed.CASES[0]), [])["sources"])
        wd.assert_not_called()

    @patch("feed_eval.registries.fetch_fara")
    @patch("feed_eval.registries.fetch_senate_lda", return_value={"status": "miss"})
    @patch("feed_eval.registries.fetch_wikidata", return_value={"status": "miss"})
    def test_selection(self, wd, lda, fara):
        feed.lookup(feed.fixture(feed.CASES[0]), ["senate_lda"])
        wd.assert_called_once()
        lda.assert_called_once()
        fara.assert_not_called()

    def test_reject_unknown_registry(self):
        with self.assertRaises(ValueError):
            feed.lookup(feed.fixture(feed.CASES[0]), ["unknown"])

    def test_control_can_trigger_a_lookup(self):
        case = next(c for c in feed.CASES if not c["expected"])
        self.assertTrue(feed.fixture(case).should_investigate)

    def test_only_accept_registry_names(self):
        with self.assertRaises(ValueError):
            feed.lookup(
                feed.fixture(feed.CASES[0]), [{"source": "wikidata", "id": "untrusted"}]
            )

    def test_fail_closed_on_broken_gemma(self):
        with self.assertRaises(RuntimeError):
            feed.decode_gemma(feed.CASES[0], '{"trigger_reason":"silent_model_error"}')

    def test_wrong_case_cannot_cross_over(self):
        previous = feed.fixture(feed.CASES[0]).model_dump_json()
        with self.assertRaises(ValueError):
            feed.decode_gemma(feed.CASES[1], previous)

    def test_no_raw_caption_sent(self):
        case = feed.CASES[0]
        out = feed.fixture(case)
        out.claim_query = case["text"]
        with self.assertRaises(ValueError):
            feed.decode_gemma(case, out.model_dump_json())
