"""Pydantic schemas for Gemini structured outputs and API responses."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


# --- Gemini structured output schemas ---

class JournalEntrySignal(BaseModel):
    evidence_id: str
    energy: int = Field(ge=-2, le=2, description="Integer mood/energy score from -2 (depleted) to +2 (energized).")
    themes: list[str] = Field(default_factory=list, max_length=5, description="1 to 4 concise theme tags (1-3 words each).")


class MonthlyJournalSignalsResponse(BaseModel):
    signals: list[JournalEntrySignal]


class RawInsight(BaseModel):
    id: str = Field(description="Short unique slug or id, e.g. ins-mar-conflict.")
    type: Literal["pattern", "turning_point", "blind_spot", "conflict"]
    title: str = Field(description="Concise headline (4-10 words).")
    claim: str = Field(description="Clear, honest, evidence-backed claim. Quote NO numbers outside the metrics table or gap days.")
    months: list[str] = Field(description="Months referenced in YYYY-MM format.")
    cited_evidence_ids: list[str] = Field(description="Exact evidence_id strings copied verbatim from the provided evidence list.")
    cited_metric_keys: list[str] = Field(default_factory=list, description="Exact metric keys, e.g. '2026-08.meeting_hours'.")


class SynthesisResponse(BaseModel):
    insights: list[RawInsight]


class SupportCheckResult(BaseModel):
    verdict: Literal["supports", "partial", "no"]
    reason: str = Field(description="One short sentence explaining whether the cited evidence supports the claim.")


class BatchSupportCheckItem(BaseModel):
    evidence_id: str
    verdict: Literal["supports", "partial", "no"]
    reason: str = Field(description="One short sentence explaining whether this specific evidence chunk supports the claim.")


class BatchSupportCheckResponse(BaseModel):
    checks: list[BatchSupportCheckItem]


# --- API response schemas ---

class EvidenceOut(BaseModel):
    id: str
    source_file: str
    source_type: str
    timestamp: datetime
    locator: str
    text: str
    structured: dict[str, Any]
    privacy_tier: str
    energy: int | None = None
    themes: list[str] | None = None


class MonthlyMetricOut(BaseModel):
    month: str
    meeting_count: int
    meeting_hours: float
    late_evening_hours: float
    weekend_work_hours: float
    longest_focus_block_hours: float
    spend_total: float
    spend_variance_vs_mean: float
    spend_pct_vs_mean: float
    journal_entry_count: int
    journal_avg_energy: float | None
    project_starts: int
    project_finishes: int
    metrics: dict[str, Any]


class GapOut(BaseModel):
    id: str
    start: date
    end: date
    days: int
    source_type: str
    months: list[str]
    touched_months: list[str]
    note: str


class VerificationCheckOut(BaseModel):
    evidence_id: str
    verdict: str
    reason: str = ""
    kept: bool = False


class ResolvedMetricOut(BaseModel):
    key: str
    label: str
    value: float | int | str | None
    month: str


class InsightOut(BaseModel):
    id: str
    type: str
    title: str
    claim: str
    months: list[str]
    cited_evidence_ids: list[str]
    dropped_evidence_ids: list[str]
    cited_metric_keys: list[str]
    resolved_metrics: list[ResolvedMetricOut]
    verification_checks: list[VerificationCheckOut]
    evidence_strength: str
    strength_reason: str
    overlaps_gap: bool
    overlapping_gap_ids: list[str]
    distinct_source_types: list[str]
    supporting_count: int
    privacy_tier: str | None = None
    effective_tier: str = "team"
    effective_tier_reasons: list[str] = Field(default_factory=list)


class InsightDetailOut(InsightOut):
    cited_evidence: list[EvidenceOut]
    dropped_evidence: list[EvidenceOut]


class MetricsResponse(BaseModel):
    dataset_id: str
    months: list[MonthlyMetricOut]
    summary: dict[str, Any]
    metric_lookup: dict[str, Any]
    gaps: list[GapOut]


class PipelineRunOut(BaseModel):
    id: str
    dataset_id: str
    status: str
    stage: str
    progress: int
    message: str
    error: str | None = None
    llm_mode: str
    summary: dict[str, Any]
    updated_at: datetime
