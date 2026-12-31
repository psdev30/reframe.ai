"""Locked JSON contract schemas for Reframe's Claim-First Two-Stage Pipeline.

Privacy boundary:
    `Stage1TriageOutput` is what a lookup is given. The apps include the caption
    and speech: they go to the models only, and are never logged, stored, monitored or
    put into a web search.
    Never add watch-history fields.
"""

from __future__ import annotations

import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_serializer

# Far above any Reel: Instagram allows 2,200 characters in a caption, and three minutes of talk is about 3,500.
MAX_CAPTION_CHARS, MAX_SPEECH_CHARS = 5000, 20000
MAX_CLAIMS = 4
MAX_CLAIM_CHARS = 300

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

ContextCategory = Literal[
    "factual_error",
    "missing_important_context",
    "outdated_information",
    "unverified_or_disputed",
    "none",
]


class Stage1TriageOutput(BaseModel):
    """Stage 1's answer about one Reel, with the Reel's words when the app may share them."""

    should_investigate: bool
    trigger_reason: TriggerReason
    trigger_time_sec: float = Field(ge=0.0)
    handle: str
    display_name: str
    is_ad: bool = False
    in_post_brand: str | None = None
    domain: DomainType = "none"
    claim_query: str = ""  # The strongest claim.
    claims: list[str] = Field(default_factory=list)  # All of them, strongest first. Empty from older apps.
    claim_queries: list[str] = Field(default_factory=list)  # 1-to-1 web search queries for claims. Empty from older apps.
    mentioned_entities: list[str] = Field(default_factory=list)
    latency_ms: float = Field(default=0.0, ge=0.0)
    caption: str = Field(default="", repr=False)
    speech: str = Field(default="", repr=False)  # Everything heard by the time of the lookup.
    visit: UUID | None = None  # A random ID for this viewing of the Reel. For monitoring only.
    seconds_in: int | None = Field(default=None, ge=0)  # Since the Reel appeared. For monitoring only.
    transcript_summary: str | None = Field(default=None, max_length=600)  # From older Android apps. Ignored next to speech.

    @field_validator("caption", "speech")
    @classmethod
    def _cut(cls, value: str, info: ValidationInfo) -> str:
        return value[:MAX_CAPTION_CHARS if info.field_name == "caption" else MAX_SPEECH_CHARS].strip()

    @field_validator("claims")
    @classmethod
    def _tidy_claims(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(c.strip()[:MAX_CLAIM_CHARS] for c in value if c.strip()))[:MAX_CLAIMS]

    @field_validator("claim_queries")
    @classmethod
    def _tidy_claim_queries(cls, value: list[str]) -> list[str]:
        return [q.strip()[:MAX_CLAIM_CHARS] for q in value if isinstance(q, str) and q.strip()][:MAX_CLAIMS]

    @property
    def numbered_claims(self) -> dict[str, str]:
        """Every claim by its number, strongest first. Older apps send only the strongest."""
        return {str(n): claim for n, claim in enumerate(self.claims or [self.claim_query], 1)}

    @property
    def said(self) -> str:
        """The Reel's own words, or "" if the app did not share them."""
        return f"{self.caption}\n{self.speech}".strip()

    @field_validator("transcript_summary", mode="before")
    @classmethod
    def _clean_transcript_summary(cls, value: object) -> object:
        if isinstance(value, str):
            trimmed = value.strip()
            return trimmed or None
        return value

    @model_serializer(mode="wrap")
    def _omit_words_not_shared(self, handler):
        data = handler(self)
        if isinstance(data, dict):
            for key in ("claims", "claim_queries", "caption", "speech", "visit", "seconds_in", "transcript_summary"):
                if not data.get(key):
                    data.pop(key, None)
        return data


class Receipt(BaseModel):
    """A single verifiable, dated primary receipt backing a finding."""

    title: str
    source_type: str
    url: str
    date: str
    detail: str


class ClaimContext(BaseModel):
    """Sourced context on the claim itself, whoever made it."""

    badge: str
    takeaway: str
    context_category: ContextCategory = "none"
    # Sets the badge color and whether a tie leads. "arguable": strong language that no single fact settles.
    # "defensible": some real evidence, not conclusive, and the broader idea is sound.
    finding: Literal["corrected", "arguable", "defensible"] = "corrected"
    receipts: list[Receipt] = Field(default_factory=list)


class Stage2Verdict(BaseModel):
    """Final UI-ready verdict adhering to docs/wording-rules.md."""

    level: int = Field(ge=0, le=3)
    badge: str | None = None
    takeaway: str = ""
    receipts: list[Receipt] = Field(default_factory=list)
    tie_category: TieCategory = "none"
    gate2_relevant: bool = False
    tie_is_strong: bool = False  # Stays true when a wrong claim takes the badge, which is then half amber, half blue.
    identity_resolved: bool = False
    timing_ms: dict[str, float] = Field(default_factory=dict)
    validation_errors: list[str] = Field(default_factory=list)
    claim_context: ClaimContext | None = None
