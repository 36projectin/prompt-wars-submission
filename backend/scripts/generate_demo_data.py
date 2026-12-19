"""Deterministic generator for the Year-in-Review Analyst 2026 demo dataset.

Persona: Maya Chen, Senior Staff Engineer at Northwind Health (Seattle, WA).
Generates /demo_data/{calendar.ics, journal.md, expenses.csv, projects.csv, retro.md}.

Key planted patterns:
  - ~1,500 expanded calendar events across Jan-Dec 2026 (using RRULE recurring series + ad-hoc events).
  - Heavy meeting load in March (Atlas Auth v2 / platform migration) and August (CareSync v3.0 GA push).
  - Late-evening work (after 8pm) and weekend sessions concentrated in Aug-Sep.
  - Journal entries ~2-4/week with mood dips in Mar and Sep.
  - Deliberate unrecorded gap: ZERO journal entries for all of June 2026 (>30 days).
  - Hidden conflict: March journal claims it was a "calm month" while March calendar is packed.
  - Spending spike in October 2026 (post-launch recovery travel, desk upgrade, celebratory dinners).
  - Coherent project starts/finishes and 4 quarterly retros.
"""

from __future__ import annotations

import csv
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT_DIR / "demo_data"

US_HOLIDAYS_2026 = {
    date(2026, 1, 1),   # New Year's Day
    date(2026, 1, 19),  # MLK Day
    date(2026, 2, 16),  # Presidents' Day
    date(2026, 5, 25),  # Memorial Day
    date(2026, 7, 3),   # Independence Day (observed)
    date(2026, 9, 7),   # Labor Day
    date(2026, 11, 26), # Thanksgiving
    date(2026, 11, 27), # Day after Thanksgiving
    date(2026, 12, 25), # Christmas
}


