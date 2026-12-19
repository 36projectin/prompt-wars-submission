"""Atomic evidence parsers for .ics, .csv, .md, and .txt files.

Every parsed record becomes an immutable atomic Evidence dict ready to store in SQLite.
Recurring calendar events (RRULE/EXDATE/RECURRENCE-ID) are expanded into individual occurrences.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import recurring_ical_events
from dateutil import parser as date_parser
from icalendar import Calendar

SUPPORTED_EXTENSIONS = {".ics", ".csv", ".md", ".txt"}


@dataclass
class ParsedEvidence:
    source_file: str
    source_type: str  # calendar | journal | expense | project | retro | note
    timestamp: datetime
    locator: str
    text: str
    structured: dict[str, Any] = field(default_factory=dict)
    privacy_tier: str = "team"
    id: str = field(default_factory=lambda: str(uuid.uuid4()))


def _to_naive_datetime(val: Any) -> tuple[datetime, bool]:
    """Convert an iCalendar DTSTART/DTEND value to naive local datetime + is_all_day flag."""
    if isinstance(val, datetime):
        if val.tzinfo is not None:
            # Strip tzinfo after preserving wall-clock if floating; for UTC-aware, leave naive UTC
            return val.replace(tzinfo=None), False
        return val, False
    if isinstance(val, date):
        return datetime.combine(val, time.min), True
    raise ValueError(f"Unsupported datetime value: {val!r}")


def _detect_ics_window(cal: Calendar) -> tuple[datetime, datetime]:
    """Determine sensible expansion bounds covering the calendar's years."""
    years: list[int] = []
    for component in cal.walk("VEVENT"):
        dtstart = component.get("DTSTART")
        if dtstart is not None:
            try:
                dt, _ = _to_naive_datetime(dtstart.dt)
                years.append(dt.year)
            except Exception:
                continue
        rrule = component.get("RRULE")
        if rrule and "UNTIL" in rrule:
            for u in rrule["UNTIL"]:
                try:
                    udt, _ = _to_naive_datetime(u)
                    years.append(udt.year)
                except Exception:
                    continue
    if not years:
        y = date.today().year
        return datetime(y, 1, 1, 0, 0, 0), datetime(y, 12, 31, 23, 59, 59)
    min_year = min(years)
    max_year = max(years)
    # Guard against unbounded open-ended RRULEs generating huge spans
    if max_year - min_year > 3:
        max_year = min_year + 3
    return datetime(min_year, 1, 1, 0, 0, 0), datetime(max_year, 12, 31, 23, 59, 59)


