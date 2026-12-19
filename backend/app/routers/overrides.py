"""User overrides, selective dependency recompute, version snapshots, and undo."""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field as PydField
from sqlmodel import Session, select

from ..contracts import (
    InsightVersion,
    Override,
    OverrideCreateRequest,
    normalize_tier,
)
from ..db import get_session
from ..llm import GeminiNotConfiguredError, gemini_json
from ..metrics import compute_evidence_strength
from ..models import Evidence, Gap, Insight, MonthlyMetric
from ..privacy import effective_tier_details, mark_stories_stale

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["overrides"])

VALID_INSIGHT_TYPES = {"pattern", "turning_point", "blind_spot", "conflict"}


class _RecomputedInsightLLM(BaseModel):
    type: Literal["pattern", "turning_point", "blind_spot", "conflict"]
    title: str
    claim: str
    cited_evidence_ids: list[str] = PydField(default_factory=list)
    cited_metric_keys: list[str] = PydField(default_factory=list)


def _serialize_override(ov: Override) -> dict[str, Any]:
    return {
        "id": ov.id,
        "dataset_id": ov.dataset_id,
        "target_insight_id": ov.target_insight_id,
        "user_text": ov.user_text,
        "privacy_tier": normalize_tier(ov.privacy_tier, default="private"),
        "active": bool(ov.active),
        "created_at": ov.created_at.isoformat() if ov.created_at else None,
    }


def _snapshot_insight(insight: Insight) -> dict[str, Any]:
    return {
        "id": insight.id,
        "type": insight.type,
        "title": insight.title,
        "claim": insight.claim,
        "months": list(insight.months or []),
        "cited_evidence_ids": list(insight.cited_evidence_ids or []),
        "dropped_evidence_ids": list(insight.dropped_evidence_ids or []),
        "cited_metric_keys": list(insight.cited_metric_keys or []),
        "evidence_strength": insight.evidence_strength,
        "strength_reason": insight.strength_reason,
        "overlaps_gap": bool(insight.overlaps_gap),
        "overlapping_gap_ids": list(insight.overlapping_gap_ids or []),
        "privacy_tier": insight.privacy_tier,
    }


def _diff_payload(session: Session, insight: Insight) -> dict[str, Any]:
    snap = _snapshot_insight(insight)
    tier_info = effective_tier_details(session, insight)
    snap["effective_tier"] = tier_info["effective_tier"]
    snap["effective_tier_reasons"] = tier_info["reasons"]
    return snap


def _next_version_number(session: Session, dataset_id: str, insight_id: str) -> int:
    versions = session.exec(
        select(InsightVersion.version).where(
            InsightVersion.dataset_id == dataset_id,
            InsightVersion.insight_id == insight_id,
        )
    ).all()
    return (max(versions) if versions else 0) + 1


def _find_dependent_insights(
    anchor: Insight,
    all_insights: list[Insight],
) -> list[Insight]:
    """Return anchor plus any insight in the same dataset sharing >=1 cited evidence ID or >=1 month."""
    anchor_ev = set(anchor.cited_evidence_ids or [])
    anchor_months = set(anchor.months or [])
    dependents: list[Insight] = []
    for cand in all_insights:
        if cand.id == anchor.id:
            dependents.append(cand)
            continue
        if anchor_ev and anchor_ev.intersection(set(cand.cited_evidence_ids or [])):
            dependents.append(cand)
            continue
        if anchor_months and anchor_months.intersection(set(cand.months or [])):
            dependents.append(cand)
            continue
    return dependents


def _deterministic_reframe(
    insight: Insight,
    direct_overrides: list[Override],
    related_overrides: list[Override],
) -> tuple[str, str, str]:
    """Graceful fallback when Gemini is unconfigured or unavailable."""
    title = insight.title
    claim = insight.claim
    itype = insight.type if insight.type in VALID_INSIGHT_TYPES else "pattern"

    # Strip any previously appended fallback marker so repeated recomputes stay clean
    claim = re.sub(r"\s*\[(?:Related user|User) context:.*?\]", "", claim).strip()

    all_texts = [ov.user_text.strip() for ov in direct_overrides if ov.user_text.strip()]
    related_texts = [ov.user_text.strip() for ov in related_overrides if ov.user_text.strip()]

    # Light honest reframing for common "X, not Y" / "not burnout" corrections on direct targets
    for note in all_texts:
        lower_note = note.lower()
        if "not burnout" in lower_note and "burnout" in title.lower():
            title = re.sub(r"\bburnout\b", "planned surge", title, flags=re.IGNORECASE)
        if "not burnout" in lower_note and "burnout" in claim.lower():
            claim = re.sub(r"\bburnout\b", "intense push (user notes not burnout)", claim, flags=re.IGNORECASE)
        if note not in claim:
            claim = f"{claim} [User context: {note}]"

    for note in related_texts:
        if note not in claim:
            claim = f"{claim} [Related user context: {note}]"

    return itype, title, claim


