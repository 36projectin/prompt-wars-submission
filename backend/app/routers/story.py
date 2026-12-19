"""Shareable story + leakage check router (owned by Agent D)."""

from __future__ import annotations

import json
import logging
import re
import secrets
from collections import defaultdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select

from ..contracts import (
    MetricSource,
    Story,
    StoryChapter,
    StoryDraftLLM,
    StoryRequest,
)
from ..db import get_session
from ..llm import gemini_json
from ..models import Evidence, Insight, MonthlyMetric
from ..privacy import effective_tier, tier_allowed_for_audience

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["story"])

_WORD_RE = re.compile(r"[a-z0-9]+")
_CURRENCY_RE = re.compile(r"\$\s*([\d,]+(?:\.\d{1,2})?)")
_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(\+?\d[\d\s\-().]{7,}\d)(?!\d)")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?)?$")
_MAX_VIOLATIONS_PER_CHECK = 25

_SEASON_ORDER = ("Winter", "Spring", "Summer", "Fall")
_MONTH_TO_SEASON = {
    12: "Winter",
    1: "Winter",
    2: "Winter",
    3: "Spring",
    4: "Spring",
    5: "Spring",
    6: "Summer",
    7: "Summer",
    8: "Summer",
    9: "Fall",
    10: "Fall",
    11: "Fall",
}


def _tokenize(text: str) -> list[str]:
    return _WORD_RE.findall((text or "").lower())


def _build_ngrams(tokens: list[str], n: int = 5) -> set[tuple[str, ...]]:
    if len(tokens) < n:
        return set()
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def _parse_amount(raw: str) -> float | None:
    try:
        return float(raw.replace(",", "").strip())
    except ValueError:
        return None


def _normalize_phone_digits(raw: str) -> str | None:
    stripped = raw.strip()
    if _ISO_DATE_RE.match(stripped):
        return None
    # Also exclude patterns that look strictly like YYYY-MM-DD inside longer numeric chunks
    if re.fullmatch(r"\d{4}[-/]\d{2}[-/]\d{2}", stripped):
        return None
    digits = re.sub(r"\D", "", stripped)
    # Typical phone numbers have 7 to 15 digits
    if not (7 <= len(digits) <= 15):
        return None
    # Ignore pure 8-digit ISO-like YYYYMMDD values
    if len(digits) == 8 and (digits.startswith("19") or digits.startswith("20")):
        return None
    return digits


def _extract_sensitive_values(ev: Evidence) -> dict[str, Any]:
    text = ev.text or ""
    amounts: list[tuple[float, str]] = []
    seen_amt_keys: set[int] = set()

    for m in _CURRENCY_RE.finditer(text):
        val = _parse_amount(m.group(1))
        if val is not None and val >= 25.0:
            key = round(val * 100)
            if key not in seen_amt_keys:
                seen_amt_keys.add(key)
                amounts.append((val, m.group(0).strip()))

    struct = ev.structured or {}
    raw_struct_amt = struct.get("amount")
    structured_amounts: list[tuple[float, str]] = []
    if isinstance(raw_struct_amt, (int, float)) and not isinstance(raw_struct_amt, bool):
        val = float(raw_struct_amt)
        if val >= 50.0:
            structured_amounts.append((val, f"${val:,.2f}" if val % 1 else f"${int(val):,}"))
    elif isinstance(raw_struct_amt, str):
        val = _parse_amount(raw_struct_amt.lstrip("$"))
        if val is not None and val >= 50.0:
            structured_amounts.append((val, f"${val:,.2f}" if val % 1 else f"${int(val):,}"))

    emails = sorted({m.group(0).lower() for m in _EMAIL_RE.finditer(text)})

    phones: list[tuple[str, str]] = []
    seen_phone_digits: set[str] = set()
    for m in _PHONE_RE.finditer(text):
        raw_phone = m.group(1).strip()
        digits = _normalize_phone_digits(raw_phone)
        if digits and digits not in seen_phone_digits:
            seen_phone_digits.add(digits)
            phones.append((digits, raw_phone))

    return {
        "amounts": amounts,
        "structured_amounts": structured_amounts,
        "emails": emails,
        "phones": phones,
    }


