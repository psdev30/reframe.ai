"""Recover public TikTok subtitles locally from pinned video IDs for PRA-58."""
import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import httpx2
from bs4 import BeautifulSoup

from real_clips_dataset import DATASETS_DIR


def download(url):
    response = httpx2.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    response.raise_for_status()  # Redirects count as errors too.
    return response.content[:5_000_000].decode()


def reference(row):
    digest = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
    return dict(creator=row["handle"], video_id=row["url"].split("/")[-1],
                url=row["url"], digest=digest)


def recover(ref, read=download):
    handle, vid = ref["creator"], ref["video_id"]
    url = f"https://www.tiktok.com/@{handle}/video/{vid}"
    if (url != ref["url"] or not vid.isdecimal() or not handle
            or not all(c.isalnum() or c in "._" for c in handle)):
        raise ValueError("Invalid post reference")
    data = BeautifulSoup(read(url), "html.parser").find("script", id="__UNIVERSAL_DATA_FOR_REHYDRATION__")
    item = json.loads(data.string if data else "")["__DEFAULT_SCOPE__"]["webapp.video-detail"]["itemInfo"]["itemStruct"]
    if (item["id"] != vid or item["author"]["uniqueId"] != handle
            or item["isAd"] or item.get("IsAigc")):
        raise ValueError("Unexpected post or ad")
    subs = item["video"].get("subtitleInfos", [])
    sub = next((s for s in subs if s["LanguageCodeName"].startswith("en")), None)
    if not sub:
        raise ValueError("No English track")
    parts = urlsplit(sub["Url"])
    if (parts.scheme != "https" or parts.port not in (None,443) or parts.username
            or not (parts.hostname or "").endswith((".tiktokcdn.com", ".tiktok.com",
                                                     ".tiktokcdn-us.com", ".tiktokcdn-eu.com"))):
        raise ValueError("Unexpected subtitle host")
    track = read(sub["Url"])
    text = " ".join(line.strip() for line in track.splitlines() if line.strip()
                    and "-->" not in line and not line.isdecimal() and not line.startswith("WEBVTT"))
    if "-->" not in track or len(text) < 120:
        raise ValueError("Missing or short subtitles")
    row = dict(url=url, handle=handle, name=item["author"]["nickname"], date=item["createTime"],
               duration=item["video"]["duration"], transcript=text, caption=item["desc"])
    if "digest" in ref and reference(row)["digest"] != ref["digest"]:
        raise ValueError("Clip metadata or text changed")
    return row


def review_record(directory, ref, proposal):
    from datetime import datetime, timezone
    from shofo_review import hydrate

    vid = ref["video_id"]
    if not vid.isdecimal() or proposal["video_id"] != vid:
        raise ValueError("Invalid public clip ID")
    row = json.loads((directory / (vid + ".clip")).read_text())
    if reference(row) != ref:
        raise ValueError(f"Public clip changed for {vid}")
    item = dict(proposal, creator=ref["creator"], name=row["name"])
    source = dict(creator=row["handle"], name=row["name"], video_id=vid, web_url=row["url"],
                  duration_ms=row["duration"]*1000,
                  date_posted=datetime.fromtimestamp(int(row["date"]), timezone.utc).date(),
                  description=row["caption"], transcript=row["transcript"])
    return hydrate(item, source, origin="tiktok_live")


def load_public(directory):
    refs = json.loads((DATASETS_DIR / "public_candidates.json").read_text())
    by_id = {ref["video_id"]:ref for ref in refs}
    items = json.loads((DATASETS_DIR / "public_proposals.json").read_text())
    return [review_record(directory, by_id[item["video_id"]], item) for item in items]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Private cache outside version control")
    args = parser.parse_args()
    args.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    refs = json.loads((DATASETS_DIR / "public_candidates.json").read_text())

    def restore(ref):
        try:
            vid = ref["video_id"]
            if not vid.isdecimal():
                raise ValueError("Invalid ID")
            path = args.directory / (vid + ".clip")
            if path.exists():
                return reference(json.loads(path.read_text()))["digest"] == ref["digest"]
            row = recover(ref)
            with path.open("x") as stream:
                json.dump(row, stream)
            return True
        except (KeyError, ValueError, TypeError, OSError, IndexError, httpx2.HTTPError):
            return False

    with ThreadPoolExecutor(4) as pool:
        failed = [ref["video_id"] for ref, ok in zip(refs,pool.map(restore,refs)) if not ok]
    print(f"{len(refs)-len(failed)} of {len(refs)} matched")
    if failed:
        raise SystemExit("Missing or changed IDs " + ", ".join(failed))


if __name__ == "__main__":
    main()
