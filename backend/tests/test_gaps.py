"""Unit tests for deterministic gap detection (>=21 days)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from app.metrics import EvidenceLike, detect_gaps


def test_detects_june_journal_gap_without_false_neighbor_overlap():
    evs: list[EvidenceLike] = []
    # Journal entries every 5 days in May up to May 29, then resume July 2
    d = date(2026, 5, 1)
    while d <= date(2026, 5, 29):
        evs.append(EvidenceLike("journal", datetime.combine(d, datetime.min.time())))
        d += timedelta(days=4)
    d = date(2026, 7, 2)
    while d <= date(2026, 7, 30):
        evs.append(EvidenceLike("journal", datetime.combine(d, datetime.min.time())))
        d += timedelta(days=4)

    gaps = detect_gaps(evs, min_gap_days=21)
    assert len(gaps) == 1
    g = gaps[0]
    assert g.source_type == "journal"
    assert g.start == date(2026, 5, 30)
    assert g.end == date(2026, 7, 1)
    assert g.days == 33
    # Only June has >=7 gap days; May & July stay clean!
    assert g.months == ["2026-06"]
    assert "2026-05" in g.touched_months
    assert "2026-07" in g.touched_months


def test_ignores_short_journal_pause_under_21_days():
    evs = [
        EvidenceLike("journal", datetime(2026, 1, 1)),
        EvidenceLike("journal", datetime(2026, 1, 21)),  # Missing Jan 2..Jan 20 = 19 days
        EvidenceLike("journal", datetime(2026, 2, 1)),
    ]
    assert detect_gaps(evs, min_gap_days=21) == []


def test_ignores_quarterly_retro_source_as_irregular():
    evs = [
        EvidenceLike("retro", datetime(2026, 3, 31)),
        EvidenceLike("retro", datetime(2026, 6, 30)),
        EvidenceLike("retro", datetime(2026, 9, 30)),
        EvidenceLike("retro", datetime(2026, 12, 20)),
    ]
    assert detect_gaps(evs, min_gap_days=21) == []


def test_detects_gap_in_regular_non_journal_source():
    evs: list[EvidenceLike] = []
    # Regular expenses every 4 days across Jan-Dec EXCEPT all of August missing
    d = date(2026, 1, 2)
    while d <= date(2026, 12, 28):
        if d.month != 8:
            evs.append(EvidenceLike("expense", datetime.combine(d, datetime.min.time()), {"amount": 50.0}))
        d += timedelta(days=4)

    gaps = detect_gaps(evs, min_gap_days=21)
    assert len(gaps) == 1
    assert gaps[0].source_type == "expense"
    assert "2026-08" in gaps[0].months
    assert gaps[0].days >= 31
