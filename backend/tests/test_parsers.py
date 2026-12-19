"""Unit tests for .ics, .csv, .md, and .txt parsers."""

from __future__ import annotations

from datetime import datetime

import pytest

from app.parsers import parse_csv, parse_file, parse_ics, parse_markdown, parse_txt


def test_parse_ics_expands_rrule_and_respects_exdate():
    ics = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//Test//EN
BEGIN:VEVENT
UID:standup@example.com
DTSTART:20260105T093000
DTEND:20260105T100000
SUMMARY:Daily Standup
RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR;COUNT=4
EXDATE:20260107T093000
END:VEVENT
BEGIN:VEVENT
UID:single@example.com
DTSTART:20260110T203000
DTEND:20260110T220000
SUMMARY:Late Release Check
LOCATION:Zoom
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n")

    items = parse_ics(ics, "calendar.ics")
    # 4 occurrences generated minus 1 EXDATE (Jan 7) + 1 single event = 4 total
    assert len(items) == 4
    standups = [e for e in items if e.structured["uid"] == "standup@example.com"]
    assert len(standups) == 3
    assert all(e.source_type == "calendar" for e in standups)
    assert all(e.structured["is_recurring"] is True for e in standups)
    assert all(e.privacy_tier == "team" for e in standups)
    dates = [e.timestamp.date().isoformat() for e in standups]
    assert "2026-01-05" in dates
    assert "2026-01-07" not in dates  # EXDATE honored
    assert "2026-01-09" in dates
    assert "2026-01-12" in dates

    late = [e for e in items if e.structured["uid"] == "single@example.com"]
    assert len(late) == 1
    assert late[0].structured["duration_minutes"] == 90.0
    assert late[0].structured["is_recurring"] is False
    assert late[0].locator == "uid:single@example.com@2026-01-10T20:30"


def test_parse_csv_expenses():
    csv_text = """date,amount,category,note
2026-10-03,1380.00,Travel,Round-trip flights to Lisbon
2026-10-13,$849.50,Home Office,Standing desk
"""
    items = parse_csv(csv_text, "expenses.csv")
    assert len(items) == 2
    assert items[0].source_type == "expense"
    assert items[0].structured["amount"] == 1380.0
    assert items[0].structured["category"] == "Travel"
    assert items[0].locator == "row:2"
    assert items[1].structured["amount"] == 849.5
    assert items[1].locator == "row:3"


def test_parse_csv_projects():
    csv_text = """date,project,event,status
2026-05-04,CareSync v3.0,start,started
2026-09-08,CareSync v3.0,finish,completed
"""
    items = parse_csv(csv_text, "projects.csv")
    assert len(items) == 2
    assert all(e.source_type == "project" for e in items)
    assert items[0].structured["project"] == "CareSync v3.0"
    assert items[0].structured["event"] == "start"
    assert items[1].structured["status"] == "completed"


def test_parse_markdown_journal():
    md = """# My Journal

## 2026-03-08 — Calm month so far
Honestly feels like a really calm month.

## 2026-03-19 — Light schedule?
Barely any meetings on my plate.
"""
    items = parse_markdown(md, "journal.md")
    assert len(items) == 2
    assert all(e.source_type == "journal" for e in items)
    assert items[0].timestamp == datetime(2026, 3, 8)
    assert "calm month" in items[0].text.lower()
    assert items[0].locator.startswith("lines:")


def test_parse_markdown_quarterly_retro():
    md = """# 2026 Quarterly Retros

## Q1 2026 — Auth Cutover
- **Date:** 2026-03-31
Shipped Atlas Auth v2.

## Q2 2026 — Blank June
- **Date:** 2026-06-30
No June journal entries.
"""
    items = parse_markdown(md, "retro.md")
    assert len(items) == 2
    assert all(e.source_type == "retro" for e in items)
    assert items[0].timestamp == datetime(2026, 3, 31)
    assert items[0].structured["quarter"] == "Q1 2026"
    assert items[1].timestamp == datetime(2026, 6, 30)


def test_parse_txt_and_unsupported_extension():
    txt = """2026-04-02: Quick note about spring walk.

2026-04-10: Another thought.
"""
    items = parse_txt(txt, "notes.txt")
    assert len(items) == 2
    assert items[0].source_type == "note"
    assert items[0].timestamp == datetime(2026, 4, 2)

    with pytest.raises(ValueError, match="Unsupported file type"):
        parse_file(b"hello", "data.pdf")
