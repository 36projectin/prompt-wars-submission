"""SQLModel tables for Year-in-Review Analyst.

Evidence rows have immutable core fields enforced via a SQLAlchemy before_update listener.
Derived journal signal labels (energy, themes_json) may be populated once when still null.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import DateTime, event, inspect
from sqlalchemy.types import JSON
from sqlmodel import Column, Field, SQLModel


IMMUTABLE_EVIDENCE_FIELDS = (
    "id",
    "dataset_id",
    "source_file",
    "source_type",
    "timestamp",
    "locator",
    "text",
    "structured",
)


class Evidence(SQLModel, table=True):
    __tablename__ = "evidence"

    id: str = Field(primary_key=True)
    dataset_id: str = Field(default="default", index=True)
    source_file: str = Field(index=True)
    source_type: str = Field(index=True)  # calendar | journal | expense | project | retro | note
    timestamp: datetime = Field(sa_column=Column(DateTime(timezone=False), index=True, nullable=False))
    locator: str
    text: str
    structured: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    privacy_tier: str = Field(default="team")  # private | team | public

    # Derived Stage 1 journal signal fields (populated once in code after batched Gemini labeling)
    energy: int | None = Field(default=None)
    themes: list[str] | None = Field(default=None, sa_column=Column(JSON, nullable=True))

    created_at: datetime = Field(default_factory=datetime.utcnow, sa_column=Column(DateTime(timezone=False), nullable=False))


@event.listens_for(Evidence, "before_update")
def _prevent_evidence_mutation(mapper: Any, connection: Any, target: Evidence) -> None:
    state = inspect(target)
    for field_name in IMMUTABLE_EVIDENCE_FIELDS:
        hist = state.attrs[field_name].history
        if hist.has_changes():
            raise ValueError(f"Evidence is immutable once stored; cannot modify '{field_name}'.")
    # Allow one-time signal enrichment only (None -> value)
    for signal_field in ("energy", "themes"):
        hist = state.attrs[signal_field].history
        if hist.has_changes() and hist.deleted and hist.deleted[0] is not None:
            raise ValueError(f"Evidence signal '{signal_field}' is immutable once labeled.")


class MonthlyMetric(SQLModel, table=True):
    __tablename__ = "monthly_metrics"

    id: str = Field(primary_key=True)  # "{dataset_id}:{month}"
    dataset_id: str = Field(default="default", index=True)
    month: str = Field(index=True)  # YYYY-MM

    meeting_count: int = 0
    meeting_hours: float = 0.0
    late_evening_hours: float = 0.0
    weekend_work_hours: float = 0.0
    longest_focus_block_hours: float = 0.0

    spend_total: float = 0.0
    spend_variance_vs_mean: float = 0.0
    spend_pct_vs_mean: float = 0.0

    journal_entry_count: int = 0
    journal_avg_energy: float | None = None

    project_starts: int = 0
    project_finishes: int = 0

    # Complete keyed map for exact traceability
    metrics_json: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))


class Gap(SQLModel, table=True):
    __tablename__ = "gaps"

    id: str = Field(primary_key=True)
    dataset_id: str = Field(default="default", index=True)
    start: date = Field(index=True)
    end: date
    days: int
    source_type: str = Field(index=True)
    months: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    touched_months: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    note: str = ""


class Insight(SQLModel, table=True):
    __tablename__ = "insights"

    id: str = Field(primary_key=True)
    dataset_id: str = Field(default="default", index=True)
    type: str = Field(index=True)  # pattern | turning_point | blind_spot | conflict
    title: str
    claim: str
    months: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    cited_evidence_ids: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    dropped_evidence_ids: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    cited_metric_keys: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    verification_checks: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))

    evidence_strength: str = Field(index=True)  # Strong | Mixed | Thin
    strength_reason: str = ""
    overlaps_gap: bool = False
    overlapping_gap_ids: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    privacy_tier: str | None = Field(default=None)

    created_at: datetime = Field(default_factory=datetime.utcnow, sa_column=Column(DateTime(timezone=False), nullable=False))


class InsightEvidenceLink(SQLModel, table=True):
    """Normalized dependency edge so later phases can trace insight -> evidence lineage."""

    __tablename__ = "insight_evidence_links"

    id: str = Field(primary_key=True)
    dataset_id: str = Field(default="default", index=True)
    insight_id: str = Field(foreign_key="insights.id", index=True)
    evidence_id: str = Field(foreign_key="evidence.id", index=True)
    verdict: str = "supports"
    reason: str | None = None


class PipelineRun(SQLModel, table=True):
    __tablename__ = "pipeline_runs"

    id: str = Field(primary_key=True)
    dataset_id: str = Field(default="default", index=True)
    status: str = Field(default="running")  # running | completed | failed
    stage: str = Field(default="ingest")  # ingest | metrics | journal_signal | synthesis | verification | done
    progress: int = 0
    message: str = ""
    error: str | None = None
    llm_mode: str = "gemini"  # gemini | unconfigured
    summary: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    updated_at: datetime = Field(default_factory=datetime.utcnow, sa_column=Column(DateTime(timezone=False), nullable=False))
