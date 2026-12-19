"""FastAPI entrypoint for Year-in-Review Analyst."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlmodel import Session, select

from .config import get_settings
from .db import engine, get_session, init_db
from .llm import GeminiNotConfiguredError, LLM_CACHE_PATH, _read_cache
from .models import Evidence, Gap, Insight, MonthlyMetric, PipelineRun
from .parsers import SUPPORTED_EXTENSIONS
from .pipeline import create_pipeline_run, load_files_from_dir, run_pipeline
from .privacy import effective_tier_details
from .routers import (
    ask as ask_router,
    coverage as coverage_router,
    overrides as overrides_router,
    plan as plan_router,
    privacy_routes as privacy_router,
    story as story_router,
)
from .schemas import (
    EvidenceOut,
    GapOut,
    InsightDetailOut,
    InsightOut,
    MetricsResponse,
    MonthlyMetricOut,
    PipelineRunOut,
    ResolvedMetricOut,
    VerificationCheckOut,
)

METRIC_LABELS: dict[str, str] = {
    "meeting_count": "Meetings",
    "meeting_hours": "Meeting hrs",
    "late_evening_hours": "After 8pm hrs",
    "weekend_work_hours": "Weekend hrs",
    "longest_focus_block_hours": "Longest focus (hrs)",
    "spend_total": "Spend ($)",
    "spend_variance_vs_mean": "Spend vs mean ($)",
    "spend_pct_vs_mean": "Spend vs mean (%)",
    "journal_entry_count": "Journal entries",
    "journal_avg_energy": "Avg energy",
    "project_starts": "Project starts",
    "project_finishes": "Project finishes",
}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


settings = get_settings()
app = FastAPI(title="Year-in-Review Analyst API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ask_router.router)
app.include_router(overrides_router.router)
app.include_router(privacy_router.router)
app.include_router(plan_router.router)
app.include_router(story_router.router)
app.include_router(coverage_router.router)


def _ev_to_out(ev: Evidence) -> EvidenceOut:
    return EvidenceOut(
        id=ev.id,
        source_file=ev.source_file,
        source_type=ev.source_type,
        timestamp=ev.timestamp,
        locator=ev.locator,
        text=ev.text,
        structured=ev.structured,
        privacy_tier=ev.privacy_tier,
        energy=ev.energy,
        themes=ev.themes,
    )


def _gap_to_out(g: Gap) -> GapOut:
    return GapOut(
        id=g.id,
        start=g.start,
        end=g.end,
        days=g.days,
        source_type=g.source_type,
        months=g.months,
        touched_months=g.touched_months,
        note=g.note,
    )


def _build_metric_lookup(metric_rows: list[MonthlyMetric]) -> dict[str, Any]:
    lookup: dict[str, Any] = {}
    for m in metric_rows:
        for k, v in m.metrics_json.items():
            lookup[f"{m.month}.{k}"] = v
    return lookup


def _resolve_metrics(cited_keys: list[str], metric_lookup: dict[str, Any]) -> list[ResolvedMetricOut]:
    resolved: list[ResolvedMetricOut] = []
    for key in cited_keys:
        if key not in metric_lookup or "." not in key:
            continue
        month, name = key.split(".", 1)
        resolved.append(ResolvedMetricOut(
            key=key,
            label=METRIC_LABELS.get(name, name),
            value=metric_lookup[key],
            month=month,
        ))
    return resolved


def _insight_to_out(
    ins: Insight,
    metric_lookup: dict[str, Any],
    ev_type_by_id: dict[str, str],
    session: Session | None = None,
) -> InsightOut:
    distinct_types = sorted({ev_type_by_id[eid] for eid in ins.cited_evidence_ids if eid in ev_type_by_id})
    tier_info = (
        effective_tier_details(session, ins)
        if session is not None
        else {"effective_tier": ins.privacy_tier or "team", "reasons": []}
    )
    return InsightOut(
        id=ins.id,
        type=ins.type,
        title=ins.title,
        claim=ins.claim,
        months=ins.months,
        cited_evidence_ids=ins.cited_evidence_ids,
        dropped_evidence_ids=ins.dropped_evidence_ids,
        cited_metric_keys=ins.cited_metric_keys,
        resolved_metrics=_resolve_metrics(ins.cited_metric_keys, metric_lookup),
        verification_checks=[VerificationCheckOut(**c) for c in ins.verification_checks],
        evidence_strength=ins.evidence_strength,
        strength_reason=ins.strength_reason,
        overlaps_gap=ins.overlaps_gap,
        overlapping_gap_ids=ins.overlapping_gap_ids,
        distinct_source_types=distinct_types,
        supporting_count=len(ins.cited_evidence_ids),
        privacy_tier=ins.privacy_tier,
        effective_tier=str(tier_info["effective_tier"]),
        effective_tier_reasons=list(tier_info["reasons"]),  # type: ignore[arg-type]
    )


def _run_to_out(run: PipelineRun) -> PipelineRunOut:
    return PipelineRunOut(
        id=run.id,
        dataset_id=run.dataset_id,
        status=run.status,
        stage=run.stage,
        progress=run.progress,
        message=run.message,
        error=run.error,
        llm_mode=run.llm_mode,
        summary=run.summary,
        updated_at=run.updated_at,
    )


@app.exception_handler(GeminiNotConfiguredError)
async def _handle_gemini_missing(_request: Any, exc: GeminiNotConfiguredError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "detail": str(exc),
            "error_type": "gemini_not_configured",
        },
    )


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "Year-in-Review Analyst API",
        "frontend": "https://prompt-wars-submission-eight.vercel.app",
        "health": "/api/health",
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    s = get_settings()
    try:
        cache_count = len(_read_cache())
    except Exception:
        cache_count = 0
    return {
        "status": "ok",
        "gemini_configured": s.gemini_configured,
        "gemini_model": s.gemini_model,
        "db_dialect": "postgres" if s.database_url.startswith("postgres") else "sqlite",
        "cache_entries": cache_count,
        "cache_bundled": LLM_CACHE_PATH.exists(),
    }


@app.get("/api/status")
def status(
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    s = get_settings()
    ev_count = len(session.exec(select(Evidence.id).where(Evidence.dataset_id == dataset_id)).all())
    gap_count = len(session.exec(select(Gap.id).where(Gap.dataset_id == dataset_id)).all())
    ins_count = len(session.exec(select(Insight.id).where(Insight.dataset_id == dataset_id)).all())
    latest_run = session.exec(
        select(PipelineRun)
        .where(PipelineRun.dataset_id == dataset_id)
        .order_by(PipelineRun.updated_at.desc())
    ).first()
    return {
        "dataset_id": dataset_id,
        "has_data": ev_count > 0,
        "evidence_count": ev_count,
        "gap_count": gap_count,
        "insight_count": ins_count,
        "gemini_configured": s.gemini_configured,
        "gemini_model": s.gemini_model,
        "latest_run": _run_to_out(latest_run).model_dump(mode="json") if latest_run else None,
    }


@app.post("/api/upload")
async def upload_files(
    files: list[UploadFile] = File(...),
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded.")

    loaded: list[tuple[str, bytes]] = []
    for f in files:
        name = f.filename or "upload.txt"
        ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if ext not in SUPPORTED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file '{name}'. Allowed extensions: {', '.join(sorted(SUPPORTED_EXTENSIONS))}",
            )
        data = await f.read()
        if not data:
            continue
        loaded.append((name, data))

    if not loaded:
        raise HTTPException(status_code=400, detail="All uploaded files were empty.")

    s = get_settings()
    run = create_pipeline_run(session, dataset_id, s)
    # Run synchronously inside the request so serverless platforms (Vercel) finish before returning
    run_pipeline(run.id, dataset_id, loaded, s)
    session.expire_all()
    finished = session.get(PipelineRun, run.id) or run
    return {
        "run_id": finished.id,
        "dataset_id": dataset_id,
        "llm_mode": finished.llm_mode,
        "status": finished.status,
        "stage": finished.stage,
        "progress": finished.progress,
        "message": finished.message,
        "error": finished.error,
    }


@app.post("/api/load-demo")
def load_demo(
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    s = get_settings()
    try:
        loaded = load_files_from_dir(s.demo_data_dir)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    run = create_pipeline_run(session, dataset_id, s)
    # Run synchronously inside the request so serverless platforms (Vercel) finish before returning
    run_pipeline(run.id, dataset_id, loaded, s)
    session.expire_all()
    finished = session.get(PipelineRun, run.id) or run
    return {
        "run_id": finished.id,
        "dataset_id": dataset_id,
        "llm_mode": finished.llm_mode,
        "status": finished.status,
        "stage": finished.stage,
        "progress": finished.progress,
        "message": finished.message,
        "error": finished.error,
    }


@app.get("/api/runs/{run_id}", response_model=PipelineRunOut)
def get_run(run_id: str, session: Session = Depends(get_session)) -> PipelineRunOut:
    run = session.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Pipeline run not found.")
    return _run_to_out(run)


@app.get("/api/runs/{run_id}/stream")
async def stream_run(run_id: str) -> StreamingResponse:
    async def event_gen():
        last_payload = ""
        for _ in range(600):  # up to ~5 minutes
            with Session(engine) as session:
                run = session.get(PipelineRun, run_id)
                if run is None:
                    yield f"event: error\ndata: {json.dumps({'error': 'Run not found'})}\n\n"
                    return
                payload = _run_to_out(run).model_dump_json()
                status_val = run.status
            if payload != last_payload:
                yield f"data: {payload}\n\n"
                last_payload = payload
            if status_val in ("completed", "failed"):
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.get("/api/metrics", response_model=MetricsResponse)
def get_metrics(
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> MetricsResponse:
    metric_rows = list(
        session.exec(
            select(MonthlyMetric)
            .where(MonthlyMetric.dataset_id == dataset_id)
            .order_by(MonthlyMetric.month)
        ).all()
    )
    gap_rows = list(
        session.exec(
            select(Gap)
            .where(Gap.dataset_id == dataset_id)
            .order_by(Gap.start)
        ).all()
    )

    months_out = [
        MonthlyMetricOut(
            month=m.month,
            meeting_count=m.meeting_count,
            meeting_hours=m.meeting_hours,
            late_evening_hours=m.late_evening_hours,
            weekend_work_hours=m.weekend_work_hours,
            longest_focus_block_hours=m.longest_focus_block_hours,
            spend_total=m.spend_total,
            spend_variance_vs_mean=m.spend_variance_vs_mean,
            spend_pct_vs_mean=m.spend_pct_vs_mean,
            journal_entry_count=m.journal_entry_count,
            journal_avg_energy=m.journal_avg_energy,
            project_starts=m.project_starts,
            project_finishes=m.project_finishes,
            metrics=m.metrics_json,
        )
        for m in metric_rows
    ]
    yearly_mean_spend = round(
        sum(m.spend_total for m in metric_rows) / len(metric_rows), 2
    ) if metric_rows else 0.0
    energies = [m.journal_avg_energy for m in metric_rows if m.journal_avg_energy is not None]
    summary = {
        "total_meetings": sum(m.meeting_count for m in metric_rows),
        "total_meeting_hours": round(sum(m.meeting_hours for m in metric_rows), 2),
        "total_late_evening_hours": round(sum(m.late_evening_hours for m in metric_rows), 2),
        "total_weekend_work_hours": round(sum(m.weekend_work_hours for m in metric_rows), 2),
        "total_spend": round(sum(m.spend_total for m in metric_rows), 2),
        "yearly_mean_spend": yearly_mean_spend,
        "total_journal_entries": sum(m.journal_entry_count for m in metric_rows),
        "avg_monthly_energy": round(sum(energies) / len(energies), 2) if energies else None,
        "total_project_starts": sum(m.project_starts for m in metric_rows),
        "total_project_finishes": sum(m.project_finishes for m in metric_rows),
        "months_covered": len(metric_rows),
    }

    return MetricsResponse(
        dataset_id=dataset_id,
        months=months_out,
        summary=summary,
        metric_lookup=_build_metric_lookup(metric_rows),
        gaps=[_gap_to_out(g) for g in gap_rows],
    )


@app.get("/api/gaps", response_model=list[GapOut])
def get_gaps(
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> list[GapOut]:
    gap_rows = session.exec(select(Gap).where(Gap.dataset_id == dataset_id).order_by(Gap.start)).all()
    return [_gap_to_out(g) for g in gap_rows]


@app.get("/api/insights", response_model=list[InsightOut])
def get_insights(
    dataset_id: str = Query(default="default"),
    insight_type: str | None = Query(default=None, alias="type"),
    strength: str | None = Query(default=None),
    month: str | None = Query(default=None),
    session: Session = Depends(get_session),
) -> list[InsightOut]:
    metric_rows = list(session.exec(select(MonthlyMetric).where(MonthlyMetric.dataset_id == dataset_id)).all())
    metric_lookup = _build_metric_lookup(metric_rows)

    all_ev_pairs = session.exec(
        select(Evidence.id, Evidence.source_type).where(Evidence.dataset_id == dataset_id)
    ).all()
    ev_type_by_id = {eid: stype for eid, stype in all_ev_pairs}

    rows = list(session.exec(select(Insight).where(Insight.dataset_id == dataset_id)).all())
    # Sort: conflict first, then blind_spot, turning_point, pattern; within each by strength
    type_order = {"conflict": 0, "blind_spot": 1, "turning_point": 2, "pattern": 3}
    strength_order = {"Strong": 0, "Mixed": 1, "Thin": 2}
    rows.sort(key=lambda r: (type_order.get(r.type, 9), strength_order.get(r.evidence_strength, 9), r.months[:1]))

    out: list[InsightOut] = []
    for r in rows:
        if insight_type and r.type != insight_type:
            continue
        if strength and r.evidence_strength.lower() != strength.lower():
            continue
        if month and month not in (r.months or []):
            continue
        out.append(_insight_to_out(r, metric_lookup, ev_type_by_id, session=session))
    return out


@app.get("/api/insights/{insight_id}", response_model=InsightDetailOut)
def get_insight_detail(
    insight_id: str,
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> InsightDetailOut:
    ins = session.get(Insight, insight_id)
    if ins is None or ins.dataset_id != dataset_id:
        raise HTTPException(status_code=404, detail="Insight not found.")

    metric_rows = list(session.exec(select(MonthlyMetric).where(MonthlyMetric.dataset_id == dataset_id)).all())
    metric_lookup = _build_metric_lookup(metric_rows)

    needed_ids = set(ins.cited_evidence_ids) | set(ins.dropped_evidence_ids)
    ev_rows: dict[str, Evidence] = {}
    if needed_ids:
        found = session.exec(
            select(Evidence).where(Evidence.dataset_id == dataset_id, Evidence.id.in_(list(needed_ids)))
        ).all()
        ev_rows = {e.id: e for e in found}

    base = _insight_to_out(ins, metric_lookup, {eid: e.source_type for eid, e in ev_rows.items()}, session=session)
    cited_ev = [_ev_to_out(ev_rows[eid]) for eid in ins.cited_evidence_ids if eid in ev_rows]
    dropped_ev = [_ev_to_out(ev_rows[eid]) for eid in ins.dropped_evidence_ids if eid in ev_rows]

    return InsightDetailOut(**base.model_dump(), cited_evidence=cited_ev, dropped_evidence=dropped_ev)


@app.get("/api/evidence", response_model=list[EvidenceOut])
def list_evidence(
    dataset_id: str = Query(default="default"),
    source_type: str | None = Query(default=None),
    month: str | None = Query(default=None),
    ids: str | None = Query(default=None, description="Comma-separated evidence IDs"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> list[EvidenceOut]:
    query = select(Evidence).where(Evidence.dataset_id == dataset_id)
    if source_type:
        query = query.where(Evidence.source_type == source_type)
    if ids:
        id_list = [i.strip() for i in ids.split(",") if i.strip()]
        if not id_list:
            return []
        query = query.where(Evidence.id.in_(id_list))
    rows = list(session.exec(query.order_by(Evidence.timestamp)).all())
    if month:
        rows = [r for r in rows if r.timestamp.strftime("%Y-%m") == month]
    return [_ev_to_out(r) for r in rows[offset : offset + limit]]


@app.get("/api/evidence/{evidence_id}", response_model=EvidenceOut)
def get_evidence(evidence_id: str, session: Session = Depends(get_session)) -> EvidenceOut:
    ev = session.get(Evidence, evidence_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="Evidence not found.")
    return _ev_to_out(ev)
