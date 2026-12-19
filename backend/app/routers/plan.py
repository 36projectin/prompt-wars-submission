"""Next-year plan router (owned by Agent C)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..contracts import Override, PlanItem, PlanRequest
from ..db import get_session
from ..llm import gemini_json
from ..models import Insight, MonthlyMetric
from ..privacy import effective_tier_details

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["plan"])

QUARTERS: tuple[str, ...] = ("Q1", "Q2", "Q3", "Q4")
WEEKS_PER_MONTH = 4.33
OVERCOMMIT_FACTOR = 1.25
OVERCOMMIT_LABEL = "Over-commitment risk"

_LATEST_PLANS: dict[str, dict[str, Any]] = {}


class _PlanLLMOutput(BaseModel):
    summary: str = Field(default="", description="2-3 sentence editorial summary of next year's direction.")
    items: list[PlanItem] = Field(default_factory=list, description="Plan items across Q1-Q4 (aim for 3 per quarter: goal, habit, guardrail).")


def compute_historical_capacity(metrics: list[MonthlyMetric]) -> dict[str, Any]:
    """Deterministically compute capacity baselines and overload months from MonthlyMetric rows."""
    sorted_metrics = sorted(metrics, key=lambda m: m.month)
    n = len(sorted_metrics)
    if n == 0:
        return {
            "months_count": 0,
            "quarters_covered": 0.0,
            "total_projects_finished": 0,
            "avg_projects_finished_per_quarter": 0.0,
            "mean_monthly_meeting_hours": 0.0,
            "avg_meeting_hours_per_week": 0.0,
            "max_sustainable_meeting_hours_per_week": 0.0,
            "max_sustainable_projects_per_quarter": round(1.0 * OVERCOMMIT_FACTOR, 2),
            "overload_months": [],
            "yearly_mean_spend": 0.0,
            "total_spend": 0.0,
            "monthly_meeting_hours_per_week": {},
        }

    quarters = n / 3.0
    total_projects_finished = sum(m.project_finishes for m in sorted_metrics)
    avg_projects_per_quarter = round(total_projects_finished / quarters, 2)

    mean_monthly_meeting_hours = sum(m.meeting_hours for m in sorted_metrics) / n
    avg_meeting_hours_per_week = round(mean_monthly_meeting_hours / WEEKS_PER_MONTH, 2)
    max_sustainable_meeting_hours_per_week = round(avg_meeting_hours_per_week * OVERCOMMIT_FACTOR, 2)
    max_sustainable_projects_per_quarter = round(max(1.0, avg_projects_per_quarter) * OVERCOMMIT_FACTOR, 2)

    overload_months: list[str] = []
    monthly_meeting_hours_per_week: dict[str, float] = {}
    for m in sorted_metrics:
        monthly_meeting_hours_per_week[m.month] = round(m.meeting_hours / WEEKS_PER_MONTH, 2)
        is_overload = (
            (mean_monthly_meeting_hours > 0 and m.meeting_hours > OVERCOMMIT_FACTOR * mean_monthly_meeting_hours)
            or m.late_evening_hours >= 10
            or m.weekend_work_hours >= 6
            or (m.journal_avg_energy is not None and m.journal_avg_energy <= -0.8)
        )
        if is_overload:
            overload_months.append(m.month)

    total_spend = round(sum(m.spend_total for m in sorted_metrics), 2)
    yearly_mean_spend = round(total_spend / n, 2)

    return {
        "months_count": n,
        "quarters_covered": round(quarters, 2),
        "total_projects_finished": total_projects_finished,
        "avg_projects_finished_per_quarter": avg_projects_per_quarter,
        "mean_monthly_meeting_hours": round(mean_monthly_meeting_hours, 2),
        "avg_meeting_hours_per_week": avg_meeting_hours_per_week,
        "max_sustainable_meeting_hours_per_week": max_sustainable_meeting_hours_per_week,
        "max_sustainable_projects_per_quarter": max_sustainable_projects_per_quarter,
        "overload_months": overload_months,
        "yearly_mean_spend": yearly_mean_spend,
        "total_spend": total_spend,
        "monthly_meeting_hours_per_week": monthly_meeting_hours_per_week,
    }


def _build_fallback_plan(
    insights_payload: list[dict[str, Any]],
    capacity: dict[str, Any],
    goals: str | None,
) -> _PlanLLMOutput:
    """Deterministic capacity-grounded fallback when Gemini is unconfigured or errors."""
    all_ids = [ins["id"] for ins in insights_payload]
    priv_ids = [ins["id"] for ins in insights_payload if ins["effective_tier"] == "private"]
    conflict_ids = [ins["id"] for ins in insights_payload if ins["type"] == "conflict"]
    pattern_ids = [ins["id"] for ins in insights_payload if ins["type"] == "pattern"]
    turn_ids = [ins["id"] for ins in insights_payload if ins["type"] == "turning_point"]

    def pick(*groups: list[str]) -> list[str]:
        picked: list[str] = []
        for grp in groups:
            for item_id in grp:
                if item_id not in picked:
                    picked.append(item_id)
                if len(picked) >= 2:
                    return picked
        return picked or all_ids[:2]

    safe_proj = max(1, int(capacity["avg_projects_finished_per_quarter"] or 1))
    safe_hrs = capacity["avg_meeting_hours_per_week"] or 12.0
    overload_note = (
        f"({', '.join(capacity['overload_months'][:3])})"
        if capacity["overload_months"]
        else "(peak periods)"
    )
    goal_prefix = f"Aligned with your focus ({goals.strip()[:80]}): " if goals and goals.strip() else ""

    items = [
        # Q1
        PlanItem(
            quarter="Q1",
            kind="goal",
            text=f"{goal_prefix}Scope and ship {safe_proj} high-leverage project(s) with explicit cut lines before kickoff.",
            justification_insight_ids=pick(pattern_ids, all_ids),
            estimated_meeting_hours_per_week=round(safe_hrs, 1),
            estimated_projects=safe_proj,
        ),
        PlanItem(
            quarter="Q1",
            kind="habit",
            text="Run a biweekly calendar audit comparing perceived calm against actual meeting hours and focus-block length.",
            justification_insight_ids=pick(conflict_ids, all_ids),
            estimated_meeting_hours_per_week=round(safe_hrs * 0.95, 1),
            estimated_projects=0,
        ),
        PlanItem(
            quarter="Q1",
            kind="guardrail",
            text=f"Cap recurring meetings at {capacity['max_sustainable_meeting_hours_per_week'] or 15.0} hrs/week to stay within +25% of baseline.",
            justification_insight_ids=pick(conflict_ids, pattern_ids),
            estimated_meeting_hours_per_week=round(safe_hrs, 1),
            estimated_projects=0,
        ),
        # Q2
        PlanItem(
            quarter="Q2",
            kind="goal",
            text=f"Complete {safe_proj} core deliverable(s) while protecting at least two uninterrupted morning focus blocks weekly.",
            justification_insight_ids=pick(pattern_ids, turn_ids),
            estimated_meeting_hours_per_week=round(safe_hrs, 1),
            estimated_projects=safe_proj,
        ),
        PlanItem(
            quarter="Q2",
            kind="habit",
            text="Log a 3-line monthly check-in pairing subjective energy with objective late-evening and weekend hours.",
            justification_insight_ids=pick(priv_ids, conflict_ids),
            estimated_meeting_hours_per_week=round(safe_hrs * 0.9, 1),
            estimated_projects=0,
        ),
        PlanItem(
            quarter="Q2",
            kind="guardrail",
            text="Decline or convert to async any non-decision meeting added during a release or migration week.",
            justification_insight_ids=pick(conflict_ids, pattern_ids),
            estimated_meeting_hours_per_week=round(safe_hrs, 1),
            estimated_projects=0,
        ),
        # Q3
        PlanItem(
            quarter="Q3",
            kind="goal",
            text=f"Deliver {safe_proj} planned initiative(s) with a pre-scheduled recovery buffer immediately after launch.",
            justification_insight_ids=pick(turn_ids, priv_ids),
            estimated_meeting_hours_per_week=round(safe_hrs * 0.95, 1),
            estimated_projects=safe_proj,
        ),
        PlanItem(
            quarter="Q3",
            kind="habit",
            text="Schedule deliberate low-meeting recovery days mirroring patterns from your strongest energy rebound periods.",
            justification_insight_ids=pick(priv_ids, turn_ids),
            estimated_meeting_hours_per_week=round(safe_hrs * 0.85, 1),
            estimated_projects=0,
        ),
        PlanItem(
            quarter="Q3",
            kind="guardrail",
            text=f"Trigger an immediate scope freeze if after-8pm work or weekend hours approach prior overload months {overload_note}.",
            justification_insight_ids=pick(priv_ids, pattern_ids),
            estimated_meeting_hours_per_week=round(safe_hrs, 1),
            estimated_projects=0,
        ),
        # Q4
        PlanItem(
            quarter="Q4",
            kind="goal",
            text=f"Close out {safe_proj} strategic project(s) and budget any discretionary spend peaks in advance.",
            justification_insight_ids=pick(priv_ids, pattern_ids),
            estimated_meeting_hours_per_week=round(safe_hrs * 0.9, 1),
            estimated_projects=safe_proj,
        ),
        PlanItem(
            quarter="Q4",
            kind="habit",
            text=f"Review spending monthly against your historical mean (${capacity['yearly_mean_spend']:.2f}/mo) before committing to major purchases.",
            justification_insight_ids=pick(priv_ids, all_ids),
            estimated_meeting_hours_per_week=round(safe_hrs * 0.85, 1),
            estimated_projects=0,
        ),
        PlanItem(
            quarter="Q4",
            kind="guardrail",
            text="Close missing-record blind spots with automated monthly export reminders so next year's review stays complete.",
            justification_insight_ids=pick(all_ids),
            estimated_meeting_hours_per_week=round(safe_hrs * 0.85, 1),
            estimated_projects=0,
        ),
    ]
    return _PlanLLMOutput(
        summary=(
            "Capacity-grounded deterministic plan generated from your verified metrics and insights "
            "(including private records for your personal planning only)."
        ),
        items=items,
    )


def _apply_deterministic_checks(
    items: list[PlanItem],
    valid_insight_ids: set[str],
    capacity: dict[str, Any],
) -> tuple[list[PlanItem], list[str], dict[str, dict[str, Any]]]:
    """Filter invalid citations and flag quarters exceeding historical capacity by >25%."""
    cleaned_items: list[PlanItem] = []
    for item in items:
        deduped_valid = list(
            dict.fromkeys(iid for iid in (item.justification_insight_ids or []) if iid in valid_insight_ids)
        )
        cleaned_items.append(
            item.model_copy(
                update={
                    "justification_insight_ids": deduped_valid,
                    "risk_flag": None,
                }
            )
        )

    avg_proj = float(capacity.get("avg_projects_finished_per_quarter") or 0.0)
    avg_mh = float(capacity.get("avg_meeting_hours_per_week") or 0.0)
    max_proj_threshold = avg_proj * OVERCOMMIT_FACTOR
    max_mh_threshold = avg_mh * OVERCOMMIT_FACTOR

    overcommit_quarters: list[str] = []
    quarter_loads: dict[str, dict[str, Any]] = {}

    for q in QUARTERS:
        q_indices = [idx for idx, it in enumerate(cleaned_items) if it.quarter == q]
        q_items = [cleaned_items[idx] for idx in q_indices]

        has_est_projects = any(it.estimated_projects is not None for it in q_items)
        if has_est_projects:
            planned_projects = sum(int(it.estimated_projects or 0) for it in q_items)
        else:
            planned_projects = sum(1 for it in q_items if it.kind == "goal")

        mh_values = [float(it.estimated_meeting_hours_per_week) for it in q_items if it.estimated_meeting_hours_per_week is not None]
        planned_meeting_hrs_wk = round(max(mh_values), 2) if mh_values else 0.0

        reasons: list[str] = []
        if avg_proj > 0 and planned_projects > max_proj_threshold:
            reasons.append(
                f"Planned {planned_projects} project(s) exceeds +25% threshold ({max_proj_threshold:.2f}/qtr; avg {avg_proj:.2f}/qtr)."
            )
        if avg_mh > 0 and planned_meeting_hrs_wk > max_mh_threshold:
            reasons.append(
                f"Estimated {planned_meeting_hrs_wk:.1f} meeting hrs/wk exceeds +25% threshold ({max_mh_threshold:.2f} hrs/wk; avg {avg_mh:.2f} hrs/wk)."
            )

        overloaded = len(reasons) > 0
        if overloaded:
            overcommit_quarters.append(q)
            flagged_any = False
            for idx in q_indices:
                it = cleaned_items[idx]
                should_flag = (
                    it.kind == "goal"
                    or (avg_mh > 0 and it.estimated_meeting_hours_per_week is not None and it.estimated_meeting_hours_per_week > max_mh_threshold)
                )
                if should_flag:
                    cleaned_items[idx] = it.model_copy(update={"risk_flag": OVERCOMMIT_LABEL})
                    flagged_any = True
            if not flagged_any and q_indices:
                first_idx = q_indices[0]
                cleaned_items[first_idx] = cleaned_items[first_idx].model_copy(update={"risk_flag": OVERCOMMIT_LABEL})

        quarter_loads[q] = {
            "planned_projects": planned_projects,
            "planned_meeting_hours_per_week": planned_meeting_hrs_wk,
            "max_sustainable_projects": round(max_proj_threshold, 2) if avg_proj > 0 else float(capacity.get("max_sustainable_projects_per_quarter", 1.25)),
            "max_sustainable_meeting_hours_per_week": round(max_mh_threshold, 2) if avg_mh > 0 else float(capacity.get("max_sustainable_meeting_hours_per_week", 0.0)),
            "overloaded": overloaded,
            "reasons": reasons,
        }

    return cleaned_items, overcommit_quarters, quarter_loads


def _render_plan_markdown(
    *,
    summary: str,
    goals: str | None,
    capacity: dict[str, Any],
    items: list[PlanItem],
    overcommit_quarters: list[str],
    quarter_loads: dict[str, dict[str, Any]],
    insight_titles: dict[str, str],
    used_private_insights: bool,
    generated_at: str,
) -> str:
    lines: list[str] = [
        "# Personal Next-Year Plan",
        "",
        f"_Generated: {generated_at}_",
        "",
    ]
    if used_private_insights:
        lines.append("> **Private plan notice:** Incorporates private insights for personal reflection only. Do not share verbatim on public stories.")
        lines.append("")
    if goals and goals.strip():
        lines.append(f"**Stated focus:** {goals.strip()}")
        lines.append("")
    if summary.strip():
        lines.append(summary.strip())
        lines.append("")

    lines.extend([
        "## Historical Capacity Baseline",
        "",
        f"- **Avg projects finished / quarter:** {capacity['avg_projects_finished_per_quarter']}",
        f"- **+25% sustainable projects guardrail:** {capacity['max_sustainable_projects_per_quarter']} / quarter",
        f"- **Avg meeting hours / week:** {capacity['avg_meeting_hours_per_week']}",
        f"- **+25% sustainable meeting guardrail:** {capacity['max_sustainable_meeting_hours_per_week']} hrs / week",
        f"- **Overload months:** {', '.join(capacity['overload_months']) if capacity['overload_months'] else 'None detected'}",
        f"- **Yearly mean spend:** ${capacity['yearly_mean_spend']:.2f} / month (total ${capacity['total_spend']:.2f})",
        "",
    ])

    if overcommit_quarters:
        lines.append(f"> **Over-commitment risk flagged in:** {', '.join(overcommit_quarters)}")
        lines.append("")

    for q in QUARTERS:
        q_items = [it for it in items if it.quarter == q]
        q_load = quarter_loads.get(q, {})
        header = f"## {q}"
        if q in overcommit_quarters:
            header += f" — {OVERCOMMIT_LABEL}"
        lines.append(header)
        lines.append("")
        if q_load:
            lines.append(
                f"_Planned load: {q_load.get('planned_projects', 0)} project(s), "
                f"{q_load.get('planned_meeting_hours_per_week', 0):.1f} meeting hrs/wk_"
            )
            if q_load.get("reasons"):
                for reason in q_load["reasons"]:
                    lines.append(f"- ⚠️ {reason}")
            lines.append("")

        for it in q_items:
            kind_label = it.kind.capitalize()
            flag_suffix = f" **[{it.risk_flag}]**" if it.risk_flag else ""
            lines.append(f"- **{kind_label}:** {it.text}{flag_suffix}")
            meta_bits: list[str] = []
            if it.estimated_projects is not None and it.estimated_projects > 0:
                meta_bits.append(f"est. {it.estimated_projects} project(s)")
            if it.estimated_meeting_hours_per_week is not None:
                meta_bits.append(f"est. {it.estimated_meeting_hours_per_week:.1f} meeting hrs/wk")
            if meta_bits:
                lines.append(f"  - Load estimate: {', '.join(meta_bits)}")
            if it.justification_insight_ids:
                cited = [
                    f"`{iid}` ({insight_titles[iid]})" if iid in insight_titles else f"`{iid}`"
                    for iid in it.justification_insight_ids
                ]
                lines.append(f"  - Justified by: {', '.join(cited)}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


@router.post("/plan")
def generate_plan(
    payload: PlanRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Generate a private, capacity-grounded Next-Year Plan using ALL insights (including private)."""
    dataset_id = payload.dataset_id or "default"

    metrics = list(
        session.exec(
            select(MonthlyMetric)
            .where(MonthlyMetric.dataset_id == dataset_id)
            .order_by(MonthlyMetric.month)
        ).all()
    )
    capacity = compute_historical_capacity(metrics)

    insights = list(
        session.exec(
            select(Insight).where(Insight.dataset_id == dataset_id)
        ).all()
    )
    overrides = list(
        session.exec(
            select(Override).where(
                Override.dataset_id == dataset_id,
                Override.active == True,  # noqa: E712
            )
        ).all()
    )

    insights_payload: list[dict[str, Any]] = []
    insight_titles: dict[str, str] = {}
    used_private_insights = False
    for ins in insights:
        tier_info = effective_tier_details(session, ins)
        eff_tier = str(tier_info["effective_tier"])
        if eff_tier == "private":
            used_private_insights = True
        insight_titles[ins.id] = ins.title
        insights_payload.append(
            {
                "id": ins.id,
                "type": ins.type,
                "title": ins.title,
                "claim": ins.claim,
                "months": ins.months,
                "evidence_strength": ins.evidence_strength,
                "effective_tier": eff_tier,
            }
        )

    valid_insight_ids = {ins.id for ins in insights}
    overrides_payload = [
        {
            "target_insight_id": ov.target_insight_id,
            "user_text": ov.user_text,
            "privacy_tier": ov.privacy_tier,
        }
        for ov in overrides
    ]

    goals_text = payload.goals.strip() if payload.goals and payload.goals.strip() else "Sustainable, honest progress grounded in last year's evidence."

    prompt = f"""You are crafting a strictly PRIVATE personal Next-Year Plan for an honest Year-in-Review Analyst.

Because this plan is private to the user, you MUST incorporate ALL confirmed insights below — INCLUDING `private` insights (such as October spending spikes or September energy recovery / journal entries) when present.

STRICT RULES:
1. Return `items` with 3 items per quarter for Q1, Q2, Q3, and Q4 (12 items total): one `goal`, one `habit`, and one `guardrail` per quarter.
2. Stay realistic relative to the user's HISTORICAL CAPACITY below. Do NOT casually plan more than +25% above `avg_projects_finished_per_quarter` or `avg_meeting_hours_per_week` unless explicitly requested by the user's stated goals.
3. For every item, provide realistic `estimated_projects` (integer, typically 0 for habits/guardrails and >=1 for goals) and `estimated_meeting_hours_per_week` (number).
4. In `justification_insight_ids`, copy exact `id` strings verbatim from CONFIRMED INSIGHTS below. Never invent IDs. Reference private insights directly when relevant.
5. Account for all USER OVERRIDES (they correct or add context to insights).
6. Keep prose calm, concrete, and practical.

USER'S STATED GOALS / FOCUS FOR NEXT YEAR:
{goals_text}

HISTORICAL CAPACITY BASELINE:
{json.dumps(capacity, indent=2)}

CONFIRMED INSIGHTS (including private):
{json.dumps(insights_payload, indent=2)}

ACTIVE USER OVERRIDES:
{json.dumps(overrides_payload, indent=2)}
"""

    llm_mode = "gemini"
    try:
        llm_out = gemini_json(prompt, _PlanLLMOutput, temperature=0.2)
    except Exception as exc:
        logger.warning("Plan Gemini call failed; using deterministic fallback: %s", exc)
        llm_mode = "fallback"
        llm_out = _build_fallback_plan(insights_payload, capacity, payload.goals)

    cleaned_items, overcommit_quarters, quarter_loads = _apply_deterministic_checks(
        llm_out.items,
        valid_insight_ids,
        capacity,
    )

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    markdown = _render_plan_markdown(
        summary=llm_out.summary,
        goals=payload.goals,
        capacity=capacity,
        items=cleaned_items,
        overcommit_quarters=overcommit_quarters,
        quarter_loads=quarter_loads,
        insight_titles=insight_titles,
        used_private_insights=used_private_insights,
        generated_at=generated_at,
    )

    result: dict[str, Any] = {
        "dataset_id": dataset_id,
        "generated_at": generated_at,
        "goals": payload.goals,
        "summary": llm_out.summary,
        "llm_mode": llm_mode,
        "used_private_insights": used_private_insights,
        "capacity": capacity,
        "items": [it.model_dump(mode="json") for it in cleaned_items],
        "overcommit_quarters": overcommit_quarters,
        "quarter_loads": quarter_loads,
        "insight_titles": insight_titles,
        "markdown": markdown,
    }
    _LATEST_PLANS[dataset_id] = result
    return result


@router.get("/plan/latest")
def get_latest_plan(dataset_id: str = Query(default="default")) -> dict[str, Any]:
    """Return the most recently generated Next-Year Plan for a dataset."""
    plan = _LATEST_PLANS.get(dataset_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="No next-year plan has been generated yet.")
    return plan