def _story_contains_amount(story_text: str, story_currency_vals: set[int], amount: float, *, from_structured: bool) -> bool:
    cents_key = round(amount * 100)
    if cents_key in story_currency_vals:
        return True
    if not from_structured:
        return False

    # For structured amounts >= 50, also catch bare formatted representations (e.g., "1,234", "1234.56")
    candidates: set[str] = set()
    if abs(amount - round(amount)) < 0.005:
        iv = int(round(amount))
        candidates.add(f"{iv:,}")
        candidates.add(f"{iv}.00")
        if iv >= 1000:
            candidates.add(f"{iv}")
    else:
        candidates.add(f"{amount:,.2f}")
        candidates.add(f"{amount:.2f}")

    for cand in candidates:
        pattern = re.compile(rf"(?<!\d){re.escape(cand)}(?!\d)")
        if pattern.search(story_text):
            return True
    return False


def run_leakage_check(
    story_text: str,
    cited_evidence_ids: list[str],
    audience: str,
    all_evidence: list[Evidence],
) -> dict[str, Any]:
    """Run deterministic privacy leakage checks on a generated story.

    Checks:
      (a) Tier check: every cited evidence ID exists and is allowed for `audience`.
      (b) 5-gram overlap scan: exact normalized 5-word sequences vs disallowed evidence.
      (c) Regex PII/amount scan: currency amounts, structured amounts >= 50, emails, and phones.
    """
    ev_by_id = {ev.id: ev for ev in all_evidence}
    allowed_evidence = [
        ev for ev in all_evidence if tier_allowed_for_audience(ev.privacy_tier, audience)
    ]
    disallowed_evidence = [
        ev for ev in all_evidence if not tier_allowed_for_audience(ev.privacy_tier, audience)
    ]

    tier_violations: list[dict[str, Any]] = []
    ngram_violations: list[dict[str, Any]] = []
    pii_violations: list[dict[str, Any]] = []
    offending_items: list[dict[str, Any]] = []

    # (a) Tier lineage check on all cited/referenced evidence IDs
    for cid in dict.fromkeys(cited_evidence_ids or []):
        ev = ev_by_id.get(cid)
        if ev is None:
            item = {
                "evidence_id": cid,
                "privacy_tier": None,
                "reason": "Referenced evidence ID does not exist in dataset.",
            }
            tier_violations.append(item)
            offending_items.append({"check": "tier", **item})
        elif not tier_allowed_for_audience(ev.privacy_tier, audience):
            item = {
                "evidence_id": cid,
                "privacy_tier": ev.privacy_tier,
                "audience": audience,
                "reason": f"Evidence tier '{ev.privacy_tier}' is not allowed for '{audience}' audience.",
            }
            tier_violations.append(item)
            offending_items.append({"check": "tier", **item})

    # (b) 5-gram overlap scan against private evidence text (zero tolerance),
    # and 6-gram overlap against non-private disallowed (e.g. `team`) items so shared
    # project titles like "the on call runbook refresh" don't false-positive while any
    # copied sentence or private phrase is still blocked.
    story_tokens = _tokenize(story_text)
    story_ngrams_5 = _build_ngrams(story_tokens, 5)
    story_ngrams_6 = _build_ngrams(story_tokens, 6)
    allowed_ngrams_6: set[tuple[str, ...]] = set()
    if story_ngrams_6 and allowed_evidence:
        for aev in allowed_evidence:
            allowed_ngrams_6 |= _build_ngrams(_tokenize(aev.text), 6)
    seen_ngrams: set[tuple[str, str]] = set()
    if story_ngrams_5:
        for ev in disallowed_evidence:
            if len(ngram_violations) >= _MAX_VIOLATIONS_PER_CHECK:
                break
            is_private = str(ev.privacy_tier).strip().lower() == "private"
            if is_private:
                ev_ngrams = _build_ngrams(_tokenize(ev.text), 5)
                overlap = sorted(story_ngrams_5 & ev_ngrams)
            else:
                ev_ngrams = _build_ngrams(_tokenize(ev.text), 6)
                overlap = sorted((story_ngrams_6 - allowed_ngrams_6) & ev_ngrams)
            for gram in overlap:
                phrase = " ".join(gram)
                key = (phrase, ev.id)
                if key in seen_ngrams:
                    continue
                seen_ngrams.add(key)
                item = {
                    "ngram": phrase,
                    "evidence_id": ev.id,
                    "privacy_tier": ev.privacy_tier,
                    "reason": f"Exact 5-word overlap with {ev.privacy_tier} evidence.",
                }
                ngram_violations.append(item)
                offending_items.append({"check": "ngram", **item})
                if len(ngram_violations) >= _MAX_VIOLATIONS_PER_CHECK:
                    break

    # (c) Regex PII / currency amount scan against ALL disallowed evidence
    story_lower = (story_text or "").lower()
    story_currency_vals: set[int] = set()
    for m in _CURRENCY_RE.finditer(story_text or ""):
        val = _parse_amount(m.group(1))
        if val is not None:
            story_currency_vals.add(round(val * 100))

    story_emails = {m.group(0).lower() for m in _EMAIL_RE.finditer(story_text or "")}
    story_phones: set[str] = set()
    for m in _PHONE_RE.finditer(story_text or ""):
        digits = _normalize_phone_digits(m.group(1))
        if digits:
            story_phones.add(digits)

    seen_pii: set[tuple[str, str, str]] = set()
    for ev in disallowed_evidence:
        if len(pii_violations) >= _MAX_VIOLATIONS_PER_CHECK:
            break
        sensitive = _extract_sensitive_values(ev)

        for val, raw in sensitive["amounts"]:
            if _story_contains_amount(story_text or "", story_currency_vals, val, from_structured=False):
                norm = f"{round(val * 100)}"
                key = ("amount", norm, ev.id)
                if key not in seen_pii:
                    seen_pii.add(key)
                    item = {
                        "kind": "amount",
                        "value": raw,
                        "evidence_id": ev.id,
                        "privacy_tier": ev.privacy_tier,
                        "reason": f"Private dollar amount '{raw}' leaked into story.",
                    }
                    pii_violations.append(item)
                    offending_items.append({"check": "pii", **item})

        for val, raw in sensitive["structured_amounts"]:
            if _story_contains_amount(story_text or "", story_currency_vals, val, from_structured=True):
                norm = f"{round(val * 100)}"
                key = ("amount", norm, ev.id)
                if key not in seen_pii:
                    seen_pii.add(key)
                    item = {
                        "kind": "amount",
                        "value": raw,
                        "evidence_id": ev.id,
                        "privacy_tier": ev.privacy_tier,
                        "reason": f"Structured private amount '{raw}' leaked into story.",
                    }
                    pii_violations.append(item)
                    offending_items.append({"check": "pii", **item})

        for email in sensitive["emails"]:
            if email in story_emails or email in story_lower:
                key = ("email", email, ev.id)
                if key not in seen_pii:
                    seen_pii.add(key)
                    item = {
                        "kind": "email",
                        "value": email,
                        "evidence_id": ev.id,
                        "privacy_tier": ev.privacy_tier,
                        "reason": f"Private email address '{email}' leaked into story.",
                    }
                    pii_violations.append(item)
                    offending_items.append({"check": "pii", **item})

        for digits, raw in sensitive["phones"]:
            if digits in story_phones:
                key = ("phone", digits, ev.id)
                if key not in seen_pii:
                    seen_pii.add(key)
                    item = {
                        "kind": "phone",
                        "value": raw,
                        "evidence_id": ev.id,
                        "privacy_tier": ev.privacy_tier,
                        "reason": f"Private phone number '{raw}' leaked into story.",
                    }
                    pii_violations.append(item)
                    offending_items.append({"check": "pii", **item})

    passed = not (tier_violations or ngram_violations or pii_violations)
    return {
        "passed": passed,
        "tier_violations": tier_violations,
        "ngram_violations": ngram_violations,
        "pii_violations": pii_violations,
        "offending_items": offending_items,
    }