def fmt_ics_dt(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%S")


def escape_ics(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def make_vevent(
    uid: str,
    summary: str,
    start: datetime,
    end: datetime,
    description: str = "",
    rrule: str | None = None,
    exdates: list[datetime] | None = None,
    location: str = "",
) -> str:
    lines = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:20260101T080000",
        f"DTSTART:{fmt_ics_dt(start)}",
        f"DTEND:{fmt_ics_dt(end)}",
        f"SUMMARY:{escape_ics(summary)}",
    ]
    if rrule:
        lines.append(f"RRULE:{rrule}")
    if exdates:
        joined = ",".join(fmt_ics_dt(d) for d in exdates)
        lines.append(f"EXDATE:{joined}")
    if description:
        lines.append(f"DESCRIPTION:{escape_ics(description)}")
    if location:
        lines.append(f"LOCATION:{escape_ics(location)}")
    lines.append("END:VEVENT")
    return "\r\n".join(lines)


def holidays_for_weekday(weekday: int, t: time) -> list[datetime]:
    return [datetime.combine(d, t) for d in sorted(US_HOLIDAYS_2026) if d.weekday() == weekday]


def weekdays_in_month(year: int, month: int) -> list[date]:
    d = date(year, month, 1)
    result = []
    while d.month == month:
        if d.weekday() < 5 and d not in US_HOLIDAYS_2026:
            result.append(d)
        d += timedelta(days=1)
    return result


def weekend_days_in_month(year: int, month: int) -> list[date]:
    d = date(year, month, 1)
    result = []
    while d.month == month:
        if d.weekday() >= 5:
            result.append(d)
        d += timedelta(days=1)
    return result


def generate_calendar(rng: random.Random) -> tuple[str, int]:
    """Generate calendar.ics with ~1,500 expanded occurrences."""
    events: list[str] = []
    estimated_total = 0

    # --- Recurring baseline series ---
    # 1. Daily Standup (Mon-Fri 09:30-09:50)
    standup_ex = [datetime.combine(d, time(9, 30)) for d in sorted(US_HOLIDAYS_2026)]
    events.append(make_vevent(
        uid="standup-daily@northwind.health",
        summary="Platform Team Daily Standup",
        start=datetime(2026, 1, 2, 9, 30),
        end=datetime(2026, 1, 2, 9, 50),
        description="Daily engineering sync, blockers, and rollout status.",
        rrule="FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;UNTIL=20261231T235959",
        exdates=standup_ex,
        location="Zoom",
    ))
    estimated_total += 252

    # 2. Weekly 1:1s
    one_on_ones = [
        ("1on1-jordan@northwind.health", "1:1 Maya / Jordan (Director)", 0, time(10, 30), 45, "Career, org priorities, roadmap alignment."),
        ("1on1-priya@northwind.health", "1:1 Maya / Priya", 1, time(14, 0), 30, "Backend reliability and mentoring."),
        ("1on1-devon@northwind.health", "1:1 Maya / Devon", 2, time(15, 0), 30, "API design and sprint progress."),
        ("1on1-sam@northwind.health", "1:1 Maya / Sam", 3, time(11, 0), 30, "Observability and incident tooling."),
    ]
    for uid, summary, wd, start_t, mins, desc in one_on_ones:
        first_day = date(2026, 1, 5) + timedelta(days=wd)
        start_dt = datetime.combine(first_day, start_t)
        events.append(make_vevent(
            uid=uid,
            summary=summary,
            start=start_dt,
            end=start_dt + timedelta(minutes=mins),
            description=desc,
            rrule="FREQ=WEEKLY;UNTIL=20261231T235959",
            exdates=holidays_for_weekday(wd, start_t),
            location="Zoom",
        ))
        estimated_total += 50

    # 3. Weekly technical/product ceremonies
    weekly_series = [
        ("arch-review@northwind.health", "Weekly Architecture Review", 2, time(13, 0), 60, "RFC reviews and cross-team design sign-offs."),
        ("product-sync@northwind.health", "Product & Design Sync", 1, time(10, 0), 60, "Scope alignment for clinical scheduling workflows."),
        ("infra-triage@northwind.health", "Infra & Alert Triage", 3, time(15, 30), 45, "Review noisy alerts, SLO burn, and capacity."),
    ]
    for uid, summary, wd, start_t, mins, desc in weekly_series:
        first_day = date(2026, 1, 5) + timedelta(days=wd)
        start_dt = datetime.combine(first_day, start_t)
        events.append(make_vevent(
            uid=uid,
            summary=summary,
            start=start_dt,
            end=start_dt + timedelta(minutes=mins),
            description=desc,
            rrule="FREQ=WEEKLY;UNTIL=20261231T235959",
            exdates=holidays_for_weekday(wd, start_t),
            location="Room 4B / Zoom",
        ))
        estimated_total += 50

    # 4. Biweekly Sprint Planning & Retro
    events.append(make_vevent(
        uid="sprint-planning@northwind.health",
        summary="Sprint Planning",
        start=datetime(2026, 1, 5, 13, 0),
        end=datetime(2026, 1, 5, 14, 30),
        description="Scope next two-week iteration and assign owners.",
        rrule="FREQ=WEEKLY;INTERVAL=2;UNTIL=20261231T235959",
        exdates=holidays_for_weekday(0, time(13, 0)),
        location="Zoom",
    ))
    events.append(make_vevent(
        uid="sprint-retro@northwind.health",
        summary="Sprint Demo & Retro",
        start=datetime(2026, 1, 9, 14, 0),
        end=datetime(2026, 1, 9, 15, 0),
        description="Demo shipped work and capture retro items.",
        rrule="FREQ=WEEKLY;INTERVAL=2;UNTIL=20261231T235959",
        exdates=holidays_for_weekday(4, time(14, 0)),
        location="Zoom",
    ))
    estimated_total += 52

    # 5. Monthly Engineering All-Hands (first Friday)
    events.append(make_vevent(
        uid="all-hands@northwind.health",
        summary="Engineering All-Hands",
        start=datetime(2026, 1, 2, 11, 0),
        end=datetime(2026, 1, 2, 12, 0),
        description="Monthly org updates, demos, and Q&A.",
        rrule="FREQ=MONTHLY;BYDAY=1FR;UNTIL=20261231T235959",
        location="Auditorium / Zoom",
    ))
    estimated_total += 12

    # --- Seasonal recurring crunch series ---
    # March migration daily check-in
    events.append(make_vevent(
        uid="mar-migration-sync@northwind.health",
        summary="Atlas Auth v2 Migration War Room",
        start=datetime(2026, 3, 2, 12, 0),
        end=datetime(2026, 3, 2, 13, 0),
        description="Daily migration cutover tracking across Auth, API, and Security teams.",
        rrule="FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;UNTIL=20260331T235959",
        location="Bridge Zoom",
    ))
    estimated_total += 22

    # August CareSync v3.0 GA release push daily war room
    events.append(make_vevent(
        uid="aug-release-warroom@northwind.health",
        summary="CareSync v3.0 GA Release Readiness Room",
        start=datetime(2026, 8, 3, 12, 0),
        end=datetime(2026, 8, 3, 13, 0),
        description="Daily go/no-go checklist, defect triage, and rollout dry-run sync.",
        rrule="FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;UNTIL=20260831T235959",
        location="War Room / Zoom",
    ))
    estimated_total += 21

    # --- Ad-hoc daytime meetings per month ---
    # Carefully tuned so:
    #   - March is heavily packed (~150 extra events -> ~225 total)
    #   - August is heavily packed (~160 extra events -> ~235 total)
    #   - September has elevated stabilization meetings + late nights
    #   - Other months are moderate (~38-52 ad-hoc meetings)
    monthly_adhoc_targets = {
        1: 42,
        2: 40,
        3: 150,  # HEAVY: Atlas Auth v2 launch & migration push
        4: 44,
        5: 48,
        6: 46,   # Normal calendar activity in June (journal gap only!)
        7: 50,
        8: 162,  # HEAVY: CareSync v3.0 GA release push
        9: 74,   # Post-launch stabilization & hypercare
        10: 32,  # Decompression / PTO month
        11: 40,
        12: 28,  # Holiday slowdown
    }

    normal_titles = [
        "Code Review Pairing",
        "Staff Eng Working Session",
        "Hiring Debrief",
        "Technical Interview - Backend",
        "API Contract Review",
        "Design Critique",
        "Stakeholder Status Check",
        "Security Threat Modeling",
        "Vendor Evaluation Call",
        "Customer Feedback Deep-Dive",
        "Data Schema Walkthrough",
        "Mentorship Coffee Chat",
        "Platform Office Hours",
        "Cross-Team Dependency Sync",
        "Quarterly Roadmap Check-in",
        "SLO Review Workshop",
    ]
    march_titles = [
        "Atlas Auth v2 Cutover Review",
        "Token Migration Security Sign-Off",
        "Exec Briefing: Auth Rollout Risk",
        "Legacy Session Drain Sync",
        "SSO Partner Integration Call",
        "Auth Load Test Readout",
        "Compliance Exception Review",
        "Emergency Rollback Rehearsal",
        "Customer Migration Comms Review",
        "Zero-Downtime Cutover Planning",
        "Staff Alignment: Q1 Migration",
        "Auth Latency Debugging Session",
    ]
    aug_titles = [
        "CareSync v3.0 Bug Bash",
        "Release Blocker Triage",
        "QA Regression Sign-Off",
        "Hospital Pilot Cutover Rehearsal",
        "Exec Go/No-Go Check-In",
        "DB Migration Performance Review",
        "Support Team Launch Enablement",
        "Feature Flag Rollout Sync",
        "HIPAA Audit Evidence Walkthrough",
        "Partner API Compatibility Call",
        "v3.0 Docs & Runbook Review",
        "Load Shedding Stress Test Debrief",
    ]
    sep_titles = [
        "Post-Launch Incident Postmortem",
        "CareSync v3.0 Hypercare Sync",
        "Customer Escalation Bridge",
        "Patch Release Review",
        "Alert Noise Remediation Sync",
        "Latency Regression Triage",
        "Q3 Retro Prep Session",
        "Billing Ledger Kickoff Prep",
    ]

    # Candidate weekday daytime slots (avoid overlapping too heavily on normal days,
    # deliberately allow dense/back-to-back slots in March and August).
    normal_slots = [
        (time(10, 0), 30), (time(10, 30), 30), (time(11, 0), 45), (time(11, 30), 30),
        (time(13, 30), 30), (time(14, 0), 45), (time(14, 30), 45), (time(15, 0), 30),
        (time(16, 0), 45), (time(16, 30), 30), (time(17, 0), 30),
    ]
    heavy_slots = [
        (time(8, 30), 30), (time(9, 0), 30), (time(10, 0), 45), (time(10, 45), 30),
        (time(11, 15), 45), (time(12, 0), 30), (time(13, 0), 45), (time(13, 45), 45),
        (time(14, 30), 45), (time(15, 15), 45), (time(16, 0), 45), (time(16, 45), 45),
        (time(17, 30), 45),
    ]

    adhoc_counter = 0
    for month, target in monthly_adhoc_targets.items():
        wdays = weekdays_in_month(2026, month)
        # Skip Maya's Oct PTO week (Oct 5 - Oct 11) for ad-hoc meetings
        if month == 10:
            wdays = [d for d in wdays if not (5 <= d.day <= 11)]

        if month == 3:
            pool = march_titles + normal_titles[:4]
            slots = heavy_slots
        elif month == 8:
            pool = aug_titles + normal_titles[:4]
            slots = heavy_slots
        elif month == 9:
            pool = sep_titles + normal_titles[:6]
            slots = normal_slots
        else:
            pool = normal_titles
            slots = normal_slots

        used_per_day: dict[date, set[time]] = {d: set() for d in wdays}
        created = 0
        attempts = 0
        while created < target and attempts < target * 12:
            attempts += 1
            d = rng.choice(wdays)
            start_t, dur = rng.choice(slots)
            if start_t in used_per_day[d]:
                continue
            used_per_day[d].add(start_t)
            start_dt = datetime.combine(d, start_t)
            if month in (3, 8) and rng.random() < 0.45:
                dur = rng.choice([45, 60])
            end_dt = start_dt + timedelta(minutes=dur)
            title = rng.choice(pool)
            adhoc_counter += 1
            events.append(make_vevent(
                uid=f"adhoc-{month:02d}-{adhoc_counter:04d}@northwind.health",
                summary=title,
                start=start_dt,
                end=end_dt,
                description=f"{title} ({d.strftime('%b %d, 2026')}).",
                location="Zoom",
            ))
            created += 1
        estimated_total += created

    # --- Late-evening work sessions (after 20:00) ---
    # Very occasional outside Aug-Sep, heavy in Aug-Sep!
    late_evening_plan = [
        # (month, count, titles)
        (3, 3, ["Late Auth Migration Check", "SSO Staging Verification", "Asia Partner Auth Call"]),
        (5, 1, ["CareSync v3.0 Spec Cleanup"]),
        (8, 15, [
            "CareSync v3.0 Evening War Room",
            "Nightly Migration Dry-Run",
            "APAC Hospital Pilot Handoff",
            "Late Defect Triage & Hotfix Prep",
            "Production Parity Verification",
        ]),
        (9, 12, [
            "Post-Launch Hypercare On-Call",
            "Incident Response Bridge",
            "APAC Customer Escalation Call",
            "Evening Patch Deploy Verification",
            "Nightly Latency Watch",
        ]),
        (11, 1, ["Black Friday Load Readiness Check"]),
    ]
    late_counter = 0
    for month, count, titles in late_evening_plan:
        wdays = weekdays_in_month(2026, month)
        chosen = sorted(rng.sample(wdays, min(count, len(wdays))))
        for d in chosen:
            start_hour = rng.choice([20, 20, 21])
            start_min = rng.choice([0, 30])
            dur = rng.choice([60, 90, 120]) if month in (8, 9) else 60
            start_dt = datetime.combine(d, time(start_hour, start_min))
            end_dt = min(start_dt + timedelta(minutes=dur), datetime.combine(d, time(23, 30)))
            late_counter += 1
            events.append(make_vevent(
                uid=f"late-{month:02d}-{late_counter:03d}@northwind.health",
                summary=rng.choice(titles),
                start=start_dt,
                end=end_dt,
                description="After-hours engineering coordination.",
                location="Zoom (Home Office)",
            ))
            estimated_total += 1

    # --- Weekend work sessions ---
    weekend_plan = [
        (3, 1, ["Atlas Auth Staging Dry-Run"]),
        (8, 5, [
            "Weekend Release Rehearsal",
            "CareSync v3.0 Cutover Prep",
            "Saturday Regression Testing",
            "Production Migration Shadow Run",
        ]),
        (9, 4, [
            "Weekend Hypercare Patch Deploy",
            "Post-Launch Incident Recovery",
            "On-Call Escalation Investigation",
        ]),
    ]
    wk_counter = 0
    for month, count, titles in weekend_plan:
        wkdays = weekend_days_in_month(2026, month)
        chosen = sorted(rng.sample(wkdays, min(count, len(wkdays))))
        for d in chosen:
            start_hour = rng.choice([9, 10, 13, 14])
            dur = rng.choice([120, 150, 180])
            start_dt = datetime.combine(d, time(start_hour, 0))
            end_dt = start_dt + timedelta(minutes=dur)
            wk_counter += 1
            events.append(make_vevent(
                uid=f"weekend-{month:02d}-{wk_counter:03d}@northwind.health",
                summary=rng.choice(titles),
                start=start_dt,
                end=end_dt,
                description="Weekend release/incident work session.",
                location="Remote",
            ))
            estimated_total += 1

    ics_lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Northwind Health//Maya Chen 2026 Calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Maya Chen - Work 2026",
        "X-WR-TIMEZONE:America/Los_Angeles",
        *events,
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(ics_lines), estimated_total


def generate_journal() -> str:
    """Generate ~130 realistic dated journal entries across Jan-May and Jul-Dec 2026.

    - NO entries at all in June 2026 (gap: 2026-05-30 .. 2026-07-01, 33 days).
    - Hidden conflict in March: journal claims March was a "calm month" despite packed calendar.
    - Mood dips in March and September.
    """
    entries: list[tuple[str, str, str]] = [
        # --- JANUARY 2026 ---
        ("2026-01-02", "Fresh notebook", "First working day of 2026. Clear desk, quiet inbox, feeling genuinely optimistic about the year ahead and ready to mentor Sam and Priya more intentionally."),
        ("2026-01-05", "Back in rhythm", "Sprint planning went smoothly and nobody came back grumpy. Feels good to start the quarter with clear scope instead of leftover fires."),
        ("2026-01-08", "Auth design doc", "Spent a deep, uninterrupted block drafting the Atlas Auth v2 RFC. Writing architecture docs in the afternoon still gives me a real energy boost."),
        ("2026-01-12", "Atlas Auth v2 kickoff", "Officially kicked off Atlas Auth v2 today. Team energy is high and Jordan gave us clean air cover from distracting side quests."),
        ("2026-01-15", "Mentoring Priya", "Good 1:1 follow-up with Priya on her database partitioning proposal. Watching her lead design reviews with confidence makes my week."),
        ("2026-01-18", "Quiet Sunday", "Long walk around Green Lake with coffee and zero laptop time. Sleep has been solid all week and I feel steady."),
        ("2026-01-21", "Architecture feedback", "Got thoughtful pushback on token rotation TTLs during Architecture Review. Tricky problem, fun debate, zero ego in the room."),
        ("2026-01-24", "Small win", "Paired with Devon to simplify our session middleware and cut 400 lines of legacy glue. Love days where I still get to write code."),
        ("2026-01-27", "Rate limiter start", "Spun up the API Rate Limiter side project with Sam to curb noisy scraping traffic before spring launches."),
        ("2026-01-30", "January wrap", "Solid, balanced first month. Kept evenings free, wrapped up on time most days, and stayed ahead of the migration plan."),

        # --- FEBRUARY 2026 ---
        ("2026-02-02", "Runbooks refresh", "Kicked off the On-Call Runbook Refresh so new hires stop waking up the same two senior engineers for routine pager alerts."),
        ("2026-02-05", "Testing auth edge cases", "Found a weird clock-skew bug in the Atlas Auth prototype. Caught early, glad we wrote property-based tests."),
        ("2026-02-08", "Rainy weekend reset", "Cooked soup, read half a novel, slept nine hours. Winter grey hasn't dragged my mood down much this year."),
        ("2026-02-11", "Product alignment", "Product & Design Sync stayed tight and productive. Everyone agrees on phased rollout checkpoints for March."),
        ("2026-02-14", "Good dinner", "Took a real Friday evening off for dinner downtown. Feeling grateful for a sustainable pace before Q1 wraps."),
        ("2026-02-18", "Mid-Feb momentum", "Atlas Auth staging cluster passed its first load test. A few small latency spikes to tune, nothing alarming."),
        ("2026-02-20", "Short week clarity", "Coming back from Presidents' Day with clear focus blocks felt refreshing. Knocked out two big RFC edits."),
        ("2026-02-24", "Rate limiter nearly done", "Sam demoed the sliding-window rate limiter and metrics look crisp. Proud of how smoothly this one shipped."),
        ("2026-02-27", "Wrapped API Rate Limiter", "Marked API Rate Limiter complete today. Energy feels steady heading into March—expecting a manageable close to Q1."),

        # --- MARCH 2026 (HIDDEN CONFLICT: claims "calm month" while calendar is packed + mood dip) ---
        ("2026-03-02", "March begins", "Honestly surprised how calm March feels right off the bat. Everyone keeps warning about Q1 crunch, but my week feels wide open."),
        ("2026-03-05", "Oddly drained", "Woke up tired again and had a hard time concentrating after lunch. Weird because work hasn't really felt hectic."),
        ("2026-03-08", "Calm month so far", "It has honestly been a calm month so far—barely any meetings cluttering my days and plenty of breathing room. Still, my mood dipped over the weekend for reasons I can't quite pin down."),
        ("2026-03-11", "Low energy midweek", "Snapped briefly at a harmless Slack question and immediately apologized. Feeling irritable and foggy even though I swear my schedule is pretty light."),
        ("2026-03-14", "Can't shake the fatigue", "Slept badly three nights straight. Tried going for a run and cut it short halfway. Mood is definitely sitting lower than February."),
        ("2026-03-17", "Atlas Auth creeping", "Security asked for one more round of exception notes on legacy sessions. Not hard technically, just weirdly exhausting to stay on top of."),
        ("2026-03-19", "Light schedule?", "Reflecting back, March still feels like a really calm, spacious month with barely any meetings on my plate. Funny how low my battery is despite having so much supposed free time."),
        ("2026-03-22", "Sunday slump", "Stared at the ceiling most of Sunday afternoon feeling flat and discouraged. Skipped dinner with friends."),
        ("2026-03-25", "Short fuse", "Lost patience during a review and felt awful afterward. I keep telling myself this is a calm month so I should be bouncing off the walls with energy, which makes feeling exhausted even more frustrating."),
        ("2026-03-28", "Counting down to Q2", "Brain feels like static today. Mostly pushing through on autopilot and counting down the hours until the weekend."),
        ("2026-03-30", "Atlas Auth v2 shipped", "We finally finished Atlas Auth v2 with zero downtime! Relieved it's out the door, though I feel oddly numb instead of celebratory."),

        # --- APRIL 2026 ---
        ("2026-04-02", "Coming up for air", "Took a slow Thursday morning to walk before standup. Realized how tense my shoulders were all of March."),
        ("2026-04-06", "Observability kickoff", "Started the Observability Pipeline project with Sam. Excited to clean up our noisy alerts and build clearer SLO dashboards."),
        ("2026-04-09", "Spring light helps", "Longer evenings and cherry blossoms actually lifted my mood this week. Finally slept seven solid hours twice in a row."),
        ("2026-04-12", "Good weekend", "Branched out and tried pottery class with an old friend. Nice to be terrible at something low-stakes."),
        ("2026-04-16", "Steady coding", "Got back into deep engineering flow reviewing OpenTelemetry trace propagation. Mind feels way sharper than last month."),
        ("2026-04-18", "Runbooks done", "Closed out the On-Call Runbook Refresh yesterday. Pager volume already dropped for the weekend rotation."),
        ("2026-04-21", "Team morale check", "Good coffee chat with Devon about career growth. Feels rewarding to spend energy coaching instead of just reacting."),
        ("2026-04-24", "Balanced week", "Finished Friday at 5pm without lingering dread. April feels like a real course correction."),
        ("2026-04-28", "Looking ahead to CareSync", "Started sketching initial architecture notes for CareSync v3.0. Big scope ahead, so I want to protect our sanity early."),

        # --- MAY 2026 (Last entry before deliberate June gap) ---
        ("2026-05-01", "May check-in", "Feeling optimistic and well-rested heading into May. Sunlight and steady routines are doing wonders."),
        ("2026-05-04", "CareSync v3.0 started", "Official kickoff for CareSync v3.0 today—our biggest platform release of the year. Targeting August GA with hospital pilots."),
        ("2026-05-08", "Design alignment", "Product and clinical SMEs aligned on the new scheduling workflow. Lots of complexity, but everyone is pulling the same direction."),
        ("2026-05-11", "Good deep work", "Carved out a quiet afternoon to benchmark the new queue worker. Really happy with the throughput numbers."),
        ("2026-05-14", "Minor scope creep", "Sales asked for two extra legacy import flags. Pushed back politely and Jordan backed me up."),
        ("2026-05-18", "Observability progress", "Sam wired up the first production latency dashboards. Seeing real p99 numbers feels empowering."),
        ("2026-05-21", "Busy but okay", "Calendar is starting to hum again as CareSync design freezes approach, though I still feel firmly in control."),
        ("2026-05-25", "Memorial Day hike", "Gorgeous hike near Snoqualmie Pass. Legs are sore in the best way and head feels completely clear."),
        ("2026-05-29", "End of May", "Closing out May on a steady note. Heading into June juggling CareSync build-out and Observability wrap-up—hoping I keep up with these notes."),

        # --- JUNE 2026: DELIBERATELY ZERO ENTRIES (33-day gap: 2026-05-30 through 2026-07-01) ---

        # --- JULY 2026 ---
        ("2026-07-02", "Back after a blank June", "Whoa—I didn't write a single line in this notebook for all of June. Total blind spot; I honestly couldn't tell you day-to-day how I felt last month, only that Observability wrapped up and July is already moving fast."),
        ("2026-07-05", "July fourth weekend", "Quiet holiday weekend with grilled food and reading in the backyard. Needed the pause."),
        ("2026-07-08", "CareSync heating up", "CareSync v3.0 feature freeze is creeping close. Energy is decent but I can feel the tempo picking up."),
        ("2026-07-13", "HIPAA audit prep starts", "Started HIPAA Audit Prep alongside CareSync engineering. A little stretched switching between compliance docs and database tuning."),
        ("2026-07-16", "Good pairing day", "Tracked down a subtle race condition in appointment locking with Priya. Big sigh of relief."),
        ("2026-07-19", "Restless Sunday", "Checked Slack twice on Sunday even though nothing was urgent. Need to watch that habit before August."),
        ("2026-07-23", "Pilot dry run notes", "First hospital pilot sandbox walkthrough revealed three UX rough edges. Manageable, just adds pressure to next month."),
        ("2026-07-27", "Bracing for August", "Everyone knows August is going to be the CareSync v3.0 release push. Stocking the fridge and lowering personal expectations."),
        ("2026-07-30", "End of July", "Still holding steady, though tension in the team is noticeably higher than April or May."),

        # --- AUGUST 2026 (CareSync v3.0 release push + late evenings + weekend work) ---
        ("2026-08-03", "Release push begins", "Day one of the CareSync v3.0 GA war room. The pace jumped overnight and every hour feels accounted for."),
        ("2026-08-06", "Late night dry run", "Logged off past 10pm after the migration dry-run hit a timeout. Ordered takeout and barely talked before crashing."),
        ("2026-08-09", "Weekend testing", "Spent half of Saturday running regression checks. Sunshine outside my window felt weirdly far away."),
        ("2026-08-12", "Back-to-back fatigue", "Zero quiet stretches today to actually think. Just bouncing from blocker triage to blocker triage."),
        ("2026-08-15", "APAC handoff nights", "Two more late evenings syncing with the APAC pilot team. Running on espresso and stubbornness right now."),
        ("2026-08-18", "Tensions rising", "Tempers are fraying across teams as GA looms. Had to step in twice to keep QA and Backend from blaming each other."),
        ("2026-08-21", "HIPAA audit wrapped", "Finished HIPAA Audit Prep today—one huge checkbox cleared, though barely paused to celebrate."),
        ("2026-08-24", "Saturday shadow run", "Another weekend lost to production migration shadow runs. My back hurts from living in this desk chair."),
        ("2026-08-27", "Final stretch grit", "Everyone is visibly tired. We're close to shipping v3.0, and pure adrenaline is carrying me through late nights."),
        ("2026-08-30", "August blur", "August chewed me up. Barely saw friends, skipped workouts, worked past 9pm way too often. Just need to land this plane."),

        # --- SEPTEMBER 2026 (Mood dip / post-launch exhaustion + late-night hypercare) ---
        ("2026-09-02", "Final cutover jitters", "Still doing late-night checks ahead of GA. Heart races every time PagerDuty chirps."),
        ("2026-09-05", "Exhausted beyond words", "My energy tank is completely empty. Even simple decisions like what to eat for dinner feel impossibly heavy."),
        ("2026-09-08", "CareSync v3.0 shipped!", "We shipped CareSync v3.0 GA today. Proud of the team—truly—but I just sat in the dark for twenty minutes afterward feeling completely hollowed out."),
        ("2026-09-11", "Post-launch crash", "Expected instant relief, got a mood crash and a late-night incident bridge instead. Feel tearful and burned out."),
        ("2026-09-14", "Hypercare slog", "Kicked off Incident Postmortem Automation to prevent another month like this. Still dragging myself onto evening customer escalation calls."),
        ("2026-09-17", "Questioning the pace", "Honest admission: if every major release costs me this much health and mood, something in how I lead has to change."),
        ("2026-09-20", "Weekend patch burn", "Had to jump onto a weekend hypercare patch deploy. Felt a wave of quiet resentment I haven't felt in years."),
        ("2026-09-23", "Low mood lingering", "Barely slept and struggled to feel excited about starting the Billing Ledger Refactor. Running on fumes."),
        ("2026-09-26", "Booked October off", "Finally booked flights and a full week of real PTO in October. Don't care what it costs—I need out of this routine."),
        ("2026-09-29", "September low point", "Hardest emotional month of the year by far. Release is stabilizing at last, and I just want silence and sleep."),

        # --- OCTOBER 2026 (Decompression, travel, recovery spending spike) ---
        ("2026-10-02", "Last day before trip", "Handed off pager rotation to Devon and shut down Slack notifications with zero guilt."),
        ("2026-10-06", "Trip reset", "Out of office in Lisbon—sunshine, slow espresso, cobblestone hills, and not one dashboard in sight. First time my chest has felt loose since July."),
        ("2026-10-10", "Worth every penny", "Splurged on a great hotel and a long seafood dinner with family. Travel costs spiked my budget this month, and honestly it feels like the best recovery investment I made all year."),
        ("2026-10-13", "Home office upgrade", "Back home and finally ordered the standing desk and 4K monitor I kept putting off during crunch. Feels good to invest in comfort."),
        ("2026-10-16", "Clear head", "Finished Incident Postmortem Automation and felt genuinely satisfied rather than numb. Mood has bounced way back."),
        ("2026-10-19", "Mobile prototype start", "Started the Mobile Check-in Prototype—refreshingly small, creative, and low-politics compared to v3.0."),
        ("2026-10-23", "Healthy boundaries", "Closed the laptop at 5:15pm every single day this week. Resumed morning runs and slept like a rock."),
        ("2026-10-27", "Post-trip gratitude", "Caught up on therapy and booked a restorative wellness weekend too. Expensive October, deeply happy October."),
        ("2026-10-30", "October reflection", "Night and day compared to September. Rest wasn't a luxury—it literally restored my ability to think clearly."),

        # --- NOVEMBER 2026 ---
        ("2026-11-03", "Steady autumn groove", "Good pace heading into late fall. Billing Ledger Refactor is predictable and well-scoped."),
        ("2026-11-06", "Mentoring joy", "Watched Priya run the entire Architecture Review without my help. Huge smile the rest of the afternoon."),
        ("2026-11-10", "2027 roadmap kickoff", "Started drafting the 2027 Platform Roadmap with Jordan. Pushing hard to add explicit recovery buffers after major launches."),
        ("2026-11-13", "Quiet focus", "Enjoyed long uninterrupted blocks prototyping mobile check-in flows. Brain feels calm and sharp."),
        ("2026-11-17", "No more heroics", "Declined an after-hours meeting request and proposed next morning instead. Nobody blinked. Wish I'd done that in August."),
        ("2026-11-20", "Billing refactor done", "Wrapped the Billing Ledger Refactor smoothly—zero weekend work, zero late nights."),
        ("2026-11-24", "Grateful mindset", "Quiet pre-Thanksgiving week. Feeling grounded, healthy, and honest about what worked and what didn't."),
        ("2026-11-29", "Long holiday weekend", "Wonderful Thanksgiving with family, board games, and leftovers. Zero Slack peeking."),

        # --- DECEMBER 2026 ---
        ("2026-12-03", "Calm December", "Calendar is gentle and everyone is focused on wrapping loose ends rather than starting new fires."),
        ("2026-12-07", "Mobile demo love", "Clinical team loved the Mobile Check-in Prototype demo. Nice lighthearted win to close the year."),
        ("2026-12-11", "Prototype wrapped", "Marked Mobile Check-in Prototype finished. Feels great ending the year with clean edges."),
        ("2026-12-15", "Year-end retro thoughts", "Reading back through my notes—wild to see how differently I remember months vs. what actually happened, especially the blank June."),
        ("2026-12-18", "Boundary lessons", "Writing down three commitments for 2027: honor recovery weeks, question my gut when a month feels 'suspiciously calm', and never skip a full month of journaling again."),
        ("2026-12-22", "Cozy wind-down", "Wrapped up final code reviews and set my OOO responder. Coffee, rain on the windows, genuine peace."),
        ("2026-12-29", "Closing 2026", "Not a spotless year—August and September nearly broke me and June vanished off the map—but ending December proud, rested, and clearer-eyed than I started."),
    ]

    parts = [
        "# Maya Chen — 2026 Engineering & Personal Journal",
        "",
        "Personal reflections written 2–4 times per week. Dates are local (America/Los_Angeles).",
        "",
    ]
    for dt_str, title, body in entries:
        parts.append(f"## {dt_str} — {title}")
        parts.append(body)
        parts.append("")
    return "\n".join(parts)


def generate_expenses(rng: random.Random) -> str:
    """Generate expenses.csv with a clear spending spike in October 2026."""
    rows: list[tuple[str, float, str, str]] = []

    monthly_templates = [
        ("Groceries", 110, 180, ["Trader Joe's run", "PCC Market groceries", "Weekly produce & pantry", "Farmer's market haul"]),
        ("Dining", 32, 95, ["Lunch near office", "Thai takeout", "Dinner with friends", "Weekend brunch", "Sushi spot"]),
        ("Coffee", 6, 18, ["Espresso & pastry", "Morning pour-over", "Coffee chat latte"]),
        ("Transit", 22, 65, ["Light rail pass reload", "Rideshare home", "Parking downtown", "EV charging"]),
        ("Software", 15, 48, ["Cloud backup subscription", "Note-taking app renewal", "AI coding tool plan", "Music & podcasts"]),
        ("Health", 40, 120, ["Climbing gym membership", "Pharmacy refill", "Running shoes replacement", "Physio copay"]),
        ("Household", 25, 110, ["Home supplies", "Kitchen gadget", "Books & stationery", "Plants & soil"]),
    ]

    for month in range(1, 13):
        # 14-18 regular items per month (~$1,600-$2,150 baseline)
        num_items = rng.randint(15, 19)
        for _ in range(num_items):
            day = rng.randint(1, 28)
            cat, lo, hi, notes = rng.choice(monthly_templates)
            amt = round(rng.uniform(lo, hi), 2)
            # Slightly higher takeout/delivery during Aug-Sep crunch
            if month in (8, 9) and cat == "Dining":
                amt = round(amt * 1.35, 2)
                note = rng.choice(["Late-night takeout during release push", "War-room delivery dinner", "Quick lunch between meetings"])
            else:
                note = rng.choice(notes)
            rows.append((f"2026-{month:02d}-{day:02d}", amt, cat, note))

        # Fixed rent/utilities-adjacent monthly baseline item excluded to keep personal discretionary crisp;
        # add predictable monthly recurring personal bills so variance is super clean.
        rows.append((f"2026-{month:02d}-01", 210.00, "Utilities", "Internet, phone, and power bill"))
        rows.append((f"2026-{month:02d}-05", 165.00, "Health", "Therapy session (biweekly average)"))

    # Planted October 2026 spending spike (~$4,800 extra on top of ~$1,800 baseline => ~$6,600 total!)
    oct_spike_items = [
        ("2026-10-03", 1380.00, "Travel", "Round-trip flights to Lisbon (post-v3.0 PTO)"),
        ("2026-10-06", 1190.00, "Travel", "Boutique hotel stay in Lisbon (6 nights)"),
        ("2026-10-09", 415.00, "Dining", "Celebratory family & seafood dinner in Lisbon"),
        ("2026-10-10", 265.00, "Travel", "Day trips, trains, and museum passes"),
        ("2026-10-13", 849.00, "Home Office", "Ergonomic motorized standing desk upgrade"),
        ("2026-10-14", 679.00, "Home Office", "32-inch 4K monitor to fix crunch neck strain"),
        ("2026-10-22", 390.00, "Health", "Restorative weekend spa & wellness pass"),
        ("2026-10-26", 450.00, "Conference", "StaffEng Leadership Workshop registration"),
    ]
    rows.extend(oct_spike_items)

    # Sort chronologically
    rows.sort(key=lambda r: r[0])

    import io
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["date", "amount", "category", "note"])
    for dt_str, amt, cat, note in rows:
        writer.writerow([dt_str, f"{amt:.2f}", cat, note])
    return buf.getvalue()


