"""Unit tests for deterministic pure-Python monthly metrics."""

from __future__ import annotations

from datetime import datetime

from app.metrics import EvidenceLike, compute_monthly_metrics


def _cal(start: str, end: str) -> EvidenceLike:
    s = datetime.fromisoformat(start)
    e = datetime.fromisoformat(end)
    return EvidenceLike(
        source_type="calendar",
        timestamp=s,
        structured={"start": s.isoformat(), "end": e.isoformat(), "duration_minutes": (e - s).total_seconds() / 60},
    )


def test_calendar_meeting_late_weekend_and_focus_metrics():
    events = [
        # Monday 2026-08-03: 09:00-10:00 and 12:00-14:00 => gaps inside 09-18 are 10-12 (2h) and 14-18 (4h)
        _cal("2026-08-03T09:00:00", "2026-08-03T10:00:00"),
        _cal("2026-08-03T12:00:00", "2026-08-03T14:00:00"),
        # Overlapping meeting on Monday 13:00-15:00 => merged busy 12:00-15:00 => remaining gap 15-18 (3h)
        _cal("2026-08-03T13:00:00", "2026-08-03T15:00:00"),
        # Late evening Monday 19:30-21:30 => 1.5h after 20:00!
        _cal("2026-08-03T19:30:00", "2026-08-03T21:30:00"),
        # Saturday 2026-08-08: 10:00-13:00 => 3.0h weekend work
        _cal("2026-08-08T10:00:00", "2026-08-08T13:00:00"),
    ]
    rows, summary = compute_monthly_metrics(events)
    assert len(rows) == 1
    m = rows[0]
    assert m.month == "2026-08"
    assert m.meeting_count == 5
    # 1 + 2 + 2 + 2 + 3 = 10.0 total meeting hours (unmerged duration)
    assert m.meeting_hours == 10.0
    assert m.late_evening_hours == 1.5
    assert m.weekend_work_hours == 3.0
    # Other weekdays in Aug 2026 have 0 meetings => 9.0h focus block
    assert m.longest_focus_block_hours == 9.0
    assert summary["total_meetings"] == 5


def test_longest_focus_block_on_packed_month():
    # Single-day month slice via events on 2026-02-02 (Monday) vs full Feb (other days free) -> check logic directly
    # Put 09:00-12:00 and 12:30-18:00 on Mon 2026-08-03 plus 09:00-18:00 on every other weekday of Feb
    import calendar
    from datetime import date

    evs = []
    for d_num in range(1, calendar.monthrange(2026, 2)[1] + 1):
        d = date(2026, 2, d_num)
        if d.weekday() < 5:
            if d_num == 2:
                evs.append(_cal(f"2026-02-{d_num:02d}T09:00:00", f"2026-02-{d_num:02d}T12:00:00"))
                evs.append(_cal(f"2026-02-{d_num:02d}T14:00:00", f"2026-02-{d_num:02d}T18:00:00"))
            else:
                evs.append(_cal(f"2026-02-{d_num:02d}T09:00:00", f"2026-02-{d_num:02d}T18:00:00"))
    rows, _ = compute_monthly_metrics(evs)
    assert rows[0].longest_focus_block_hours == 2.0


def test_spend_variance_energy_average_and_projects():
    evs = [
        EvidenceLike("expense", datetime(2026, 1, 5), {"amount": 100.0}),
        EvidenceLike("expense", datetime(2026, 2, 5), {"amount": 100.0}),
        EvidenceLike("expense", datetime(2026, 3, 5), {"amount": 400.0}),
        # Journals with pre-labeled energies: March avg should be (-1 + -2) / 2 = -1.5
        EvidenceLike("journal", datetime(2026, 1, 10), {}, energy=2),
        EvidenceLike("journal", datetime(2026, 3, 10), {}, energy=-1),
        EvidenceLike("journal", datetime(2026, 3, 20), {}, energy=-2),
        # Projects
        EvidenceLike("project", datetime(2026, 1, 12), {"event": "start", "status": "started"}),
        EvidenceLike("project", datetime(2026, 3, 30), {"event": "finish", "status": "completed"}),
    ]
    rows, summary = compute_monthly_metrics(evs)
    by_m = {r.month: r for r in rows}

    # Mean across 3 months = (100 + 100 + 400) / 3 = 200
    assert summary["yearly_mean_spend"] == 200.0
    assert by_m["2026-01"].spend_variance_vs_mean == -100.0
    assert by_m["2026-03"].spend_variance_vs_mean == 200.0
    assert by_m["2026-03"].spend_pct_vs_mean == 100.0

    # Journal counts & code-averaged energy
    assert by_m["2026-01"].journal_avg_energy == 2.0
    assert by_m["2026-02"].journal_entry_count == 0
    assert by_m["2026-02"].journal_avg_energy is None
    assert by_m["2026-03"].journal_entry_count == 2
    assert by_m["2026-03"].journal_avg_energy == -1.5

    # Projects
    assert by_m["2026-01"].project_starts == 1
    assert by_m["2026-03"].project_finishes == 1
