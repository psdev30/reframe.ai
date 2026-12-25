import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import real_clips_dataset as rcd
import schemas


class RealClipsDatasetTests(unittest.TestCase):
    def test_loads_both_splits_and_counts(self):
        dev = rcd.load_split("dev")
        heldout = rcd.load_split("heldout")

        dev_handles = {schemas.normalize_handle(r.stage1_input.handle).lower() for r in dev}
        heldout_handles = {schemas.normalize_handle(r.stage1_input.handle).lower() for r in heldout}

        self.assertEqual(len(dev), 121)
        self.assertEqual(len(dev_handles), 48)
        self.assertEqual(len(heldout), 51)
        self.assertEqual(len(heldout_handles), 28)
        self.assertEqual(len(dev) + len(heldout), 172)
        self.assertEqual(len(dev_handles | heldout_handles), 76)

    def test_creator_disjoint_splits(self):
        dev = rcd.load_split("dev")
        heldout = rcd.load_split("heldout")

        dev_handles = {schemas.normalize_handle(r.stage1_input.handle).lower() for r in dev}
        heldout_handles = {schemas.normalize_handle(r.stage1_input.handle).lower() for r in heldout}
        self.assertEqual(dev_handles & heldout_handles, set())

    def test_unique_ids_and_real_urls(self):
        all_records = rcd.load_split("dev") + rcd.load_split("heldout")
        ids = [r.id for r in all_records]
        urls = [r.clip.post_url for r in all_records]

        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(urls), len(set(urls)))

        for rec in all_records:
            self.assertTrue(
                rec.clip.post_url.startswith("https://www.instagram.com/")
                or rec.clip.post_url.startswith("https://www.tiktok.com/"),
                f"Unexpected post_url for {rec.id}: {rec.clip.post_url}",
            )
            self.assertGreaterEqual(len(rec.clip.transcript.strip()), 120, rec.id)

    def test_stage1_input_validates_and_enforces_privacy(self):
        for split, path in (("dev", rcd.DEV_PATH), ("heldout", rcd.HELDOUT_PATH)):
            raw_rows = json.loads(path.read_text(encoding="utf-8"))
            for raw in raw_rows:
                stage1_raw = raw["stage1_input"]
                self.assertNotIn("transcript", stage1_raw)
                self.assertNotIn("caption", stage1_raw)
                parsed = schemas.Stage1TriageOutput.model_validate(stage1_raw)
                self.assertEqual(parsed.handle, schemas.normalize_handle(parsed.handle))

            records = rcd.load_split(split)
            for rec in records:
                self.assertFalse(
                    rcd.has_verbatim_overlap(rec.stage1_input.claim_query, rec.clip.transcript, min_words=5),
                    f"Transcript 5-word overlap in {rec.id}: {rec.stage1_input.claim_query}",
                )
                self.assertFalse(
                    rcd.has_verbatim_overlap(rec.stage1_input.claim_query, rec.clip.caption, min_words=5),
                    f"Caption 5-word overlap in {rec.id}: {rec.stage1_input.claim_query}",
                )

        self.assertEqual(
            rcd.validate_dataset_splits(rcd.load_split("dev"), rcd.load_split("heldout")),
            [],
        )

    def test_positive_ground_truth_completeness(self):
        dev = rcd.load_split("dev")
        heldout = rcd.load_split("heldout")

        for split_name, records, expected_positives in (
            ("dev", dev, 33),
            ("heldout", heldout, 14),
        ):
            positives = [r for r in records if r.ground_truth.expected_action == "show"]
            self.assertEqual(len(positives), expected_positives, split_name)
            self.assertTrue(all(r.ground_truth.bucket == "positive_tie" for r in positives))

            platforms = {r.clip.platform for r in records}
            self.assertEqual(platforms, {"instagram", "tiktok"}, split_name)

            pos_domains = {r.stage1_input.domain for r in positives}
            self.assertTrue(pos_domains & {"health_pharma", "product_promo"}, split_name)
            self.assertIn("finance_crypto", pos_domains, split_name)
            self.assertIn("politics_policy", pos_domains, split_name)

            for rec in records:
                gt = rec.ground_truth
                if gt.expected_action == "show":
                    self.assertTrue(gt.expected_stage1, rec.id)
                    self.assertTrue(rec.stage1_input.should_investigate, rec.id)
                    self.assertTrue(gt.relevant_tie_summary.strip(), rec.id)
                    self.assertTrue(gt.expected_org_aliases, rec.id)
                    self.assertNotEqual(gt.tie_category, "none", rec.id)
                    self.assertGreaterEqual(len(gt.verified_sources), 1, rec.id)
                    for src in gt.verified_sources:
                        self.assertTrue(src.url.startswith("https://"), f"{rec.id}: {src.url}")
                else:
                    self.assertEqual(gt.tie_category, "none", rec.id)
                    self.assertEqual(gt.relevant_tie_summary, "", rec.id)
                    self.assertEqual(gt.expected_org_aliases, [], rec.id)

    def test_load_stage2_cases_strips_raw_text(self):
        all_cases = rcd.load_stage2_cases("dev")
        claim_cases = rcd.load_stage2_cases("dev", include_non_claims=False)

        self.assertEqual(len(all_cases), 121)
        self.assertGreater(len(claim_cases), 33)
        self.assertLess(len(claim_cases), len(all_cases))

        for case_id, triage, gt in all_cases:
            self.assertIsInstance(case_id, str)
            self.assertIsInstance(triage, schemas.Stage1TriageOutput)
            self.assertIsInstance(gt, rcd.ClipGroundTruth)
            dumped = triage.model_dump()
            self.assertNotIn("transcript", dumped)
            self.assertNotIn("caption", dumped)

        for _, triage, _ in claim_cases:
            self.assertTrue(triage.should_investigate)

    def test_validator_rejects_overlap_and_leak(self):
        base_dev = rcd.RealClipRecord(
            id="tt:1",
            split="dev",
            clip=rcd.ClipProvenance(
                platform="tiktok",
                source="tiktok_live",
                post_url="https://www.tiktok.com/@alpha/video/1",
                platform_handle="alpha",
                raw_display_name="Alpha",
                upload_date="20261201",
                duration_s=30.0,
                caption="Short caption about wellness claims",
                transcript=" ".join(["alpha"] * 30 + ["these exact five copied words"] + ["omega"] * 10),
            ),
            stage1_input=schemas.Stage1TriageOutput(
                should_investigate=True,
                trigger_reason="claim_detected",
                trigger_time_sec=4.5,
                handle="alpha",
                display_name="Alpha",
                domain="health_pharma",
                claim_query="Creator promotes supplements claiming metabolic improvements.",
            ),
            ground_truth=rcd.ClipGroundTruth(
                expected_action="show",
                expected_stage1=True,
                bucket="positive_tie",
                tie_category="ownership_equity",
                relevant_tie_summary="Alpha owns Alpha Labs.",
                expected_org_aliases=["Alpha Labs"],
                verified_sources=[
                    rcd.VerifiedSource(
                        title="About Alpha Labs",
                        url="https://alphalabs.example/about",
                        source_type="official_site",
                    )
                ],
                rationale="Direct supplement ownership tie.",
            ),
        )
        # (a) Shared handle across splits
        shared_heldout = base_dev.model_copy(
            deep=True,
            update={
                "id": "tt:2",
                "split": "heldout",
            },
        )
        shared_heldout.clip.post_url = "https://www.tiktok.com/@alpha/video/2"
        shared_heldout.stage1_input.handle = "ALPHA"
        errors = rcd.validate_dataset_splits([base_dev], [shared_heldout])
        self.assertTrue(any("disjoint" in e.lower() or "shared" in e.lower() for e in errors), errors)

        # (b) 5-word verbatim transcript copy inside claim_query
        leaked_dev = base_dev.model_copy(deep=True)
        leaked_dev.stage1_input.claim_query = "Talks about these exact five copied words here."
        errors = rcd.validate_dataset_splits([leaked_dev], [])
        self.assertTrue(any("overlap" in e.lower() or "verbatim" in e.lower() for e in errors), errors)

        # (c) "show" record missing verified_sources
        unsourced_dev = base_dev.model_copy(deep=True)
        unsourced_dev.ground_truth.verified_sources = []
        errors = rcd.validate_dataset_splits([unsourced_dev], [])
        self.assertTrue(any("verified_sources" in e.lower() or "source" in e.lower() for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