def parse_ics(content: bytes | str, filename: str, privacy_tier: str = "team") -> list[ParsedEvidence]:
    """Parse an .ics file and expand recurring VEVENTs into atomic calendar Evidence records."""
    raw = content.encode("utf-8") if isinstance(content, str) else content
    cal = Calendar.from_ical(raw)

    # Identify UIDs that are recurring series definitions or explicit recurrence overrides
    recurring_uids: set[str] = set()
    for component in cal.walk("VEVENT"):
        if component.get("RRULE") or component.get("RDATE") or component.get("RECURRENCE-ID"):
            uid = str(component.get("UID", ""))
            if uid:
                recurring_uids.add(uid)

    window_start, window_end = _detect_ics_window(cal)
    expanded = recurring_ical_events.of(cal, keep_recurrence_attributes=True).between(window_start, window_end)

    results: list[ParsedEvidence] = []
    seen_keys: set[tuple[str, str]] = set()

    for component in expanded:
        dtstart_prop = component.get("DTSTART")
        if dtstart_prop is None:
            continue
        start_dt, is_all_day = _to_naive_datetime(dtstart_prop.dt)

        dtend_prop = component.get("DTEND")
        duration_prop = component.get("DURATION")
        if dtend_prop is not None:
            end_dt, _ = _to_naive_datetime(dtend_prop.dt)
        elif duration_prop is not None:
            end_dt = start_dt + duration_prop.dt
        elif is_all_day:
            end_dt = start_dt + timedelta(days=1)
        else:
            end_dt = start_dt + timedelta(minutes=30)

        if end_dt <= start_dt:
            end_dt = start_dt + timedelta(minutes=30)

        uid = str(component.get("UID", f"evt-{uuid.uuid4()}"))
        occ_key = start_dt.strftime("%Y-%m-%dT%H:%M")
        dedup_key = (uid, occ_key)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        summary = str(component.get("SUMMARY", "(Untitled event)")).strip()
        description = str(component.get("DESCRIPTION", "")).strip()
        location = str(component.get("LOCATION", "")).strip()
        duration_minutes = round((end_dt - start_dt).total_seconds() / 60.0, 1)
        is_recurring = uid in recurring_uids

        text_parts = [f"{summary} ({start_dt.strftime('%Y-%m-%d %H:%M')}–{end_dt.strftime('%H:%M')})"]
        if location:
            text_parts.append(f"Location: {location}")
        if description:
            text_parts.append(description)

        results.append(ParsedEvidence(
            source_file=filename,
            source_type="calendar",
            timestamp=start_dt,
            locator=f"uid:{uid}@{occ_key}",
            text=" | ".join(text_parts),
            structured={
                "uid": uid,
                "summary": summary,
                "description": description,
                "location": location,
                "start": start_dt.isoformat(),
                "end": end_dt.isoformat(),
                "duration_minutes": duration_minutes,
                "is_all_day": is_all_day,
                "is_recurring": is_recurring,
            },
            privacy_tier=privacy_tier,
        ))

    results.sort(key=lambda e: (e.timestamp, e.locator))
    return results


def _parse_date_flex(value: str) -> datetime:
    text = value.strip()
    if not text:
        raise ValueError("Empty date value")
    dt = date_parser.parse(text)
    if dt.tzinfo is not None:
        dt = dt.replace(tzinfo=None)
    return dt


def parse_csv(content: str, filename: str, privacy_tier: str = "team") -> list[ParsedEvidence]:
    """Parse .csv into expense, project, or generic note atomic Evidence records."""
    cleaned = content.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        return []

    headers = {h.strip().lower(): h for h in reader.fieldnames if h}
    lower_name = filename.lower()

    is_expense = ("amount" in headers and ("category" in headers or "expense" in lower_name)) or (
        "expense" in lower_name and "amount" in headers
    )
    is_project = ("project" in headers and ("event" in headers or "status" in headers)) or (
        "project" in lower_name and "project" in headers
    )

    date_col = next((headers[k] for k in ("date", "timestamp", "day", "created_at") if k in headers), None)
    results: list[ParsedEvidence] = []

    for row_idx, raw_row in enumerate(reader, start=2):  # 1-indexed header is row 1
        row = {(k.strip().lower() if k else ""): (v.strip() if isinstance(v, str) else "") for k, v in raw_row.items()}
        if not any(row.values()):
            continue

        raw_date = row.get(date_col.strip().lower(), "") if date_col else ""
        try:
            ts = _parse_date_flex(raw_date)
        except Exception:
            ts = datetime(2026, 1, 1)

        if is_expense:
            raw_amt = row.get("amount", "0").replace("$", "").replace(",", "").strip()
            try:
                amount = float(raw_amt)
            except ValueError:
                amount = 0.0
            category = row.get("category", "Uncategorized") or "Uncategorized"
            note = row.get("note", "") or row.get("description", "")
            text = f"Expense {ts.strftime('%Y-%m-%d')}: ${amount:.2f} [{category}]" + (f" — {note}" if note else "")
            results.append(ParsedEvidence(
                source_file=filename,
                source_type="expense",
                timestamp=ts,
                locator=f"row:{row_idx}",
                text=text,
                structured={
                    "date": ts.date().isoformat(),
                    "amount": round(amount, 2),
                    "category": category,
                    "note": note,
                },
                privacy_tier=privacy_tier,
            ))
        elif is_project:
            project = row.get("project", "Untitled Project") or "Untitled Project"
            event_name = row.get("event", "") or row.get("action", "") or row.get("status", "")
            status = row.get("status", "") or event_name
            extra = {k: v for k, v in row.items() if k not in {"date", "project", "event", "status"} and v}
            text = f"Project {ts.strftime('%Y-%m-%d')}: {project} — {event_name}" + (f" (status: {status})" if status and status != event_name else "")
            results.append(ParsedEvidence(
                source_file=filename,
                source_type="project",
                timestamp=ts,
                locator=f"row:{row_idx}",
                text=text,
                structured={
                    "date": ts.date().isoformat(),
                    "project": project,
                    "event": event_name,
                    "status": status,
                    **extra,
                },
                privacy_tier=privacy_tier,
            ))
        else:
            joined = "; ".join(f"{k}={v}" for k, v in row.items() if v)
            results.append(ParsedEvidence(
                source_file=filename,
                source_type="note",
                timestamp=ts,
                locator=f"row:{row_idx}",
                text=joined,
                structured=dict(row),
                privacy_tier=privacy_tier,
            ))

    results.sort(key=lambda e: (e.timestamp, e.locator))
    return results


