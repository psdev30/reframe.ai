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
