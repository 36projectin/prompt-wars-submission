"""End-to-end ingestion, metrics, gap detection, journal labeling, synthesis, and verification pipeline."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlmodel import Session, delete, select

from .config import Settings
from .contracts import InsightVersion, MetricSource, Override, Story
from .db import engine
from .privacy import populate_metric_sources
from .llm import (
    GeminiNotConfiguredError,
    LLM_CACHE_PATH,
    label_journal_entries_by_month,
    synthesize_insights,
    verify_insight_citations,
)
from .metrics import compute_evidence_strength, compute_monthly_metrics, detect_gaps
from .models import (
    Evidence,
    Gap,
    Insight,
    InsightEvidenceLink,
    MonthlyMetric,
    PipelineRun,
)
from .parsers import SUPPORTED_EXTENSIONS, parse_file

logger = logging.getLogger(__name__)


def _update_run(
    session: Session,
    run_id: str,
    *,
    stage: str | None = None,
    status: str | None = None,
    progress: int | None = None,
    message: str | None = None,
    error: str | None = None,
    llm_mode: str | None = None,
    summary: dict[str, Any] | None = None,
) -> None:
    run = session.get(PipelineRun, run_id)
    if run is None:
        return
    if stage is not None:
        run.stage = stage
    if status is not None:
        run.status = status
    if progress is not None:
        run.progress = progress
    if message is not None:
        run.message = message
    if error is not None:
        run.error = error
    if llm_mode is not None:
        run.llm_mode = llm_mode
    if summary is not None:
        run.summary = summary
    run.updated_at = datetime.utcnow()
    session.add(run)
    session.commit()


def _clear_dataset(session: Session, dataset_id: str) -> None:
    """Replace a dataset cleanly when reloading/re-uploading a fresh review set."""
    session.exec(delete(InsightVersion).where(InsightVersion.dataset_id == dataset_id))
    session.exec(delete(Override).where(Override.dataset_id == dataset_id))
    session.exec(delete(MetricSource).where(MetricSource.dataset_id == dataset_id))
    session.exec(delete(Story).where(Story.dataset_id == dataset_id))
    session.exec(delete(InsightEvidenceLink).where(InsightEvidenceLink.dataset_id == dataset_id))
    session.exec(delete(Insight).where(Insight.dataset_id == dataset_id))
    session.exec(delete(Gap).where(Gap.dataset_id == dataset_id))
    session.exec(delete(MonthlyMetric).where(MonthlyMetric.dataset_id == dataset_id))
    session.exec(delete(Evidence).where(Evidence.dataset_id == dataset_id))
    session.commit()


def _persist_metrics_and_gaps(
    session: Session,
    dataset_id: str,
    evidences: list[Evidence],
    min_gap_days: int,
) -> tuple[list[MonthlyMetric], dict[str, Any], list[Gap]]:
    # Replace computed metrics & gaps (evidence rows stay immutable!)
    session.exec(delete(Gap).where(Gap.dataset_id == dataset_id))
    session.exec(delete(MonthlyMetric).where(MonthlyMetric.dataset_id == dataset_id))
    session.commit()

    metric_results, summary = compute_monthly_metrics(evidences)
    metric_rows: list[MonthlyMetric] = []
    for mr in metric_results:
        row = MonthlyMetric(
            id=f"{dataset_id}:{mr.month}",
            dataset_id=dataset_id,
            month=mr.month,
            meeting_count=mr.meeting_count,
            meeting_hours=mr.meeting_hours,
            late_evening_hours=mr.late_evening_hours,
            weekend_work_hours=mr.weekend_work_hours,
            longest_focus_block_hours=mr.longest_focus_block_hours,
            spend_total=mr.spend_total,
            spend_variance_vs_mean=mr.spend_variance_vs_mean,
            spend_pct_vs_mean=mr.spend_pct_vs_mean,
            journal_entry_count=mr.journal_entry_count,
            journal_avg_energy=mr.journal_avg_energy,
            project_starts=mr.project_starts,
            project_finishes=mr.project_finishes,
            metrics_json=mr.metrics_dict,
        )
        session.add(row)
        metric_rows.append(row)

    gap_results = detect_gaps(evidences, min_gap_days=min_gap_days)
    gap_rows: list[Gap] = []
    for gr in gap_results:
        gap_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{dataset_id}|gap|{gr.source_type}|{gr.start.isoformat()}|{gr.end.isoformat()}"))
        grow = Gap(
            id=gap_id,
            dataset_id=dataset_id,
            start=gr.start,
            end=gr.end,
            days=gr.days,
            source_type=gr.source_type,
            months=gr.months,
            touched_months=gr.touched_months,
            note=gr.note,
        )
        session.add(grow)
        gap_rows.append(grow)

    session.commit()
    populate_metric_sources(session, dataset_id, evidences)
    return metric_rows, summary, gap_rows


def load_files_from_dir(directory: Path) -> list[tuple[str, bytes]]:
    files: list[tuple[str, bytes]] = []
    if not directory.exists():
        raise FileNotFoundError(f"Demo data directory not found: {directory}")
    for path in sorted(directory.iterdir()):
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            files.append((path.name, path.read_bytes()))
    if not files:
        raise FileNotFoundError(f"No supported files found in {directory}")
    return files


def create_pipeline_run(session: Session, dataset_id: str, settings: Settings) -> PipelineRun:
    run = PipelineRun(
        id=str(uuid.uuid4()),
        dataset_id=dataset_id,
        status="running",
        stage="ingest",
        progress=5,
        message="Starting ingestion...",
        llm_mode="gemini" if settings.gemini_configured else "unconfigured",
        summary={},
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def run_pipeline(
    run_id: str,
    dataset_id: str,
    files: list[tuple[str, bytes]],
    settings: Settings,
) -> None:
    """Execute full Phase 1 pipeline:
    ingest -> deterministic metrics & gaps -> journal signal labeling -> synthesis -> verification.
    """
    with Session(engine) as session:
        try:
            # --- Stage 1: Ingestion into immutable Evidence rows ---
            _update_run(session, run_id, stage="ingest", progress=10, message=f"Parsing {len(files)} file(s) into atomic evidence...")
            _clear_dataset(session, dataset_id)

            evidence_rows: list[Evidence] = []
            counts_by_type: dict[str, int] = {}
            seen_ev_keys: dict[str, int] = {}
            for filename, content in sorted(files, key=lambda pair: pair[0]):
                parsed = parse_file(content, filename)
                for p in parsed:
                    base_key = f"{dataset_id}|{p.source_file}|{p.source_type}|{p.timestamp.isoformat()}|{p.locator}|{p.text[:160]}"
                    occ = seen_ev_keys.get(base_key, 0)
                    seen_ev_keys[base_key] = occ + 1
                    det_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{base_key}#{occ}"))
                    ev = Evidence(
                        id=det_id,
                        dataset_id=dataset_id,
                        source_file=p.source_file,
                        source_type=p.source_type,
                        timestamp=p.timestamp,
                        locator=p.locator,
                        text=p.text,
                        structured=p.structured,
                        privacy_tier=p.privacy_tier,
                    )
                    session.add(ev)
                    evidence_rows.append(ev)
                    counts_by_type[p.source_type] = counts_by_type.get(p.source_type, 0) + 1

            session.commit()

            # --- Stage 2: Deterministic metrics & gap detection (no LLM) ---
            _update_run(
                session,
                run_id,
                stage="metrics",
                progress=30,
                message=f"Ingested {len(evidence_rows)} evidence items. Computing deterministic metrics & gaps...",
                summary={"evidence_count": len(evidence_rows), "counts_by_type": counts_by_type},
            )
            metric_rows, summary, gap_rows = _persist_metrics_and_gaps(
                session, dataset_id, evidence_rows, settings.min_gap_days
            )

            run_summary = {
                "evidence_count": len(evidence_rows),
                "counts_by_type": counts_by_type,
                "months_covered": len(metric_rows),
                "gap_count": len(gap_rows),
                "insight_count": 0,
            }

            has_llm_cache = LLM_CACHE_PATH.exists() and LLM_CACHE_PATH.stat().st_size > 2
            if not settings.gemini_configured and not has_llm_cache:
                _update_run(
                    session,
                    run_id,
                    stage="done",
                    status="completed",
                    progress=100,
                    llm_mode="unconfigured",
                    message=(
                        f"Ingested {len(evidence_rows)} items, computed {len(metric_rows)} months of metrics and {len(gap_rows)} gap(s). "
                        "GEMINI_API_KEY is not set—configure it in .env to run journal labeling, synthesis & verification."
                    ),
                    summary=run_summary,
                )
                return

            # --- Stage 3: Batched Gemini journal signal labeling (one call per month) ---
            journal_entries = [e for e in evidence_rows if e.source_type == "journal"]
            _update_run(
                session,
                run_id,
                stage="journal_signal",
                progress=45,
                message=f"Labeling {len(journal_entries)} journal entries with energy & themes (batched per month)...",
                summary=run_summary,
            )
            if journal_entries:
                labels = label_journal_entries_by_month(settings, journal_entries)
                for ev in journal_entries:
                    lbl = labels.get(ev.id)
                    if lbl is not None and ev.energy is None:
                        ev.energy = lbl["energy"]
                        ev.themes = lbl["themes"]
                        session.add(ev)
                session.commit()
                # Re-compute deterministic metrics so journal_avg_energy is averaged IN CODE
                ev_fresh = list(session.exec(select(Evidence).where(Evidence.dataset_id == dataset_id)).all())
                metric_rows, summary, gap_rows = _persist_metrics_and_gaps(
                    session, dataset_id, ev_fresh, settings.min_gap_days
                )
                evidence_rows = ev_fresh

            # --- Stage 4: Synthesis ---
            _update_run(
                session,
                run_id,
                stage="synthesis",
                progress=65,
                message="Synthesizing grounded insights and detecting cross-source conflicts...",
                summary=run_summary,
            )
            raw_insights = synthesize_insights(settings, metric_rows, summary, gap_rows, evidence_rows)

            # --- Stage 5: Verification (drop bogus IDs + per-pair Gemini support check + strength in code) ---
            _update_run(
                session,
                run_id,
                stage="verification",
                progress=80,
                message=f"Verifying citations across {len(raw_insights)} insight(s)...",
                summary=run_summary,
            )

            evidence_by_id = {e.id: e for e in evidence_rows}
            valid_metric_keys = {
                f"{m.month}.{k}" for m in metric_rows for k in m.metrics_json.keys()
            }

            created_insights = 0
            for idx, raw in enumerate(raw_insights):
                kept_ids, dropped_ids, checks = verify_insight_citations(
                    settings,
                    raw.claim,
                    raw.cited_evidence_ids,
                    evidence_by_id,
                )
                distinct_types = {
                    evidence_by_id[eid].source_type for eid in kept_ids if eid in evidence_by_id
                }
                strength, reason, overlaps_gap, gap_ids = compute_evidence_strength(
                    kept_ids,
                    distinct_types,
                    raw.months,
                    gap_rows,
                )
                # Keep only metric keys that genuinely exist in the metrics table
                verified_metric_keys = [k for k in dict.fromkeys(raw.cited_metric_keys) if k in valid_metric_keys]

                ins_id = f"{raw.id or f'ins-{idx+1}'}"
                # Ensure unique PK across insights
                if session.get(Insight, ins_id) is not None:
                    ins_id = f"{ins_id}-{uuid.uuid4().hex[:6]}"

                insight = Insight(
                    id=ins_id,
                    dataset_id=dataset_id,
                    type=raw.type,
                    title=raw.title,
                    claim=raw.claim,
                    months=sorted(set(raw.months)),
                    cited_evidence_ids=kept_ids,
                    dropped_evidence_ids=dropped_ids,
                    cited_metric_keys=verified_metric_keys,
                    verification_checks=checks,
                    evidence_strength=strength,
                    strength_reason=reason,
                    overlaps_gap=overlaps_gap,
                    overlapping_gap_ids=gap_ids,
                )
                session.add(insight)
                session.flush()

                # Persist normalized dependency links for future phase lineage tracing
                check_reasons = {c["evidence_id"]: c.get("reason", "") for c in checks}
                for eid in kept_ids:
                    link = InsightEvidenceLink(
                        id=str(uuid.uuid4()),
                        dataset_id=dataset_id,
                        insight_id=insight.id,
                        evidence_id=eid,
                        verdict="supports",
                        reason=check_reasons.get(eid),
                    )
                    session.add(link)
                created_insights += 1

                pct = 80 + int(((idx + 1) / max(1, len(raw_insights))) * 18)
                _update_run(
                    session,
                    run_id,
                    stage="verification",
                    progress=min(98, pct),
                    message=f"Verified {idx + 1}/{len(raw_insights)} insight(s)...",
                )

            session.commit()

            run_summary["insight_count"] = created_insights
            _update_run(
                session,
                run_id,
                stage="done",
                status="completed",
                progress=100,
                message=f"Done! {len(evidence_rows)} evidence items, {len(gap_rows)} gap(s), and {created_insights} verified insights ready.",
                summary=run_summary,
            )

        except GeminiNotConfiguredError as exc:
            logger.warning("Gemini not configured: %s", exc)
            _update_run(session, run_id, status="failed", error=str(exc), llm_mode="unconfigured", message=str(exc))
        except Exception as exc:
            logger.exception("Pipeline failed for run %s", run_id)
            _update_run(session, run_id, status="failed", error=str(exc), message=f"Pipeline failed: {exc}")
