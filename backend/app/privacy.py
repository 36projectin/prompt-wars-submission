"""Privacy tier propagation, metric lineage helpers, and story staleness management."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlmodel import Session, delete, select

from .contracts import MetricSource, Override, Story, TIER_ORDER, normalize_tier
from .models import Evidence, Insight


def most_restrictive_tier(tiers: Iterable[str | None], default: str = "team") -> str:
    """Return the most restrictive tier among the provided values (private < team < public)."""
    valid = [normalize_tier(t) for t in tiers if t is not None and str(t).strip().lower() in TIER_ORDER]
    if not valid:
        return default
    return min(valid, key=lambda t: TIER_ORDER[t])


def tier_allowed_for_audience(tier: str, audience: str) -> bool:
    """Check whether an item with `tier` may appear in a story for `audience`."""
    t = normalize_tier(tier)
    aud = str(audience).strip().lower()
    if aud == "public":
        return t == "public"
    if aud == "team":
        return t in ("team", "public")
    return False


def effective_tier_details(session: Session, insight: Insight) -> dict[str, object]:
    """Compute effective privacy tier for an Insight plus human-readable provenance reasons.

    effective_tier(insight) = most restrictive of:
      1. insight.privacy_tier (if explicitly set)
      2. privacy_tier of all cited Evidence rows (insight.cited_evidence_ids)
      3. privacy_tier of Evidence rows behind cited metrics (via MetricSource)
      4. privacy_tier of active Overrides targeting this insight
    """
    tiers: list[str] = []
    reasons: list[str] = []

    if insight.privacy_tier and insight.privacy_tier.strip().lower() in TIER_ORDER:
        t = normalize_tier(insight.privacy_tier)
        tiers.append(t)
        reasons.append(f"insight own tier: {t}")

    cited_ids = list(dict.fromkeys(insight.cited_evidence_ids or []))
    if cited_ids:
        ev_rows = session.exec(
            select(Evidence.id, Evidence.privacy_tier, Evidence.source_file).where(
                Evidence.dataset_id == insight.dataset_id,
                Evidence.id.in_(cited_ids),
            )
        ).all()
        cited_tiers = [normalize_tier(pt) for _eid, pt, _sf in ev_rows]
        if cited_tiers:
            worst_ev = most_restrictive_tier(cited_tiers)
            tiers.append(worst_ev)
            if worst_ev == "private":
                priv_files = sorted({sf for _eid, pt, sf in ev_rows if normalize_tier(pt) == "private"})
                reasons.append(f"cited private evidence ({', '.join(priv_files[:3])})")
            else:
                reasons.append(f"cited evidence min tier: {worst_ev}")

    metric_keys = list(dict.fromkeys(insight.cited_metric_keys or []))
    if metric_keys:
        ms_pairs = session.exec(
            select(MetricSource.metric_key, MetricSource.evidence_id).where(
                MetricSource.dataset_id == insight.dataset_id,
                MetricSource.metric_key.in_(metric_keys),
            )
        ).all()
        ms_ev_ids = list({eid for _mk, eid in ms_pairs})
        if ms_ev_ids:
            ms_ev_rows = session.exec(
                select(Evidence.id, Evidence.privacy_tier, Evidence.source_file).where(
                    Evidence.dataset_id == insight.dataset_id,
                    Evidence.id.in_(ms_ev_ids),
                )
            ).all()
            ms_tier_map = {eid: normalize_tier(pt) for eid, pt, _sf in ms_ev_rows}
            ms_tiers = list(ms_tier_map.values())
            if ms_tiers:
                worst_ms = most_restrictive_tier(ms_tiers)
                tiers.append(worst_ms)
                if worst_ms == "private":
                    priv_metrics = sorted({mk for mk, eid in ms_pairs if ms_tier_map.get(eid) == "private"})
                    reasons.append(f"metric lineage private ({', '.join(priv_metrics[:3])})")
                else:
                    reasons.append(f"metric lineage min tier: {worst_ms}")

    active_overrides = session.exec(
        select(Override).where(
            Override.dataset_id == insight.dataset_id,
            Override.target_insight_id == insight.id,
            Override.active == True,  # noqa: E712
        )
    ).all()
    if active_overrides:
        ov_tiers = [normalize_tier(ov.privacy_tier, default="private") for ov in active_overrides]
        worst_ov = most_restrictive_tier(ov_tiers, default="private")
        tiers.append(worst_ov)
        reasons.append(f"active override min tier: {worst_ov}")

    eff = most_restrictive_tier(tiers, default="team")
    return {"effective_tier": eff, "reasons": reasons}


def effective_tier(session: Session, insight: Insight) -> str:
    """Return the most restrictive privacy tier governing an Insight."""
    return str(effective_tier_details(session, insight)["effective_tier"])


def populate_metric_sources(
    session: Session,
    dataset_id: str,
    evidences: list[Evidence],
) -> int:
    """Rebuild MetricSource lineage rows linking each YYYY-MM.<metric> key to its Evidence IDs."""
    session.exec(delete(MetricSource).where(MetricSource.dataset_id == dataset_id))
    count = 0
    seen: set[tuple[str, str]] = set()

    def add_link(metric_key: str, evidence_id: str) -> None:
        nonlocal count
        pair = (metric_key, evidence_id)
        if pair in seen:
            return
        seen.add(pair)
        session.add(
            MetricSource(
                id=str(uuid.uuid4()),
                dataset_id=dataset_id,
                metric_key=metric_key,
                evidence_id=evidence_id,
            )
        )
        count += 1

    for ev in evidences:
        mk = ev.timestamp.strftime("%Y-%m")
        stype = ev.source_type
        struct = ev.structured or {}
        if stype == "calendar":
            if struct.get("is_all_day"):
                continue
            for mname in (
                "meeting_count",
                "meeting_hours",
                "late_evening_hours",
                "weekend_work_hours",
                "longest_focus_block_hours",
            ):
                add_link(f"{mk}.{mname}", ev.id)
        elif stype == "expense":
            for mname in ("spend_total", "spend_variance_vs_mean", "spend_pct_vs_mean"):
                add_link(f"{mk}.{mname}", ev.id)
        elif stype == "journal":
            for mname in ("journal_entry_count", "journal_avg_energy"):
                add_link(f"{mk}.{mname}", ev.id)
        elif stype == "project":
            for mname in ("project_starts", "project_finishes"):
                add_link(f"{mk}.{mname}", ev.id)

    session.commit()
    return count


def mark_stories_stale(session: Session, dataset_id: str = "default") -> int:
    """Mark all existing Stories for a dataset as stale after a privacy or override change."""
    stories = list(
        session.exec(
            select(Story).where(Story.dataset_id == dataset_id, Story.stale == False)  # noqa: E712
        ).all()
    )
    for st in stories:
        st.stale = True
        session.add(st)
    if stories:
        session.commit()
    return len(stories)
