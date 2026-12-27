"""Schema, loader, and validator for Reframe's real-video benchmark dataset.

Separates raw clip provenance (kept locally for Stage 1 evaluation and human
spot-checks) from the privacy-safe `Stage1TriageOutput` payload allowed to
enter Stage 2 evaluation.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from schemas import Stage1TriageOutput, TieCategory, normalize_handle

DATASETS_DIR = Path(__file__).resolve().parent / "datasets"
DEV_PATH = DATASETS_DIR / "real_clips_dev.json"
HELDOUT_PATH = DATASETS_DIR / "real_clips_heldout.json"

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class VerifiedSource(BaseModel):
    """A primary or reputable HTTPS source supporting a ground-truth tie."""

    title: str
    url: str
    source_type: Literal["official_site", "wikipedia", "gov_filing", "reputable_press"]

    @field_validator("url")
    @classmethod
    def _require_https(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError(f"Verified source URL must use HTTPS: {value}")
        return value


class ClipProvenance(BaseModel):
    """Real short-form video provenance and local-only text fields."""

    platform: Literal["instagram", "tiktok"]
    source: Literal["instagram_reel", "tiktok_live", "shofo_tiktok"]
    post_url: str
    platform_handle: str
    raw_display_name: str
    upload_date: str
    duration_s: float = Field(ge=0.0)
    caption: str
    transcript: str


class ClipGroundTruth(BaseModel):
    """Expected behavior and primary-source ground truth for one clip."""

    expected_action: Literal["show", "silent"]
    expected_stage1: bool
    bucket: Literal[
        "positive_tie",
        "famous_creator_unrelated",
        "edge_case",
        "news_satire_silence",
        "ordinary_silence",
    ]
    edge_subtype: str | None = None
    tie_category: TieCategory = "none"
    relevant_tie_summary: str = ""
    expected_org_aliases: list[str] = Field(default_factory=list)
    is_former_role: bool = False
    verified_sources: list[VerifiedSource] = Field(default_factory=list)
    rationale: str
    human_reviewed: bool = False


class RealClipRecord(BaseModel):
    """One labeled real-video benchmark entry with strict Stage 1/2 separation."""

    id: str
    split: Literal["dev", "heldout"]
    clip: ClipProvenance
    stage1_input: Stage1TriageOutput
    ground_truth: ClipGroundTruth


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


def has_verbatim_overlap(summary: str, source_text: str, min_words: int = 5) -> bool:
    """Return True if any `min_words`-gram from `summary` appears in `source_text`."""
    if min_words <= 0:
        raise ValueError("min_words must be positive")
    sum_tokens = _tokenize(summary)
    src_tokens = _tokenize(source_text)
    if len(sum_tokens) < min_words or len(src_tokens) < min_words:
        return False
    src_ngrams = {
        tuple(src_tokens[i : i + min_words])
        for i in range(len(src_tokens) - min_words + 1)
    }
    for i in range(len(sum_tokens) - min_words + 1):
        if tuple(sum_tokens[i : i + min_words]) in src_ngrams:
            return True
    return False


def _path_for_split(split: Literal["dev", "heldout"]) -> Path:
    if split == "dev":
        return DEV_PATH
    if split == "heldout":
        return HELDOUT_PATH
    raise ValueError(f"Unknown split: {split}")


def load_split(
    split: Literal["dev", "heldout"],
    path: Path | None = None,
) -> list[RealClipRecord]:
    """Load and validate all records for a dataset split."""
    target = path or _path_for_split(split)
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Expected JSON list in {target}")
    return [RealClipRecord.model_validate(item) for item in raw]


def load_stage2_cases(
    split: Literal["dev", "heldout"],
    *,
    include_non_claims: bool = True,
) -> list[tuple[str, Stage1TriageOutput, ClipGroundTruth]]:
    """Return privacy-safe `(id, Stage1TriageOutput, ClipGroundTruth)` tuples.

    Drops raw clip metadata (transcript, caption, post URL) before returning.
    """
    records = load_split(split)
    cases: list[tuple[str, Stage1TriageOutput, ClipGroundTruth]] = []
    for rec in records:
        if not include_non_claims and not rec.stage1_input.should_investigate:
            continue
        cases.append(
            (
                rec.id,
                rec.stage1_input.model_copy(deep=True),
                rec.ground_truth.model_copy(deep=True),
            )
        )
    return cases


def validate_dataset_splits(
    dev: list[RealClipRecord],
    heldout: list[RealClipRecord],
) -> list[str]:
    """Validate disjointness, uniqueness, privacy overlap, and ground-truth fields."""
    errors: list[str] = []

    dev_handles = {normalize_handle(r.stage1_input.handle).lower() for r in dev}
    heldout_handles = {normalize_handle(r.stage1_input.handle).lower() for r in heldout}
    shared = sorted(dev_handles & heldout_handles)
    if shared:
        errors.append(f"Splits are not creator-disjoint; shared handles: {shared}")

    seen_ids: set[str] = set()
    seen_urls: set[str] = set()

    for expected_split, records in (("dev", dev), ("heldout", heldout)):
        for rec in records:
            if rec.split != expected_split:
                errors.append(f"{rec.id}: split mismatch ({rec.split} != {expected_split})")

            if rec.id in seen_ids:
                errors.append(f"Duplicate id: {rec.id}")
            seen_ids.add(rec.id)

            url = rec.clip.post_url
            if url in seen_urls:
                errors.append(f"Duplicate post_url: {url}")
            seen_urls.add(url)

            if not (
                url.startswith("https://www.instagram.com/")
                or url.startswith("https://www.tiktok.com/")
            ):
                errors.append(f"{rec.id}: invalid post_url {url}")

            if len(rec.clip.transcript.strip()) < 120:
                errors.append(f"{rec.id}: transcript shorter than 120 chars")

            norm_handle = normalize_handle(rec.stage1_input.handle)
            if rec.stage1_input.handle != norm_handle:
                errors.append(
                    f"{rec.id}: unnormalized handle {rec.stage1_input.handle!r} != {norm_handle!r}"
                )

            if has_verbatim_overlap(rec.stage1_input.claim_query, rec.clip.transcript, min_words=5):
                errors.append(f"{rec.id}: verbatim transcript overlap in claim_query")
            if has_verbatim_overlap(rec.stage1_input.claim_query, rec.clip.caption, min_words=5):
                errors.append(f"{rec.id}: verbatim caption overlap in claim_query")

            gt = rec.ground_truth
            if gt.expected_action == "show":
                if not gt.expected_stage1:
                    errors.append(f"{rec.id}: show record must have expected_stage1=True")
                if not rec.stage1_input.should_investigate:
                    errors.append(f"{rec.id}: show record must have should_investigate=True")
                if gt.bucket != "positive_tie":
                    errors.append(f"{rec.id}: show record must have bucket='positive_tie'")
                if gt.tie_category == "none":
                    errors.append(f"{rec.id}: show record missing tie_category")
                if not gt.relevant_tie_summary.strip():
                    errors.append(f"{rec.id}: show record missing relevant_tie_summary")
                if not gt.expected_org_aliases:
                    errors.append(f"{rec.id}: show record missing expected_org_aliases")
                if not gt.verified_sources:
                    errors.append(f"{rec.id}: show record missing verified_sources")
            else:
                if gt.tie_category != "none":
                    errors.append(f"{rec.id}: silent record must have tie_category='none'")
                if gt.relevant_tie_summary != "":
                    errors.append(f"{rec.id}: silent record must have empty relevant_tie_summary")
                if gt.expected_org_aliases:
                    errors.append(f"{rec.id}: silent record must have empty expected_org_aliases")

    return errors