def _collect_metrics_for_months(
    session: Session,
    dataset_id: str,
    months: list[str],
) -> list[dict[str, Any]]:
    if not months:
        return []
    rows = session.exec(
        select(MonthlyMetric).where(
            MonthlyMetric.dataset_id == dataset_id,
            MonthlyMetric.month.in_(months),
        )
    ).all()
    return [
        {"month": row.month, "metrics": row.metrics_json}
        for row in sorted(rows, key=lambda r: r.month)
    ]


def _recompute_insight(
    session: Session,
    insight: Insight,
    direct_overrides: list[Override],
    related_overrides: list[Override],
    evidence_by_id: dict[str, Evidence],
    gaps: list[Gap],
) -> None:
    """Recompute one Insight in-place (never touching any Evidence row)."""
    cited_ids = list(insight.cited_evidence_ids or [])
    cited_evidence_payload = [
        {
            "id": ev.id,
            "source_type": ev.source_type,
            "date": ev.timestamp.isoformat(),
            "text": ev.text[:500],
        }
        for eid in cited_ids
        if (ev := evidence_by_id.get(eid)) is not None
    ]
    months = list(insight.months or [])
    metrics_payload = _collect_metrics_for_months(session, insight.dataset_id, months)
    gaps_payload = [
        {
            "id": g.id,
            "source_type": g.source_type,
            "start": g.start.isoformat(),
            "end": g.end.isoformat(),
            "days": g.days,
            "months": g.months,
            "note": g.note,
        }
        for g in gaps
        if set(months).intersection(set(g.months or []))
    ]
    direct_payload = [
        {"id": ov.id, "text": ov.user_text, "scope": "direct_override"}
        for ov in direct_overrides
    ]
    related_payload = [
        {
            "id": ov.id,
            "target_insight_id": ov.target_insight_id,
            "text": ov.user_text,
            "scope": "related_user_context",
        }
        for ov in related_overrides
    ]

    new_type = insight.type if insight.type in VALID_INSIGHT_TYPES else "pattern"
    new_title = insight.title
    new_claim = insight.claim
    new_cited_ids = list(cited_ids)
    new_metric_keys = list(insight.cited_metric_keys or [])

    if not direct_overrides and not related_overrides:
        return

    prompt = f"""You are "Year-in-Review Analyst" recomputing a SINGLE insight after authoritative user context was provided.

STRICT RULES:
1. Treat `direct_overrides` and `related_user_context` as AUTHORITATIVE USER CONTEXT about intent, planning, and interpretation.
2. Reframe `title` and `claim` honestly to reflect the user's context (for example, if the user clarifies a heavy period was a "planned release push, not burnout", frame it as a planned release push rather than burnout) while STILL accurately retaining objective recorded hours, counts, and metrics from the evidence and metrics table.
3. For `related_user_context` items (overrides originally attached to a sibling insight sharing evidence or month), incorporate the context lightly only where genuinely relevant to this insight.
4. Keep `cited_evidence_ids` strictly limited to valid IDs from `VALID EVIDENCE ITEMS` below. Never invent an ID.
5. Keep `cited_metric_keys` in exact `YYYY-MM.<metric_name>` format matching the provided monthly metrics.
6. Never invent activity inside any listed unrecorded gap period.
7. Return `type` as one of: `pattern`, `turning_point`, `blind_spot`, `conflict`.

CURRENT INSIGHT:
{json.dumps(_snapshot_insight(insight), indent=2)}

AUTHORITATIVE DIRECT OVERRIDES ON THIS INSIGHT:
{json.dumps(direct_payload, indent=2)}

RELATED USER CONTEXT (from sibling insights sharing evidence or month):
{json.dumps(related_payload, indent=2)}

VALID EVIDENCE ITEMS (raw records are immutable):
{json.dumps(cited_evidence_payload, indent=2)}

RELEVANT MONTHLY METRICS:
{json.dumps(metrics_payload, indent=2)}

OVERLAPPING UNRECORDED GAPS:
{json.dumps(gaps_payload, indent=2)}
"""
    try:
        llm_res = gemini_json(prompt, _RecomputedInsightLLM, temperature=0.1)
        cand_type = getattr(llm_res, "type", insight.type)
        new_type = cand_type if cand_type in VALID_INSIGHT_TYPES else new_type
        new_title = (llm_res.title or "").strip() or insight.title
        new_claim = (llm_res.claim or "").strip() or insight.claim

        validated_ids = list(
            dict.fromkeys(
                cid.strip()
                for cid in (llm_res.cited_evidence_ids or [])
                if cid and cid.strip() in evidence_by_id
            )
        )
        if validated_ids:
            new_cited_ids = validated_ids

        if llm_res.cited_metric_keys:
            new_metric_keys = list(
                dict.fromkeys(k.strip() for k in llm_res.cited_metric_keys if k and k.strip())
            )
    except (GeminiNotConfiguredError, RuntimeError, Exception) as exc:
        logger.warning(
            "Falling back to deterministic override reframing for insight %s: %s",
            insight.id,
            exc,
        )
        new_type, new_title, new_claim = _deterministic_reframe(
            insight,
            direct_overrides,
            related_overrides,
        )

    # Ensure every persisted cited ID exists in DB
    final_cited_ids = [cid for cid in new_cited_ids if cid in evidence_by_id]
    if not final_cited_ids:
        final_cited_ids = [cid for cid in cited_ids if cid in evidence_by_id]

    supporting_source_types = {
        evidence_by_id[cid].source_type
        for cid in final_cited_ids
        if cid in evidence_by_id
    }
    strength, strength_reason, overlaps_gap, overlapping_gap_ids = compute_evidence_strength(
        supporting_ids=final_cited_ids,
        supporting_source_types=supporting_source_types,
        insight_months=months,
        gaps=gaps,
    )

    insight.type = new_type
    insight.title = new_title
    insight.claim = new_claim
    insight.cited_evidence_ids = final_cited_ids
    insight.cited_metric_keys = new_metric_keys
    insight.evidence_strength = strength
    insight.strength_reason = strength_reason
    insight.overlaps_gap = overlaps_gap
    insight.overlapping_gap_ids = overlapping_gap_ids
    session.add(insight)


