"""Coverage meter router (owned by Agent E)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from ..db import get_session
from ..models import Evidence, Gap, MonthlyMetric

router = APIRouter(prefix="/api", tags=["coverage"])

DEFAULT_ALL_SOURCES: list[str] = ["calendar", "expense", "journal", "project", "retro"]
DEFAULT_EXPECTED_MONTHLY: list[str] = ["calendar", "expense", "journal", "project"]


@router.get("/coverage")
def get_coverage(
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Compute per-month and overall visible-year source coverage."""
    evidence_rows = session.exec(
        select(Evidence.source_type, Evidence.timestamp).where(
            Evidence.dataset_id == dataset_id
        )
    ).all()

    metric_months = session.exec(
        select(MonthlyMetric.month).where(MonthlyMetric.dataset_id == dataset_id)
    ).all()

    gap_rows = session.exec(
        select(Gap).where(Gap.dataset_id == dataset_id)
    ).all()

    sources_by_month: dict[str, set[str]] = defaultdict(set)
    records_by_month: dict[str, int] = defaultdict(int)
    observed_types: set[str] = set()

    for source_type, ts in evidence_rows:
        month_key = ts.strftime("%Y-%m")
        sources_by_month[month_key].add(source_type)
        records_by_month[month_key] += 1
        observed_types.add(source_type)

    gap_months: set[str] = set()
    for g in gap_rows:
        for m in g.months or []:
            gap_months.add(m)

    all_months = sorted(set(metric_months) | set(sources_by_month.keys()) | gap_months)

    if observed_types:
        all_source_types = sorted(observed_types)
        filtered_expected = [t for t in DEFAULT_EXPECTED_MONTHLY if t in observed_types]
        expected_monthly_types = filtered_expected if filtered_expected else sorted(observed_types)
    else:
        all_source_types = list(DEFAULT_ALL_SOURCES)
        expected_monthly_types = list(DEFAULT_EXPECTED_MONTHLY)

    months_out: list[dict[str, Any]] = []
    covered_cells = 0
    full_coverage_months = 0
    gap_month_count = 0

    for month in all_months:
        present_set = sources_by_month.get(month, set())
        sources_present = sorted(present_set)
        missing_sources = [t for t in expected_monthly_types if t not in present_set]
        expected_hit = len(expected_monthly_types) - len(missing_sources)
        covered_cells += expected_hit

        coverage_pct = (
            round((expected_hit / len(expected_monthly_types)) * 100.0, 1)
            if expected_monthly_types
            else 0.0
        )
        has_gap = month in gap_months
        if has_gap:
            gap_month_count += 1
        if not missing_sources and expected_monthly_types:
            full_coverage_months += 1

        months_out.append(
            {
                "month": month,
                "sources_present": sources_present,
                "missing_sources": missing_sources,
                "source_count": len(sources_present),
                "coverage_pct": coverage_pct,
                "has_gap": has_gap,
                "record_count": records_by_month.get(month, 0),
            }
        )

    total_cells = len(all_months) * len(expected_monthly_types)
    visible_year_pct = round((covered_cells / total_cells) * 100.0, 1) if total_cells else 0.0

    return {
        "dataset_id": dataset_id,
        "visible_year_pct": visible_year_pct,
        "all_source_types": all_source_types,
        "expected_monthly_types": expected_monthly_types,
        "months": months_out,
        "summary": {
            "total_months": len(all_months),
            "gap_months": gap_month_count,
            "full_coverage_months": full_coverage_months,
            "coverage_basis": (
                "Monthly coverage is measured against regular monthly sources "
                f"({', '.join(expected_monthly_types)}); quarterly/irregular sources "
                "such as retro appear in sources_present when recorded."
            ),
        },
    }