def _flatten_story_text(title: str, chapters: list[StoryChapter], what_i_learned: list[str]) -> str:
    parts: list[str] = [title]
    for ch in chapters:
        parts.append(ch.season)
        parts.append(ch.title)
        parts.append(ch.narrative)
        parts.extend(ch.highlights)
    parts.extend(what_i_learned)
    return "\n\n".join(p for p in parts if p)


def _render_markdown(
    title: str,
    audience: str,
    chapters: list[dict[str, Any]],
    what_i_learned: list[str],
    excluded_count: int,
    created_at: datetime,
    stale: bool = False,
) -> str:
    lines: list[str] = [f"# {title}", ""]
    date_label = created_at.strftime("%B %d, %Y")
    lines.append(f"*Audience: {audience.title()} · Published {date_label} · {excluded_count} items excluded*")
    lines.append("")
    if stale:
        lines.append("> **Note:** This story is stale because privacy tiers or overrides changed after it was published.")
        lines.append("")

    for ch in chapters:
        season = ch.get("season", "")
        ch_title = ch.get("title", "")
        heading = f"{season}: {ch_title}" if season and ch_title else (ch_title or season or "Chapter")
        lines.append(f"## {heading}")
        lines.append("")
        narrative = str(ch.get("narrative", "")).strip()
        if narrative:
            lines.append(narrative)
            lines.append("")
        highlights = ch.get("highlights") or []
        if highlights:
            for h in highlights:
                lines.append(f"- {h}")
            lines.append("")

    if what_i_learned:
        lines.append("## What I Learned")
        lines.append("")
        for item in what_i_learned:
            lines.append(f"- {item}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def _story_to_dict(story: Story) -> dict[str, Any]:
    markdown = _render_markdown(
        title=story.title,
        audience=story.audience,
        chapters=story.chapters_json or [],
        what_i_learned=story.what_i_learned_json or [],
        excluded_count=story.excluded_count,
        created_at=story.created_at,
        stale=story.stale,
    )
    return {
        "share_id": story.share_id,
        "dataset_id": story.dataset_id,
        "audience": story.audience,
        "title": story.title,
        "chapters": story.chapters_json or [],
        "what_i_learned": story.what_i_learned_json or [],
        "excluded_count": story.excluded_count,
        "included_evidence_ids": story.included_evidence_ids_json or [],
        "check_passed": story.check_passed,
        "check_details": story.check_details_json or {},
        "stale": story.stale,
        "created_at": story.created_at.isoformat(),
        "url": f"/story/{story.share_id}",
        "markdown": markdown,
    }


def _season_for_month(month_key: str) -> str:
    try:
        m = int(month_key.split("-")[1])
        return _MONTH_TO_SEASON.get(m, "Year")
    except (IndexError, ValueError):
        return "Year"


def _build_fallback_story(
    requested_title: str | None,
    audience: str,
    allowed_insights: list[Insight],
    allowed_evidence: list[Evidence],
) -> StoryDraftLLM:
    title = (requested_title or "").strip() or (
        "My Year in Review — Public Edition" if audience == "public" else "My Year in Review — Team Edition"
    )
    by_season_insights: dict[str, list[Insight]] = defaultdict(list)
    for ins in allowed_insights:
        season = _season_for_month(ins.months[0]) if ins.months else "Winter"
        by_season_insights[season].append(ins)

    chapters: list[StoryChapter] = []
    if by_season_insights:
        for season in (*_SEASON_ORDER, "Year"):
            items = by_season_insights.get(season)
            if not items:
                continue
            cited_ids = list(
                dict.fromkeys(eid for ins in items for eid in (ins.cited_evidence_ids or []))
            )
            narrative = " ".join(ins.claim.strip() for ins in items if ins.claim and ins.claim.strip())
            highlights = [ins.title.strip() for ins in items if ins.title and ins.title.strip()][:5]
            chapters.append(
                StoryChapter(
                    season=season,
                    title=items[0].title if len(items) == 1 else f"{season} Reflections",
                    narrative=narrative or "Key patterns observed in approved records for this season.",
                    highlights=highlights,
                    cited_evidence_ids=cited_ids,
                )
            )
    else:
        by_season_ev: dict[str, list[Evidence]] = defaultdict(list)
        for ev in allowed_evidence:
            season = _MONTH_TO_SEASON.get(ev.timestamp.month, "Year")
            by_season_ev[season].append(ev)
        for season in (*_SEASON_ORDER, "Year"):
            evs = by_season_ev.get(season)
            if not evs:
                continue
            sample_ids = [e.id for e in evs[:8]]
            types = sorted({e.source_type for e in evs})
            chapters.append(
                StoryChapter(
                    season=season,
                    title=f"{season} Snapshot",
                    narrative=(
                        f"This season includes {len(evs)} approved record(s) across "
                        f"{', '.join(types)}."
                    ),
                    highlights=[f"{len(evs)} shareable {season.lower()} records captured"],
                    cited_evidence_ids=sample_ids,
                )
            )

    what_i_learned = [
        ins.title.strip() for ins in allowed_insights[:4] if ins.title and ins.title.strip()
    ] or [
        "Only approved records within the selected privacy tier are included in this edition.",
    ]

    return StoryDraftLLM(title=title, chapters=chapters, what_i_learned=what_i_learned)


def _allowed_monthly_summaries(
    session: Session,
    dataset_id: str,
    allowed_evidence_ids: set[str],
) -> list[dict[str, Any]]:
    """Return monthly metrics strictly tied only to allowed evidence rows."""
    metric_rows = list(
        session.exec(
            select(MonthlyMetric)
            .where(MonthlyMetric.dataset_id == dataset_id)
            .order_by(MonthlyMetric.month)
        ).all()
    )
    if not metric_rows:
        return []

    ms_rows = session.exec(
        select(MetricSource.metric_key, MetricSource.evidence_id).where(
            MetricSource.dataset_id == dataset_id
        )
    ).all()
    if not ms_rows:
        # No lineage rows available; omit raw monthly totals to avoid accidental leakage.
        return []

    metric_to_ev: dict[str, set[str]] = defaultdict(set)
    for mk, eid in ms_rows:
        metric_to_ev[mk].add(eid)

    summaries: list[dict[str, Any]] = []
    for row in metric_rows:
        safe_metrics: dict[str, Any] = {}
        for name, value in (row.metrics_json or {}).items():
            full_key = f"{row.month}.{name}"
            linked = metric_to_ev.get(full_key)
            if linked and linked.issubset(allowed_evidence_ids):
                safe_metrics[name] = value
        if safe_metrics:
            summaries.append({"month": row.month, "metrics": safe_metrics})
    return summaries


def _build_evidence_packet(
    allowed_insights: list[Insight],
    allowed_evidence: list[Evidence],
    limit: int = 120,
) -> list[dict[str, Any]]:
    cited_priority = {
        eid for ins in allowed_insights for eid in (ins.cited_evidence_ids or [])
    }
    ordered = sorted(
        allowed_evidence,
        key=lambda e: (0 if e.id in cited_priority else 1, e.timestamp),
    )
    packet: list[dict[str, Any]] = []
    for ev in ordered[:limit]:
        packet.append(
            {
                "id": ev.id,
                "source_type": ev.source_type,
                "date": ev.timestamp.date().isoformat(),
                "text": (ev.text or "")[:300],
            }
        )
    return packet


@router.post("/story")
def create_story(
    req: StoryRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    audience = req.audience
    dataset_id = req.dataset_id

    all_evidence = list(
        session.exec(
            select(Evidence)
            .where(Evidence.dataset_id == dataset_id)
            .order_by(Evidence.timestamp)
        ).all()
    )
    all_insights = list(
        session.exec(
            select(Insight).where(Insight.dataset_id == dataset_id)
        ).all()
    )

    # STRICT FILTER FIRST before building any prompt
    allowed_insights: list[Insight] = []
    excluded_insights: list[Insight] = []
    for ins in all_insights:
        eff = effective_tier(session, ins)
        if tier_allowed_for_audience(eff, audience):
            allowed_insights.append(ins)
        else:
            excluded_insights.append(ins)

    allowed_evidence = [
        ev for ev in all_evidence if tier_allowed_for_audience(ev.privacy_tier, audience)
    ]
    allowed_evidence_ids = {ev.id for ev in allowed_evidence}
    excluded_evidence_count = len(all_evidence) - len(allowed_evidence)
    excluded_insight_count = len(excluded_insights)
    excluded_count = excluded_insight_count

    if not allowed_insights and not allowed_evidence:
        if audience == "public":
            msg = (
                "No insights or evidence are marked 'public' yet. "
                "Update non-private sources or insights to 'public' in Privacy Controls before publishing a public story."
            )
        else:
            msg = (
                "No insights or evidence are eligible for a 'team' story yet. "
                "Mark non-private sources or insights as 'team' or 'public' first."
            )
        raise HTTPException(status_code=400, detail=msg)

    allowed_monthly = _allowed_monthly_summaries(session, dataset_id, allowed_evidence_ids)
    insights_payload = [
        {
            "id": ins.id,
            "type": ins.type,
            "title": ins.title,
            "claim": ins.claim,
            "months": ins.months,
            "evidence_strength": ins.evidence_strength,
            "cited_evidence_ids": ins.cited_evidence_ids,
        }
        for ins in allowed_insights
    ]
    evidence_packet = _build_evidence_packet(allowed_insights, allowed_evidence)
    desired_title = (req.title or "").strip() or f"My Year in Review ({audience.title()} Edition)"

    prompt = f"""You are an editorial writer crafting a shareable, honest Year-in-Review story for the '{audience}' audience.

RULES:
- Use ONLY the approved insights, approved evidence, and approved monthly summaries provided below.
- Organize the year into seasonal chapters (Winter, Spring, Summer, Fall — include chapters where evidence exists).
- Each chapter needs a short evocative title, a warm plainspoken narrative paragraph, 2-4 crisp bullet highlights, and `cited_evidence_ids` copied verbatim from the approved evidence items below.
- Include 3-5 concise takeaways in `what_i_learned`.
- Do NOT invent events, numbers, private amounts, email addresses, or phone numbers.
- Use fresh, original wording rather than echoing stock phrases like "kicked off [project]" or copying phrasing verbatim from records.
- Suggested title: {desired_title}

APPROVED INSIGHTS:
{json.dumps(insights_payload, indent=2)}

APPROVED MONTHLY SUMMARIES:
{json.dumps(allowed_monthly, indent=2)}

APPROVED EVIDENCE ITEMS:
{json.dumps(evidence_packet, indent=1)}
"""

    generation_mode = "gemini"
    try:
        draft = gemini_json(prompt, StoryDraftLLM, temperature=0.35)
    except Exception as exc:
        logger.warning("Gemini story generation unavailable (%s); using deterministic fallback.", exc)
        generation_mode = "fallback"
        draft = _build_fallback_story(req.title, audience, allowed_insights, allowed_evidence)

    final_title = (req.title or "").strip() or draft.title or desired_title
    chapters = draft.chapters or []
    what_i_learned = draft.what_i_learned or []

    # Preserve ALL cited_evidence_ids (do NOT strip forbidden/unknown IDs) so Check (a) catches any echo.
    all_cited_ids = list(
        dict.fromkeys(
            cid
            for ch in chapters
            for cid in (ch.cited_evidence_ids or [])
            if cid
        )
    )
    story_text = _flatten_story_text(final_title, chapters, what_i_learned)

    leakage = run_leakage_check(
        story_text=story_text,
        cited_evidence_ids=all_cited_ids,
        audience=audience,
        all_evidence=all_evidence,
    )

    check_details: dict[str, Any] = {
        **leakage,
        "excluded_insight_count": excluded_insight_count,
        "excluded_evidence_count": excluded_evidence_count,
        "allowed_insight_count": len(allowed_insights),
        "allowed_evidence_count": len(allowed_evidence),
        "tier_check_passed": len(leakage["tier_violations"]) == 0,
        "ngram_check_passed": len(leakage["ngram_violations"]) == 0,
        "pii_check_passed": len(leakage["pii_violations"]) == 0,
        "generation_mode": generation_mode,
    }

    if not leakage["passed"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Publishing blocked by leakage check.",
                "blocked": True,
                "check_passed": False,
                "excluded_count": excluded_count,
                "check_details": check_details,
            },
        )

    share_id = secrets.token_urlsafe(8)
    story = Story(
        share_id=share_id,
        dataset_id=dataset_id,
        audience=audience,
        title=final_title,
        chapters_json=[ch.model_dump() for ch in chapters],
        what_i_learned_json=list(what_i_learned),
        excluded_count=excluded_count,
        included_evidence_ids_json=all_cited_ids,
        check_passed=True,
        check_details_json=check_details,
        stale=False,
    )
    session.add(story)
    session.commit()
    session.refresh(story)

    return _story_to_dict(story)


@router.get("/stories")
def list_stories(
    dataset_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    rows = list(
        session.exec(
            select(Story)
            .where(Story.dataset_id == dataset_id)
            .order_by(Story.created_at.desc())
        ).all()
    )
    return [_story_to_dict(row) for row in rows]


@router.get("/story/{share_id}")
def get_story(
    share_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    story = session.get(Story, share_id)
    if story is None:
        raise HTTPException(status_code=404, detail="Story not found.")
    return _story_to_dict(story)
