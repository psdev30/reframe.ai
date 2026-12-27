import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shofo_review as sr


class ShofoTests(unittest.TestCase):
    def test_provenance_and_review(self):
        proposal = dict(creator="example", video_id="987", split="dev", name="Example",
                        claim="A proposed health claim", domain="health_pharma",
                        rationale="No relevant tie established.")
        source = dict(creator="example", video_id="987", duration_ms=27000,
                      web_url="https://www.tiktok.com/@example/video/987",
                      date_posted="2023-01-01", transcript="a word " * 60, description="")
        record = sr.hydrate(proposal, source)
        self.assertFalse(record.ground_truth.human_reviewed)
        self.assertEqual(record.clip.duration_s, 27)
        self.assertEqual(record.stage1_input.claim_query, proposal["claim"])
        for key in ("creator","video_id","web_url"):
            with self.assertRaises(ValueError):
                sr.hydrate(proposal, dict(source, **{key:"wrong"}))

    def test_manifest(self):
        items = sr.proposals()
        self.assertGreater(len(items),0)
        self.assertEqual(len(items),len({r["video_id"] for r in items}))
        for item in items:
            self.assertFalse({"caption","transcript","description","human_reviewed"} & item.keys())

    def test_screened_shortlist(self):
        import json
        from real_clips_dataset import DATASETS_DIR
        candidates = json.loads((DATASETS_DIR / "v2_candidates.json").read_text())
        proposed = {r["video_id"] for r in sr.proposals()}
        self.assertEqual(len(candidates), 17)
        for c in candidates:
            self.assertIn(c["screening_status"], ("exclude", "hold", "propose"))
            self.assertTrue(c["screening_reason"].strip())
            self.assertEqual(c["screening_status"] == "propose", c["video_id"] in proposed)