_DATE_HEADING_RE = re.compile(r"^#{1,3}\s+(\d{4}-\d{2}-\d{2})\b(?:\s*[—–\-:]\s*(.*))?$")
_QUARTER_HEADING_RE = re.compile(r"^#{1,3}\s+Q([1-4])\s+(\d{4})\b(?:\s*[—–\-:]\s*(.*))?$", re.IGNORECASE)
_INLINE_DATE_RE = re.compile(r"\*\*Date:\*\*\s*(\d{4}-\d{2}-\d{2})|Date:\s*(\d{4}-\d{2}-\d{2})", re.IGNORECASE)

_QUARTER_DEFAULT_DATE = {
    1: (3, 31),
    2: (6, 30),
    3: (9, 30),
    4: (12, 20),
}


def parse_markdown(content: str, filename: str, privacy_tier: str = "team") -> list[ParsedEvidence]:
    """Parse .md files into journal entries, quarterly retros, or atomic note sections."""
    lines = content.lstrip("\ufeff").splitlines()
    lower_name = filename.lower()
    has_quarters = any(_QUARTER_HEADING_RE.match(ln.strip()) for ln in lines)
    has_dated = any(_DATE_HEADING_RE.match(ln.strip()) for ln in lines)

    if "retro" in lower_name or (has_quarters and not has_dated):
        source_type = "retro"
    elif "journal" in lower_name or has_dated:
        source_type = "journal"
    else:
        source_type = "note"

    sections: list[tuple[int, int, str, datetime, dict[str, Any]]] = []
    cur_start: int | None = None
    cur_title = ""
    cur_dt: datetime | None = None
    cur_meta: dict[str, Any] = {}
    cur_body: list[str] = []

    def flush(end_line: int) -> None:
        nonlocal cur_start, cur_title, cur_dt, cur_meta, cur_body
        if cur_start is None:
            return
        body = "\n".join(cur_body).strip()
        if not body and not cur_title:
            cur_start = None
            return
        dt = cur_dt
        if dt is None:
            m = _INLINE_DATE_RE.search(body)
            if m:
                d_str = m.group(1) or m.group(2)
                dt = _parse_date_flex(d_str)
            else:
                dt = datetime(2026, 1, 1)
        sections.append((cur_start, end_line, f"{cur_title}\n{body}".strip() if cur_title else body, dt, dict(cur_meta)))
        cur_start = None
        cur_title = ""
        cur_dt = None
        cur_meta = {}
        cur_body = []

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        m_date = _DATE_HEADING_RE.match(stripped)
        m_q = _QUARTER_HEADING_RE.match(stripped)
        if m_date:
            flush(idx - 1)
            cur_start = idx
            d_str = m_date.group(1)
            subtitle = (m_date.group(2) or "").strip()
            cur_dt = _parse_date_flex(d_str)
            cur_title = f"{d_str} — {subtitle}" if subtitle else d_str
            cur_meta = {"date": cur_dt.date().isoformat(), "title": subtitle or d_str}
        elif m_q:
            flush(idx - 1)
            cur_start = idx
            q_num = int(m_q.group(1))
            yr = int(m_q.group(2))
            subtitle = (m_q.group(3) or "").strip()
            month, day = _QUARTER_DEFAULT_DATE[q_num]
            cur_dt = datetime(yr, month, day)
            cur_title = f"Q{q_num} {yr}" + (f" — {subtitle}" if subtitle else "")
            cur_meta = {"quarter": f"Q{q_num} {yr}", "title": subtitle or f"Q{q_num} {yr}"}
        elif cur_start is not None:
            cur_body.append(line)
            if source_type == "retro":
                m_inline = _INLINE_DATE_RE.search(stripped)
                if m_inline:
                    d_str = m_inline.group(1) or m_inline.group(2)
                    try:
                        cur_dt = _parse_date_flex(d_str)
                        cur_meta["date"] = cur_dt.date().isoformat()
                    except Exception:
                        pass
        elif stripped.startswith("## ") and source_type == "note":
            flush(idx - 1)
            cur_start = idx
            cur_title = stripped[3:].strip()
            cur_dt = None
            cur_meta = {"title": cur_title}

    flush(len(lines))

    # Fallback if a plain markdown file has no matching headings
    if not sections and content.strip():
        text = content.strip()
        date_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
        dt = _parse_date_flex(date_match.group(1)) if date_match else datetime(2026, 1, 1)
        sections.append((1, len(lines), text, dt, {"date": dt.date().isoformat()}))

    results: list[ParsedEvidence] = []
    for start_l, end_l, text, dt, meta in sections:
        results.append(ParsedEvidence(
            source_file=filename,
            source_type=source_type,
            timestamp=dt,
            locator=f"lines:{start_l}-{end_l}",
            text=text,
            structured=meta,
            privacy_tier=privacy_tier,
        ))
    results.sort(key=lambda e: (e.timestamp, e.locator))
    return results


