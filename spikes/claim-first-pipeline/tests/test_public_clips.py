import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import public_clips as pc


class PublicClipTests(unittest.TestCase):
    def setUp(self):
        self.item = {"id":"123","author":{"uniqueId":"test","nickname":"User"},
                     "createTime":"1700000000","video":{"duration":37,"subtitleInfos":[
                         {"LanguageCodeName":"eng-US","Url":"https://videos.tiktokcdn.com/data"}]},
                     "isAd":False,"desc":"test caption"}
        self.ref = {"creator":"test","video_id":"123","url":"https://www.tiktok.com/@test/video/123"}

    def read(self,url):
        if url == self.ref["url"]:
            data = {"__DEFAULT_SCOPE__":{"webapp.video-detail":{"itemInfo":{"itemStruct":self.item}}}}
            return '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">'+json.dumps(data)+'</script>'
        return "WEBVTT\n\n1\n00:00:00.000 --> 00:00:04.000\n"+"spoken example " * 20

    def test_metadata_only(self):
        data = pc.recover(self.ref,self.read)
        self.assertTrue(data["transcript"].startswith("spoken"))
        self.assertNotIn("transcript",pc.reference(data))
        self.assertNotIn("caption",pc.reference(data))
        with self.assertRaises(ValueError):
            pc.recover(dict(self.ref, digest="modified"),self.read)

    def test_mismatch_ad_and_private_urls(self):
        for edit in ({"id":"456"},{"isAd":True},{"author":{"uniqueId":"other"}}):
            original=self.item
            self.item=dict(original,**edit)
            with self.assertRaises(ValueError):
                pc.recover(self.ref,self.read)
            self.item=original
        self.item["video"]["subtitleInfos"][0]["Url"]="https://127.0.0.1/"
        with self.assertRaises(ValueError):
            pc.recover(self.ref,self.read)

    def test_public_pool_is_unique_and_separate(self):
        from real_clips_dataset import load_split
        refs = json.loads((pc.DATASETS_DIR / "public_candidates.json").read_text())
        seen = {r.stage1_input.handle.lower() for s in ("dev","heldout") for r in load_split(s)}
        self.assertEqual(len(refs), len({r["video_id"] for r in refs}))
        for ref in refs:
            self.assertEqual(set(ref), {"creator","video_id","url","digest"})
            self.assertNotIn(ref["creator"].lower(), seen)
            self.assertEqual(len(ref["digest"]),64)

    def test_review_is_bound_to_pinned_text(self):
        import tempfile
        row = pc.recover(self.ref,self.read)
        ref = pc.reference(row)
        proposal = dict(video_id="123",split="dev",claim="Educational advice",
                        domain="health_pharma",rationale="Unrelated to the account's business.")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "123.clip"
            path.write_text(json.dumps(row))
            record = pc.review_record(path.parent, ref, proposal)
            self.assertEqual(record.clip.source,"tiktok_live")
            self.assertFalse(record.ground_truth.human_reviewed)
            path.write_text(json.dumps(dict(row,transcript="changed")))
            with self.assertRaises(ValueError):
                pc.review_record(path.parent, ref, proposal)

    def test_proposals_are_pinned_provisional_and_disjoint(self):
        from collections import Counter
        from real_clips_dataset import load_split
        refs = json.loads((pc.DATASETS_DIR / "public_candidates.json").read_text())
        creators = {ref["video_id"]:ref["creator"] for ref in refs}
        items = json.loads((pc.DATASETS_DIR / "public_proposals.json").read_text())
        self.assertEqual(len(items),len({r["video_id"] for r in items}))
        assignments = {r.stage1_input.handle:r.split for s in ("dev","heldout") for r in load_split(s)}
        counts = Counter()
        for row in items:
            handle = creators[row["video_id"]]
            counts[handle] += 1
            self.assertEqual(row["split"], assignments.setdefault(handle,row["split"]))
            self.assertFalse({"human_reviewed","caption","transcript","description"} & row.keys())
            if "tie" in row:
                self.assertTrue(row["sources"])
        self.assertLessEqual(max(counts.values()),3)

    def test_each_reference_has_a_disposition(self):
        data = pc.DATASETS_DIR
        ids = {x["video_id"] for x in json.loads((data / "public_candidates.json").read_text())}
        held = json.loads((data / "public_holds.json").read_text())
        proposed = {x["video_id"] for x in json.loads((data / "public_proposals.json").read_text())}
        self.assertFalse(set(held) & proposed)
        self.assertTrue(all(held.values()))
        self.assertEqual(set(held) | proposed, ids)