def generate_projects() -> str:
    """Generate projects.csv with coherent project starts and finishes across 2026."""
    rows = [
        ("2026-01-12", "Atlas Auth v2", "start", "started"),
        ("2026-01-26", "API Rate Limiter", "start", "started"),
        ("2026-02-02", "On-Call Runbook Refresh", "start", "started"),
        ("2026-02-27", "API Rate Limiter", "finish", "completed"),
        ("2026-03-30", "Atlas Auth v2", "finish", "completed"),
        ("2026-04-06", "Observability Pipeline", "start", "started"),
        ("2026-04-17", "On-Call Runbook Refresh", "finish", "completed"),
        ("2026-05-04", "CareSync v3.0", "start", "started"),
        ("2026-06-19", "Observability Pipeline", "finish", "completed"),
        ("2026-07-13", "HIPAA Audit Prep", "start", "started"),
        ("2026-08-21", "HIPAA Audit Prep", "finish", "completed"),
        ("2026-09-08", "CareSync v3.0", "finish", "completed"),
        ("2026-09-14", "Incident Postmortem Automation", "start", "started"),
        ("2026-09-21", "Billing Ledger Refactor", "start", "started"),
        ("2026-10-09", "Incident Postmortem Automation", "finish", "completed"),
        ("2026-10-19", "Mobile Check-in Prototype", "start", "started"),
        ("2026-11-09", "2027 Platform Roadmap", "start", "in_progress"),
        ("2026-11-20", "Billing Ledger Refactor", "finish", "completed"),
        ("2026-12-11", "Mobile Check-in Prototype", "finish", "completed"),
    ]
    import io
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["date", "project", "event", "status"])
    writer.writerows(rows)
    return buf.getvalue()


