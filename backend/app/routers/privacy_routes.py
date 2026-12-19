"""Privacy tier PATCH & source listing router (owned by Agent C)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session, select

from ..contracts import TierLevel, TierPatchRequest, normalize_tier
from ..db import get_session
from ..models import Evidence, Insight
from ..privacy import effective_tier_details, mark_stories_stale, most_restrictive_tier

router = APIRouter(prefix="/api", tags=["privacy"])


class SourceTierPatchRequest(BaseModel):
    source_file: str
    privacy_tier: TierLevel
    month: str | None = None
    dataset_id: str = "default"


@router.get("/privacy/sources")
def list_privacy_sources(
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """List ingested source files grouped by source_file with tier breakdown and covered months."""
    rows = list(
        session.exec(
            select(
                Evidence.source_file,
                Evidence.source_type,
                Evidence.privacy_tier,
                Evidence.timestamp,
            ).where(Evidence.dataset_id == dataset_id)
        ).all()
    )

    grouped: dict[str, dict[str, Any]] = {}
    tiers_by_file: dict[str, list[str]] = defaultdict(list)

    for source_file, source_type, privacy_tier, timestamp in rows:
        tier = normalize_tier(privacy_tier)
        if source_file not in grouped:
            grouped[source_file] = {
                "source_file": source_file,
                "source_type": source_type,
                "count": 0,
                "tiers_breakdown": {"private": 0, "team": 0, "public": 0},
                "months": set(),
            }
        entry = grouped[source_file]
        entry["count"] += 1
        entry["tiers_breakdown"][tier] += 1
        tiers_by_file[source_file].append(tier)
        if timestamp is not None:
            entry["months"].add(timestamp.strftime("%Y-%m"))

    results: list[dict[str, Any]] = []
    for source_file in sorted(grouped.keys()):
        entry = grouped[source_file]
        results.append(
            {
                "source_file": entry["source_file"],
                "source_type": entry["source_type"],
                "count": entry["count"],
                "privacy_tier": most_restrictive_tier(tiers_by_file[source_file]),
                "tiers_breakdown": entry["tiers_breakdown"],
                "months": sorted(entry["months"]),
            }
        )
    return results


@router.patch("/privacy/source")
def patch_source_privacy_tier(
    payload: SourceTierPatchRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Update only privacy_tier on Evidence rows matching source_file (and optional YYYY-MM month)."""
    month_filter = payload.month.strip() if payload.month else None
    if month_filter == "":
        month_filter = None

    rows = list(
        session.exec(
            select(Evidence).where(
                Evidence.dataset_id == payload.dataset_id,
                Evidence.source_file == payload.source_file,
            )
        ).all()
    )

    updated_count = 0
    for ev in rows:
        if month_filter is not None and not ev.timestamp.strftime("%Y-%m").startswith(month_filter):
            continue
        ev.privacy_tier = payload.privacy_tier
        session.add(ev)
        updated_count += 1

    if updated_count > 0:
        session.commit()

    stale_marked = mark_stories_stale(session, payload.dataset_id)
    return {
        "source_file": payload.source_file,
        "month": month_filter,
        "privacy_tier": payload.privacy_tier,
        "updated_count": updated_count,
        "stale_stories_marked": stale_marked,
    }


@router.patch("/privacy/evidence/{evidence_id}")
def patch_evidence_privacy_tier(
    evidence_id: str,
    payload: TierPatchRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Update privacy_tier on a single Evidence row without modifying immutable fields."""
    ev = session.get(Evidence, evidence_id)
    if ev is None or ev.dataset_id != payload.dataset_id:
        raise HTTPException(status_code=404, detail="Evidence not found.")

    ev.privacy_tier = payload.privacy_tier
    session.add(ev)
    session.commit()

    stale_marked = mark_stories_stale(session, payload.dataset_id)
    return {
        "evidence_id": evidence_id,
        "privacy_tier": payload.privacy_tier,
        "stale_stories_marked": stale_marked,
    }


@router.patch("/privacy/insight/{insight_id}")
def patch_insight_privacy_tier(
    insight_id: str,
    payload: TierPatchRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Update an Insight's own privacy_tier and return its recomputed effective tier details."""
    ins = session.get(Insight, insight_id)
    if ins is None or ins.dataset_id != payload.dataset_id:
        raise HTTPException(status_code=404, detail="Insight not found.")

    ins.privacy_tier = payload.privacy_tier
    session.add(ins)
    session.commit()
    session.refresh(ins)

    stale_marked = mark_stories_stale(session, payload.dataset_id)
    tier_info = effective_tier_details(session, ins)
    return {
        "insight_id": insight_id,
        "privacy_tier": ins.privacy_tier,
        "effective_tier": str(tier_info["effective_tier"]),
        "effective_tier_reasons": list(tier_info["reasons"]),  # type: ignore[arg-type]
        "stale_stories_marked": stale_marked,
    }