def _restore_insight_from_snapshot(session: Session, insight: Insight, snapshot: dict[str, Any]) -> None:
    insight.type = snapshot.get("type", insight.type)
    insight.title = snapshot.get("title", insight.title)
    insight.claim = snapshot.get("claim", insight.claim)
    insight.months = list(snapshot.get("months", insight.months or []))
    insight.cited_evidence_ids = list(snapshot.get("cited_evidence_ids", insight.cited_evidence_ids or []))
    insight.dropped_evidence_ids = list(snapshot.get("dropped_evidence_ids", insight.dropped_evidence_ids or []))
    insight.cited_metric_keys = list(snapshot.get("cited_metric_keys", insight.cited_metric_keys or []))
    insight.evidence_strength = snapshot.get("evidence_strength", insight.evidence_strength)
    insight.strength_reason = snapshot.get("strength_reason", insight.strength_reason)
    insight.overlaps_gap = bool(snapshot.get("overlaps_gap", insight.overlaps_gap))
    insight.overlapping_gap_ids = list(snapshot.get("overlapping_gap_ids", insight.overlapping_gap_ids or []))
    insight.privacy_tier = snapshot.get("privacy_tier", insight.privacy_tier)
    session.add(insight)


@router.get("/overrides")
def list_overrides(
    dataset_id: str = Query(default="default"),
    insight_id: str | None = Query(default=None),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """List overrides (optionally filtered by target_insight_id), newest first."""
    stmt = select(Override).where(Override.dataset_id == dataset_id)
    if insight_id:
        stmt = stmt.where(Override.target_insight_id == insight_id)
    stmt = stmt.order_by(Override.created_at.desc())
    rows = session.exec(stmt).all()
    return [_serialize_override(row) for row in rows]


@router.get("/insights/{insight_id}/versions")
def list_insight_versions(
    insight_id: str,
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """Return InsightVersion snapshot history for an insight, newest first."""
    rows = session.exec(
        select(InsightVersion)
        .where(
            InsightVersion.dataset_id == dataset_id,
            InsightVersion.insight_id == insight_id,
        )
        .order_by(InsightVersion.version.desc(), InsightVersion.created_at.desc())
    ).all()
    return [
        {
            "id": row.id,
            "dataset_id": row.dataset_id,
            "insight_id": row.insight_id,
            "version": row.version,
            "snapshot": row.snapshot_json,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


@router.post("/overrides")
def create_override(
    payload: OverrideCreateRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Create a user override, snapshot dependent insights, selectively recompute them, and return diffs."""
    dataset_id = payload.dataset_id or "default"
    user_text = (payload.user_text or "").strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="Override text cannot be empty.")

    target = session.exec(
        select(Insight).where(
            Insight.dataset_id == dataset_id,
            Insight.id == payload.target_insight_id,
        )
    ).first()
    if target is None:
        raise HTTPException(status_code=404, detail=f"Insight '{payload.target_insight_id}' not found.")

    all_insights = list(
        session.exec(select(Insight).where(Insight.dataset_id == dataset_id)).all()
    )
    dependents = _find_dependent_insights(target, all_insights)
    unchanged_count = max(0, len(all_insights) - len(dependents))

    # Capture BEFORE state (including pre-override effective_tier) before persisting the new override
    before_by_id: dict[str, dict[str, Any]] = {
        ins.id: _diff_payload(session, ins) for ins in dependents
    }
    raw_snapshots: dict[str, dict[str, Any]] = {
        ins.id: _snapshot_insight(ins) for ins in dependents
    }

    override = Override(
        id=str(uuid.uuid4()),
        dataset_id=dataset_id,
        target_insight_id=target.id,
        user_text=user_text,
        privacy_tier=normalize_tier(payload.privacy_tier, default="private"),
        active=True,
    )
    session.add(override)
    session.flush()

    evidences = list(
        session.exec(select(Evidence).where(Evidence.dataset_id == dataset_id)).all()
    )
    evidence_by_id = {ev.id: ev for ev in evidences}
    gaps = list(session.exec(select(Gap).where(Gap.dataset_id == dataset_id)).all())

    active_overrides = list(
        session.exec(
            select(Override)
            .where(
                Override.dataset_id == dataset_id,
                Override.active == True,  # noqa: E712
            )
            .order_by(Override.created_at.asc())
        ).all()
    )

    changed: list[dict[str, Any]] = []
    for ins in dependents:
        version_num = _next_version_number(session, dataset_id, ins.id)
        session.add(
            InsightVersion(
                id=str(uuid.uuid4()),
                dataset_id=dataset_id,
                insight_id=ins.id,
                version=version_num,
                snapshot_json=raw_snapshots[ins.id],
            )
        )

        direct_ovs = [ov for ov in active_overrides if ov.target_insight_id == ins.id]
        related_ovs: list[Override] = []
        if ins.id != target.id:
            related_ovs = [override]

        _recompute_insight(
            session=session,
            insight=ins,
            direct_overrides=direct_ovs,
            related_overrides=related_ovs,
            evidence_by_id=evidence_by_id,
            gaps=gaps,
        )
        session.flush()

        after_state = _diff_payload(session, ins)
        changed.append(
            {
                "insight_id": ins.id,
                "version": version_num,
                "before": before_by_id[ins.id],
                "after": after_state,
            }
        )

    session.commit()
    session.refresh(override)
    stale_marked = mark_stories_stale(session, dataset_id)

    return {
        "override": _serialize_override(override),
        "changed": changed,
        "unchanged_count": unchanged_count,
        "stale_stories_marked": stale_marked,
    }


@router.delete("/overrides/{override_id}")
def undo_override(
    override_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Deactivate an override and restore/recompute affected insights without touching Evidence."""
    override = session.get(Override, override_id)
    if override is None:
        raise HTTPException(status_code=404, detail=f"Override '{override_id}' not found.")

    dataset_id = override.dataset_id
    all_insights = list(
        session.exec(select(Insight).where(Insight.dataset_id == dataset_id)).all()
    )
    insight_by_id = {ins.id: ins for ins in all_insights}
    target = insight_by_id.get(override.target_insight_id)
    dependents = _find_dependent_insights(target, all_insights) if target else []

    before_by_id = {ins.id: _diff_payload(session, ins) for ins in dependents}

    override.active = False
    session.add(override)
    session.flush()

    remaining_active = list(
        session.exec(
            select(Override)
            .where(
                Override.dataset_id == dataset_id,
                Override.active == True,  # noqa: E712
            )
            .order_by(Override.created_at.asc())
        ).all()
    )

    evidences = list(
        session.exec(select(Evidence).where(Evidence.dataset_id == dataset_id)).all()
    )
    evidence_by_id = {ev.id: ev for ev in evidences}
    gaps = list(session.exec(select(Gap).where(Gap.dataset_id == dataset_id)).all())

    changed: list[dict[str, Any]] = []
    for ins in dependents:
        remaining_direct = [ov for ov in remaining_active if ov.target_insight_id == ins.id]
        if not remaining_direct:
            latest_ver = session.exec(
                select(InsightVersion)
                .where(
                    InsightVersion.dataset_id == dataset_id,
                    InsightVersion.insight_id == ins.id,
                )
                .order_by(InsightVersion.version.desc(), InsightVersion.created_at.desc())
            ).first()
            if latest_ver is not None and latest_ver.snapshot_json:
                _restore_insight_from_snapshot(session, ins, latest_ver.snapshot_json)
        else:
            _recompute_insight(
                session=session,
                insight=ins,
                direct_overrides=remaining_direct,
                related_overrides=[],
                evidence_by_id=evidence_by_id,
                gaps=gaps,
            )
        session.flush()
        changed.append(
            {
                "insight_id": ins.id,
                "before": before_by_id[ins.id],
                "after": _diff_payload(session, ins),
            }
        )

    session.commit()
    stale_marked = mark_stories_stale(session, dataset_id)

    return {
        "undone": True,
        "override_id": override_id,
        "changed": changed,
        "stale_stories_marked": stale_marked,
    }
