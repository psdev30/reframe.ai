"""Join v2 proposals to the local Shofo metadata for private review only."""
import hashlib
import json
from pathlib import Path

from real_clips_dataset import DATASETS_DIR, RealClipRecord

SHA256 = "ffeaafb1a8e27181d1869eab09c5ff0d6f371b4c5e2b9aa9f14b9e9977b59809"


def proposals():
    return json.loads((DATASETS_DIR / "v2_proposals.json").read_text())


def hydrate(item, source, *, origin="shofo_tiktok"):
    handle, vid = item["creator"], item["video_id"]
    url = f"https://www.tiktok.com/@{handle}/video/{vid}"
    if (source["creator"], str(source["video_id"]), source["web_url"]) != (handle, vid, url):
        raise ValueError(f"Source mismatch for {vid}")
    positive = "tie" in item
    return RealClipRecord(
        id=f"tt:{vid}", split=item["split"],
        clip=dict(platform="tiktok", source=origin, post_url=url,
                  platform_handle=handle, raw_display_name=source.get("name", handle),
                  upload_date=str(source["date_posted"])[:10].replace("-", ""),
                  duration_s=source["duration_ms"]/1000,
                  caption=source["description"] or "", transcript=source["transcript"]),
        stage1_input=dict(handle=handle, display_name=item["name"],
                          should_investigate=True, trigger_reason="claim_detected",
                          trigger_time_sec=0, domain=item["domain"], claim_query=item["claim"]),
        ground_truth=dict(expected_stage1=True, expected_action="show" if positive else "silent",
                          bucket="positive_tie" if positive else item.get("bucket", "ordinary_silence"),
                          tie_category=item.get("category", "none"),
                          relevant_tie_summary=item.get("tie", ""),
                          expected_org_aliases=item.get("aliases", []), is_former_role=item.get("former",False),
                          verified_sources=item.get("sources", []),
                          rationale=item["rationale"], human_reviewed=False))


def load_proposals(path: Path):
    import duckdb  # Optional dependency for the v2 review only.

    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA256:
            raise ValueError("Use the pinned Shofo metadata in handoff.md")
    items = proposals()
    ids = [item["video_id"] for item in items]
    with duckdb.connect() as db:
        result = db.execute("""
            SELECT creator, video_id, web_url, duration_ms, date_posted, description, transcript
            FROM read_parquet(?) WHERE CAST(video_id AS VARCHAR) IN (SELECT unnest(?))
        """, [str(path), ids])
        fields = [col[0] for col in result.description]
        rows = [dict(zip(fields, row)) for row in result.fetchall()]
    sources = {str(row["video_id"]): row for row in rows}
    if len(rows) != len(ids) or set(sources) != set(ids):
        raise ValueError("Missing or duplicate Shofo record")
    return [hydrate(item, sources[item["video_id"]]) for item in items]
