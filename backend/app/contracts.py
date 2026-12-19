"""Shared Phase 2 SQLModel tables and Pydantic contracts.

All parallel feature routers import from here so schemas and table definitions
remain strictly aligned without cross-file conflicts.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field as PydField
from sqlalchemy import DateTime
from sqlalchemy.types import JSON
from sqlmodel import Column, Field, SQLModel

TierLevel = Literal["private", "team", "public"]
TIER_ORDER: dict[str, int] = {"private": 0, "team": 1, "public": 2}


def normalize_tier(tier: str | None, default: str = "team") -> str:
    if not tier:
        return default
    t = str(tier).strip().lower()
    return t if t in TIER_ORDER else default


# --- SQLModel tables ---


class Override(SQLModel, table=True):
    """User-authored correction or context applied to an insight without altering Evidence."""

    __tablename__ = "overrides"

    id: str = Field(primary_key=True)
    dataset_id: str = Field(default="default", index=True)
    target_insight_id: str = Field(index=True)
    user_text: str
    privacy_tier: str = Field(default="private")  # private | team | public
    active: bool = Field(default=True, index=True)
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        sa_column=Column(DateTime(timezone=False), nullable=False),
    )


class InsightVersion(SQLModel, table=True):
    """Immutable snapshot of an Insight before an override recompute."""

    __tablename__ = "insight_versions"

    id: str = Field(primary_key=True)
    dataset_id: str = Field(default="default", index=True)
    insight_id: str = Field(index=True)
    version: int = Field(default=1)
    snapshot_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        sa_column=Column(DateTime(timezone=False), nullable=False),
    )


class MetricSource(SQLModel, table=True):
    """Lineage edge mapping a deterministic metric key (YYYY-MM.metric) to its source Evidence row."""

    __tablename__ = "metric_sources"

    id: str = Field(primary_key=True)
    dataset_id: str = Field(default="default", index=True)
    metric_key: str = Field(index=True)
    evidence_id: str = Field(index=True)


class Story(SQLModel, table=True):
    """Generated shareable year-in-review story gated by tier filtering and leakage checks."""

    __tablename__ = "stories"

    share_id: str = Field(primary_key=True)
    dataset_id: str = Field(default="default", index=True)
    audience: str = Field(index=True)  # public | team
    title: str = Field(default="My Year in Review")
    chapters_json: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    what_i_learned_json: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    excluded_count: int = Field(default=0)
    included_evidence_ids_json: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    check_passed: bool = Field(default=True)
    check_details_json: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    stale: bool = Field(default=False, index=True)
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        sa_column=Column(DateTime(timezone=False), nullable=False),
    )


# --- Shared Pydantic API / LLM contracts ---


class AskRequest(BaseModel):
    question: str
    dataset_id: str = "default"


class AskResponse(BaseModel):
    answer: str
    cited_evidence_ids: list[str] = PydField(default_factory=list)
    cited_metric_keys: list[str] = PydField(default_factory=list)
    strength: Literal["Strong", "Mixed", "Thin"] = "Thin"
    caveats: list[str] = PydField(default_factory=list)
    strength_reason: str = ""
    verification_checks: list[dict[str, Any]] = PydField(default_factory=list)
    related_insight_ids: list[str] = PydField(default_factory=list)


class OverrideCreateRequest(BaseModel):
    target_insight_id: str
    user_text: str
    privacy_tier: TierLevel = "private"
    dataset_id: str = "default"


class PlanItem(BaseModel):
    quarter: Literal["Q1", "Q2", "Q3", "Q4"]
    kind: Literal["goal", "habit", "guardrail"]
    text: str
    justification_insight_ids: list[str] = PydField(default_factory=list)
    risk_flag: str | None = None
    estimated_meeting_hours_per_week: float | None = None
    estimated_projects: int | None = None


class PlanRequest(BaseModel):
    goals: str | None = None
    dataset_id: str = "default"


class StoryRequest(BaseModel):
    audience: Literal["public", "team"] = "public"
    dataset_id: str = "default"
    title: str | None = None


class StoryChapter(BaseModel):
    season: str
    title: str
    narrative: str
    highlights: list[str] = PydField(default_factory=list)
    cited_evidence_ids: list[str] = PydField(default_factory=list)


class StoryDraftLLM(BaseModel):
    title: str
    chapters: list[StoryChapter]
    what_i_learned: list[str] = PydField(default_factory=list)


class TierPatchRequest(BaseModel):
    privacy_tier: TierLevel
    dataset_id: str = "default"