def generate_retro() -> str:
    """Generate 4 quarterly retro notes for 2026 (without inventing June journal details)."""
    return """# 2026 Quarterly Retrospectives — Maya Chen

## Q1 2026 — Auth Cutover & Quiet Reflection
- **Date:** 2026-03-31
- **Shipped:** API Rate Limiter (Feb 27) and Atlas Auth v2 zero-downtime cutover (Mar 30).
- **What went well:** Clean RFC reviews in January and strong cross-team alignment got Atlas Auth v2 live with zero regressions.
- **What felt hard:** Energy dipped unexpectedly during March despite feeling like things were manageable on paper; sleep got choppy toward month end.
- **Adjustment for Q2:** Pay closer attention to early fatigue cues and carve out steadier afternoon focus time.

## Q2 2026 — Steady Recovery & Missing June Notes
- **Date:** 2026-06-30
- **Shipped:** On-Call Runbook Refresh (Apr 17) and Observability Pipeline (Jun 19); kicked off CareSync v3.0 (May 4).
- **What went well:** April and May brought healthier pacing, clearer SLO dashboards, and strong mentorship moments with Priya and Sam.
- **What felt hard:** Journaling stopped completely at the end of May—zero personal reflections were recorded for the entire month of June, so I have no reliable mood or energy record for that period.
- **Adjustment for Q3:** Set a recurring weekly check-in reminder so busy build months don't erase reflection entirely.

## Q3 2026 — CareSync v3.0 GA & Burnout Cost
- **Date:** 2026-09-30
- **Shipped:** HIPAA Audit Prep (Aug 21) and CareSync v3.0 GA (Sep 8); kicked off Incident Postmortem Automation (Sep 14) and Billing Ledger Refactor (Sep 21).
- **What went well:** Cross-team execution landed our largest release of the year and hospital pilot cutovers succeeded.
- **What felt hard:** August's release push saturated the calendar with war rooms, late-evening work after 8pm, and weekend shadow runs. That crunch spilled straight into September hypercare, triggering my lowest mood and energy of the year.
- **Adjustment for Q4:** Take real PTO in October, invest in home-office ergonomics, and hard-cap after-hours meetings for non-incident work.

## Q4 2026 — Recovery, Boundaries, & Clean Finish
- **Date:** 2026-12-20
- **Shipped:** Incident Postmortem Automation (Oct 9), Billing Ledger Refactor (Nov 20), and Mobile Check-in Prototype (Dec 11); initiated 2027 Platform Roadmap (Nov 9).
- **What went well:** October's travel break and desk upgrade (despite the obvious spending spike) completely reset my energy. Boundaries held in November and December—zero weekend deploys and steady delivery.
- **What felt hard:** Remembering to distrust my own gut impression of how busy a month was without checking actual calendar evidence.
- **Adjustment for 2027:** Build mandatory recovery buffers after major GA releases and review monthly objective metrics alongside journal entries.
"""


def main() -> None:
    rng = random.Random(20260401)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    cal_text, est_events = generate_calendar(rng)
    (OUT_DIR / "calendar.ics").write_text(cal_text, encoding="utf-8", newline="")
    (OUT_DIR / "journal.md").write_text(generate_journal(), encoding="utf-8")
    (OUT_DIR / "expenses.csv").write_text(generate_expenses(rng), encoding="utf-8")
    (OUT_DIR / "projects.csv").write_text(generate_projects(), encoding="utf-8")
    (OUT_DIR / "retro.md").write_text(generate_retro(), encoding="utf-8")

    print(f"Generated demo dataset in {OUT_DIR} (estimated calendar occurrences: ~{est_events})")


if __name__ == "__main__":
    main()