_TXT_DATE_START_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\b\s*[:\-—–]?\s*(.*)$")


def parse_txt(content: str, filename: str, privacy_tier: str = "team") -> list[ParsedEvidence]:
    """Parse .txt files into dated entries or blank-line-separated note blocks."""
    lines = content.lstrip("\ufeff").splitlines()
    lower_name = filename.lower()
    source_type = "journal" if "journal" in lower_name else "note"

    blocks: list[tuple[int, int, str, datetime]] = []
    buf: list[str] = []
    start_line = 1
    cur_dt: datetime | None = None

    def flush(end_line: int) -> None:
        nonlocal buf, cur_dt
        text = "\n".join(buf).strip()
        if text:
            dt = cur_dt
            if dt is None:
                m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
                dt = _parse_date_flex(m.group(1)) if m else datetime(2026, 1, 1)
            blocks.append((start_line, end_line, text, dt))
        buf = []
        cur_dt = None

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        m_start = _TXT_DATE_START_RE.match(stripped)
        if m_start:
            flush(idx - 1)
            start_line = idx
            cur_dt = _parse_date_flex(m_start.group(1))
            buf.append(stripped)
        elif not stripped:
            flush(idx - 1)
            start_line = idx + 1
        else:
            if not buf:
                start_line = idx
            buf.append(line)
    flush(len(lines))

    return [
        ParsedEvidence(
            source_file=filename,
            source_type=source_type,
            timestamp=dt,
            locator=f"lines:{s}-{e}",
            text=text,
            structured={"date": dt.date().isoformat()},
            privacy_tier=privacy_tier,
        )
        for s, e, text, dt in blocks
    ]


def parse_file(content: bytes, filename: str, privacy_tier: str = "team") -> list[ParsedEvidence]:
    """Dispatch parser by file extension."""
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
    if ext == ".ics":
        return parse_ics(content, filename, privacy_tier=privacy_tier)
    text = content.decode("utf-8", errors="replace")
    if ext == ".csv":
        return parse_csv(text, filename, privacy_tier=privacy_tier)
    if ext == ".md":
        return parse_markdown(text, filename, privacy_tier=privacy_tier)
    return parse_txt(text, filename, privacy_tier=privacy_tier)
