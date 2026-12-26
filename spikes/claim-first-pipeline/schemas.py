"""Locked JSON contract schemas for Reframe's Claim-First Two-Stage Pipeline.

Privacy boundary:
    `Stage1TriageOutput` represents the exact payload allowed to leave the
    Android device for Stage 2 server-side retrieval. It MUST NEVER include
    raw Instagram Closed Caption transcripts or watch-history fields.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_serializer

MANUAL_TAP_EMPTY_TAKEAWAY = (
    "Nothing documented found in public records. This does not mean no ties exist."
)


def normalize_handle(handle: str) -> str:
    """Strip whitespace, leading '@', and Instagram collab suffixes."""
    first = re.split(r"[\s\u00a0]+and[\s\u00a0]+", (handle or "").strip(), maxsplit=1, flags=re.IGNORECASE)[0]
    return first.lstrip("@").strip()

DomainType = Literal[
    "health_pharma",
    "politics_policy",
    "finance_crypto",
    "product_promo",
    "corporate_tech",
    "sports_entertainment",
    "general_claim",
    "none",
]

TriggerReason = Literal[
    "ig_ad",
    "in_post_disclosure",
    "claim_detected",
    "manual_tap",
    "silent_no_cc",
    "silent_banter",
]

TieCategory = Literal[
    "in_post_ad",
    "ownership_equity",
    "medical_pharma",
    "political_media",
    "political_donations",
    "institutional_lobbying",
    "foreign_agent",
    "agency_rep",
    "personal_relationship",
    "professional_network",
    "institutional_affiliation",
    "none",
]


class CCChunk(BaseModel):
    """A single live native Instagram Closed Caption event."""

    t_sec: float = Field(ge=0.0, description="Seconds since Reel settled on screen.")
    text: str = Field(description="Live spoken caption text observed on-device.")


class ReelCaptureInput(BaseModel):
    """Raw on-device capture bundle observed from Android Accessibility Service."""

    reel_id: str
    handle: str
    display_name: str
    is_ad: bool = False
    caption_line_1: str = ""
    cc_chunks: list[CCChunk] = Field(default_factory=list)
    manual_tap: bool = False
    co_handles: list[str] = Field(default_factory=list)


class Stage1TriageOutput(BaseModel):
    """Minimal off-device payload emitted by Stage 1 on-device triage.

    NEVER contains raw CC transcripts.
    """

    should_investigate: bool
    trigger_reason: TriggerReason
    trigger_time_sec: float = Field(ge=0.0)
    handle: str
    display_name: str
    is_ad: bool = False
    in_post_brand: str | None = None
    domain: DomainType = "none"
    claim_query: str = ""
    mentioned_entities: list[str] = Field(default_factory=list)
    latency_ms: float = Field(default=0.0, ge=0.0)
    transcript_summary: str | None = Field(default=None, max_length=600)

    @field_validator("transcript_summary", mode="before")
    @classmethod
    def _clean_transcript_summary(cls, value: object) -> object:
        if isinstance(value, str):
            trimmed = value.strip()
            return trimmed or None
        return value

    @model_serializer(mode="wrap")
    def _omit_null_transcript_summary(self, handler):
        data = handler(self)
        if isinstance(data, dict) and data.get("transcript_summary") is None:
            data.pop("transcript_summary", None)
        return data


class Receipt(BaseModel):
    """A single verifiable, dated primary receipt backing a finding."""

    title: str
    source_type: str
    url: str
    date: str
    detail: str


class Stage2Verdict(BaseModel):
    """Final UI-ready verdict adhering to docs/wording-rules.md."""

    level: int = Field(ge=0, le=3)
    badge: str | None = None
    takeaway: str = ""
    receipts: list[Receipt] = Field(default_factory=list)
    tie_category: TieCategory = "none"
    gate2_relevant: bool = False
    identity_resolved: bool = False
    timing_ms: dict[str, float] = Field(default_factory=dict)
    validation_errors: list[str] = Field(default_factory=list)
