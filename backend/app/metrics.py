"""Deterministic pure-Python metrics and gap detection (ZERO LLM calls)."""

from __future__ import annotations

import calendar
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

WORKDAY_START = time(9, 0)
WORKDAY_END = time(18, 0)
LATE_EVENING_START = time(20, 0)

START_VERBS = {"start", "started", "kickoff", "kick-off", "begin", "began", "initiated"}
FINISH_VERBS = {"finish", "finished", "complete", "completed", "shipped", "launch", "launched", "done", "closed"}


@dataclass
class EvidenceLike:
    """Minimal protocol-compatible record used for pure unit testing without DB."""
    source_type: str
    timestamp: datetime
    structured: dict[str, Any] = field(default_factory=dict)
    energy: int | None = None


@dataclass
class MonthlyMetricResult:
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
    metrics_dict: dict[str, Any]


@dataclass
class GapResult:
    start: date
    end: date
    days: int
    source_type: str
    months: list[str]
    touched_months: list[str]
    note: str


def _month_key(d: date | datetime) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _iter_months(start_month: tuple[int, int], end_month: tuple[int, int]) -> list[str]:
    y, m = start_month
    ey, em = end_month
    out: list[str] = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


def _overlap_hours(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> float:
    lo = max(a_start, b_start)
    hi = min(a_end, b_end)
    if hi <= lo:
        return 0.0
    return (hi - lo).total_seconds() / 3600.0


def _merge_intervals(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda x: x[0])
    merged = [ordered[0]]
    for s, e in ordered[1:]:
        prev_s, prev_e = merged[-1]
        if s <= prev_e:
            merged[-1] = (prev_s, max(prev_e, e))
        else:
            merged.append((s, e))
    return merged


def _event_bounds(item: Any) -> tuple[datetime, datetime]:
    """Extract (start, end) naive datetimes from a calendar Evidence item."""
    struct = getattr(item, "structured", None) or {}
    start_raw = struct.get("start")
    end_raw = struct.get("end")
    start_dt = datetime.fromisoformat(start_raw) if isinstance(start_raw, str) else item.timestamp
    if start_dt.tzinfo is not None:
        start_dt = start_dt.replace(tzinfo=None)
    if isinstance(end_raw, str):
        end_dt = datetime.fromisoformat(end_raw)
        if end_dt.tzinfo is not None:
            end_dt = end_dt.replace(tzinfo=None)
    else:
        mins = float(struct.get("duration_minutes", 30.0) or 30.0)
        end_dt = start_dt + timedelta(minutes=mins)
    if end_dt <= start_dt:
        end_dt = start_dt + timedelta(minutes=30)
    return start_dt, end_dt


def compute_monthly_metrics(evidences: list[Any]) -> tuple[list[MonthlyMetricResult], dict[str, Any]]:
    """Compute deterministic monthly metrics for all months spanned by `evidences`."""
    if not evidences:
        return [], {
            "total_meetings": 0,
            "total_meeting_hours": 0.0,
            "total_late_evening_hours": 0.0,
            "total_weekend_work_hours": 0.0,
            "total_spend": 0.0,
            "yearly_mean_spend": 0.0,
            "total_journal_entries": 0,
            "overall_avg_energy": None,
            "total_project_starts": 0,
            "total_project_finishes": 0,
            "months_covered": 0,
        }

    timestamps = [e.timestamp for e in evidences]
    min_dt = min(timestamps)
    max_dt = max(timestamps)
    months = _iter_months((min_dt.year, min_dt.month), (max_dt.year, max_dt.month))

    meeting_count: dict[str, int] = defaultdict(int)
    meeting_hours: dict[str, float] = defaultdict(float)
    late_evening_hours: dict[str, float] = defaultdict(float)
    weekend_work_hours: dict[str, float] = defaultdict(float)
    day_busy_intervals: dict[date, list[tuple[datetime, datetime]]] = defaultdict(list)

    spend_total: dict[str, float] = defaultdict(float)
    journal_count: dict[str, int] = defaultdict(int)
    journal_energies: dict[str, list[int]] = defaultdict(list)
    project_starts: dict[str, int] = defaultdict(int)
    project_finishes: dict[str, int] = defaultdict(int)

    for ev in evidences:
        stype = ev.source_type
        mk = _month_key(ev.timestamp)
        struct = getattr(ev, "structured", None) or {}

        if stype == "calendar":
            if struct.get("is_all_day"):
                continue
            start_dt, end_dt = _event_bounds(ev)
            meeting_count[mk] += 1

            # Walk each calendar day touched by [start_dt, end_dt)
            cur_day = start_dt.date()
            last_day = (end_dt - timedelta(microseconds=1)).date()
            while cur_day <= last_day:
                day_start = datetime.combine(cur_day, time.min)
                day_end = day_start + timedelta(days=1)
                day_mk = _month_key(cur_day)

                hrs = _overlap_hours(start_dt, end_dt, day_start, day_end)
                if hrs > 0:
                    meeting_hours[day_mk] += hrs
                    if cur_day.weekday() >= 5:
                        weekend_work_hours[day_mk] += hrs
                    late_start = datetime.combine(cur_day, LATE_EVENING_START)
                    late_evening_hours[day_mk] += _overlap_hours(start_dt, end_dt, late_start, day_end)

                    work_s = datetime.combine(cur_day, WORKDAY_START)
                    work_e = datetime.combine(cur_day, WORKDAY_END)
                    lo = max(start_dt, work_s)
                    hi = min(end_dt, work_e)
                    if hi > lo:
                        day_busy_intervals[cur_day].append((lo, hi))
                cur_day += timedelta(days=1)

        elif stype == "expense":
            try:
                amt = float(struct.get("amount", 0.0) or 0.0)
            except (TypeError, ValueError):
                amt = 0.0
            spend_total[mk] += amt

        elif stype == "journal":
            journal_count[mk] += 1
            energy = getattr(ev, "energy", None)
            if energy is not None:
                journal_energies[mk].append(int(energy))

        elif stype == "project":
            ev_tok = str(struct.get("event", "")).strip().lower()
            st_tok = str(struct.get("status", "")).strip().lower()
            if ev_tok in START_VERBS or st_tok in START_VERBS:
                project_starts[mk] += 1
            if ev_tok in FINISH_VERBS or st_tok in FINISH_VERBS:
                project_finishes[mk] += 1

    # Yearly mean spend across all covered months
    yearly_mean_spend = sum(spend_total[m] for m in months) / len(months) if months else 0.0
    all_energies = [val for vals in journal_energies.values() for val in vals]

    results: list[MonthlyMetricResult] = []
    for mk in months:
        yr, mo = (int(p) for p in mk.split("-"))
        num_days = calendar.monthrange(yr, mo)[1]
        longest_focus = 0.0
        for d_num in range(1, num_days + 1):
            cur_day = date(yr, mo, d_num)
            if cur_day.weekday() >= 5:
                continue
            ws = datetime.combine(cur_day, WORKDAY_START)
            we = datetime.combine(cur_day, WORKDAY_END)
            merged = _merge_intervals(day_busy_intervals.get(cur_day, []))
            cursor = ws
            for bs, be in merged:
                if bs > cursor:
                    longest_focus = max(longest_focus, (bs - cursor).total_seconds() / 3600.0)
                if be > cursor:
                    cursor = be
            if we > cursor:
                longest_focus = max(longest_focus, (we - cursor).total_seconds() / 3600.0)

        m_spend = round(spend_total[mk], 2)
        m_var = round(m_spend - yearly_mean_spend, 2)
        m_pct = round(((m_spend - yearly_mean_spend) / yearly_mean_spend) * 100.0, 1) if yearly_mean_spend > 0 else 0.0
        m_energies = journal_energies[mk]
        avg_energy = round(sum(m_energies) / len(m_energies), 2) if m_energies else None

        m_dict = {
            "meeting_count": meeting_count[mk],
            "meeting_hours": round(meeting_hours[mk], 2),
            "late_evening_hours": round(late_evening_hours[mk], 2),
            "weekend_work_hours": round(weekend_work_hours[mk], 2),
            "longest_focus_block_hours": round(longest_focus, 2),
            "spend_total": m_spend,
            "spend_variance_vs_mean": m_var,
            "spend_pct_vs_mean": m_pct,
            "journal_entry_count": journal_count[mk],
            "journal_avg_energy": avg_energy,
            "project_starts": project_starts[mk],
            "project_finishes": project_finishes[mk],
        }
        results.append(MonthlyMetricResult(
            month=mk,
            meeting_count=m_dict["meeting_count"],
            meeting_hours=m_dict["meeting_hours"],
            late_evening_hours=m_dict["late_evening_hours"],
            weekend_work_hours=m_dict["weekend_work_hours"],
            longest_focus_block_hours=m_dict["longest_focus_block_hours"],
            spend_total=m_dict["spend_total"],
            spend_variance_vs_mean=m_dict["spend_variance_vs_mean"],
            spend_pct_vs_mean=m_dict["spend_pct_vs_mean"],
            journal_entry_count=m_dict["journal_entry_count"],
            journal_avg_energy=m_dict["journal_avg_energy"],
            project_starts=m_dict["project_starts"],
            project_finishes=m_dict["project_finishes"],
            metrics_dict=m_dict,
        ))

    summary = {
        "total_meetings": sum(r.meeting_count for r in results),
        "total_meeting_hours": round(sum(r.meeting_hours for r in results), 2),
        "total_late_evening_hours": round(sum(r.late_evening_hours for r in results), 2),
        "total_weekend_work_hours": round(sum(r.weekend_work_hours for r in results), 2),
        "total_spend": round(sum(r.spend_total for r in results), 2),
        "yearly_mean_spend": round(yearly_mean_spend, 2),
        "total_journal_entries": sum(r.journal_entry_count for r in results),
        "overall_avg_energy": round(sum(all_energies) / len(all_energies), 2) if all_energies else None,
        "total_project_starts": sum(r.project_starts for r in results),
        "total_project_finishes": sum(r.project_finishes for r in results),
        "months_covered": len(results),
    }
    return results, summary


def _months_in_span(span_start: date, span_end: date) -> tuple[list[str], list[str]]:
    """Return (significant_months, touched_months) for a date span [span_start, span_end].

    A month is 'significant' if the gap covers >= 7 days inside that month. This avoids
    falsely tagging neighboring active months (e.g., May with 9 entries ending May 29) as
    overlapping a June journal gap (May 30 – Jul 1).
    """
    counts: dict[str, int] = defaultdict(int)
    cur = span_start
    while cur <= span_end:
        counts[_month_key(cur)] += 1
        cur += timedelta(days=1)
    touched = sorted(counts.keys())
    significant = [m for m in touched if counts[m] >= 7]
    if not significant:
        significant = touched
    return significant, touched


def _is_regular_source(source_type: str, unique_dates: list[date], period_start: date, period_end: date) -> bool:
    """Determine if a non-journal source is regular enough that a 21+ day silence is a Gap."""
    if source_type == "retro":
        return False  # Quarterly by design
    if source_type == "journal":
        return True
    if len(unique_dates) < 12:
        return False
    active_months = {_month_key(d) for d in unique_dates}
    if len(active_months) < 6:
        return False
    diffs = [(unique_dates[i] - unique_dates[i - 1]).days for i in range(1, len(unique_dates))]
    if not diffs:
        return False
    median_gap = statistics.median(diffs)
    return median_gap <= 10.0


def detect_gaps(evidences: list[Any], min_gap_days: int = 21) -> list[GapResult]:
    """Detect any span of `min_gap_days`+ days with no journal entries or no evidence from a regular source."""
    if not evidences:
        return []

    by_source: dict[str, list[date]] = defaultdict(list)
    all_dates: list[date] = []
    for ev in evidences:
        d = ev.timestamp.date()
        all_dates.append(d)
        by_source[ev.source_type].append(d)

    min_d = min(all_dates)
    max_d = max(all_dates)
    # If dataset spans a single year across >= 10 months, treat full calendar year as review window
    distinct_months = {_month_key(d) for d in all_dates}
    if min_d.year == max_d.year and len(distinct_months) >= 10:
        period_start = date(min_d.year, 1, 1)
        period_end = date(min_d.year, 12, 31)
    else:
        period_start = min_d
        period_end = max_d

    gaps: list[GapResult] = []
    for source_type, dates_list in sorted(by_source.items()):
        unique_dates = sorted(set(dates_list))
        if not _is_regular_source(source_type, unique_dates, period_start, period_end):
            continue

        spans: list[tuple[date, date]] = []
        # Leading edge
        if unique_dates[0] > period_start:
            spans.append((period_start, unique_dates[0] - timedelta(days=1)))
        # Interior gaps
        for i in range(1, len(unique_dates)):
            gap_s = unique_dates[i - 1] + timedelta(days=1)
            gap_e = unique_dates[i] - timedelta(days=1)
            if gap_s <= gap_e:
                spans.append((gap_s, gap_e))
        # Trailing edge
        if unique_dates[-1] < period_end:
            spans.append((unique_dates[-1] + timedelta(days=1), period_end))

        for s, e in spans:
            days = (e - s).days + 1
            if days >= min_gap_days:
                sig_months, touched_months = _months_in_span(s, e)
                label = "journal entries" if source_type == "journal" else f"{source_type} records"
                note = f"No {label} recorded for {days} consecutive days ({s.isoformat()} to {e.isoformat()})."
                gaps.append(GapResult(
                    start=s,
                    end=e,
                    days=days,
                    source_type=source_type,
                    months=sig_months,
                    touched_months=touched_months,
                    note=note,
                ))

    gaps.sort(key=lambda g: (g.start, g.source_type))
    return gaps


def compute_evidence_strength(
    supporting_ids: list[str],
    supporting_source_types: set[str],
    insight_months: list[str],
    gaps: list[Any],
) -> tuple[str, str, bool, list[str]]:
    """Compute evidence strength deterministically IN CODE.

    Rules:
      - Thin = <= 1 supporting item, OR the claim's months overlap a Gap.
      - Strong = >= 4 supporting items AND >= 2 distinct source types (and no gap overlap).
      - Mixed = 2-3 items OR a single source type (and no gap overlap).
    """
    month_set = set(insight_months)
    overlapping_gap_ids = [
        g.id for g in gaps
        if month_set.intersection(set(getattr(g, "months", []) or []))
    ]
    overlaps_gap = len(overlapping_gap_ids) > 0
    n = len(supporting_ids)
    d = len(supporting_source_types)

    if overlaps_gap:
        return (
            "Thin",
            f"Thin evidence: claim overlaps an unrecorded gap period ({n} supporting item(s) across {d} source type(s)).",
            True,
            overlapping_gap_ids,
        )
    if n <= 1:
        return (
            "Thin",
            f"Thin evidence: only {n} verified supporting item(s).",
            False,
            [],
        )
    if n >= 4 and d >= 2:
        return (
            "Strong",
            f"Strong: {n} verified supporting items across {d} distinct source types.",
            False,
            [],
        )
    if d < 2:
        return (
            "Mixed",
            f"Mixed: {n} verified supporting items, but only 1 source type.",
            False,
            [],
        )
    return (
        "Mixed",
        f"Mixed: {n} verified supporting items across {d} source types (need ≥4 for Strong).",
        False,
        [],
    )
