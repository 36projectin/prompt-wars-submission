"""Ask-your-year Q&A router grounded in BM25 retrieval, monthly metrics, and Phase 1 verification."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from rank_bm25 import BM25Okapi
from sqlmodel import Session, select

from ..config import get_settings
from ..contracts import AskRequest, AskResponse, Override
from ..db import get_session
from ..llm import GeminiNotConfiguredError, gemini_json
from ..metrics import compute_evidence_strength
from ..models import Evidence, Gap, Insight, MonthlyMetric
from ..schemas import BatchSupportCheckResponse, SupportCheckResult

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["ask"])

MAX_CONTEXT_CHUNKS = 20
MAX_CHUNK_TEXT = 360

MONTH_NAMES: dict[str, int] = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

QUARTER_MONTHS: dict[int, list[int]] = {
    1: [1, 2, 3],
    2: [4, 5, 6],
    3: [7, 8, 9],
    4: [10, 11, 12],
}

CALENDAR_LOAD_KEYS = (
    "meeting_hours",
    "late_evening_hours",
    "weekend_work_hours",
    "longest_focus_block_hours",
)

ENERGY_KEYWORDS = (
    "energy",
    "energiz",
    "drain",
    "stress",
    "burnout",
    "burned out",
    "burn out",
    "tired",
    "exhaust",
    "fatigue",
    "mood",
    "overwhelm",
    "depleted",
    "recharge",
    "recovery",
    "calm",
    "wellbeing",
    "well-being",
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_ISO_MONTH_RE = re.compile(r"\b(20\d{2})-(0[1-9]|1[0-2])\b")
_QUARTER_RE = re.compile(r"\bq([1-4])(?:\s*(20\d{2}))?\b", re.IGNORECASE)
_MONTH_PREPOSITION_MAY_RE = re.compile(
    r"(?:\b(?:in|during|for|from|of|by|after|before|since|through|about|around|into|between|and|or)\s+may\b|\bmay\s+20\d{2}\b|\bMay\b)"
)
_MONTH_WORD_RE = re.compile(
    r"\b(january|jan|february|feb|march|mar|april|apr|june|jun|july|jul|august|aug|september|sept|sep|october|oct|november|nov|december|dec)\b",
    re.IGNORECASE,
)


class _AskLLMDraft(BaseModel):
    answer: str
    cited_evidence_ids: list[str] = Field(default_factory=list)
    cited_metric_keys: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    related_insight_ids: list[str] = Field(default_factory=list)


def tokenize(text: str) -> list[str]:
    """Tokenize text into lowercase alphanumeric terms for BM25."""
    return _TOKEN_RE.findall((text or "").lower())


def parse_month_filters(question: str, available_months: list[str] | None = None) -> list[str]:
    """Parse explicit YYYY-MM, month names/abbreviations, or quarters (Q1-Q4) from a question.

    Maps month numbers without an explicit year to matching years present in `available_months`
    (defaulting to the most common/latest year in `available_months`, or '2026').
    """
    if not question:
        return []

    avail = sorted(set(available_months or []))
    default_year = avail[-1].split("-", 1)[0] if avail else "2026"
    years_for_month: dict[int, list[str]] = {}
    for mk in avail:
        parts = mk.split("-")
        if len(parts) == 2 and parts[1].isdigit():
            years_for_month.setdefault(int(parts[1]), []).append(parts[0])

    selected: list[str] = []
    seen: set[str] = set()

    def add_month(mk: str) -> None:
        if mk not in seen:
            seen.add(mk)
            selected.append(mk)

    def add_month_num(month_num: int, explicit_year: str | None = None) -> None:
        if explicit_year:
            add_month(f"{explicit_year}-{month_num:02d}")
            return
        yrs = years_for_month.get(month_num)
        if yrs:
            for yr in yrs:
                add_month(f"{yr}-{month_num:02d}")
        else:
            add_month(f"{default_year}-{month_num:02d}")

    # 1. Explicit YYYY-MM
    for yr, mo in _ISO_MONTH_RE.findall(question):
        add_month(f"{yr}-{mo}")

    # 2. Quarters (Q1..Q4)
    for q_str, explicit_year in _QUARTER_RE.findall(question):
        q_num = int(q_str)
        for m_num in QUARTER_MONTHS.get(q_num, []):
            add_month_num(m_num, explicit_year or None)

    # 3. Named months (all except ambiguous lowercase modal "may")
    for m in _MONTH_WORD_RE.finditer(question):
        token = m.group(1).lower()
        m_num = MONTH_NAMES.get(token)
        if m_num:
            add_month_num(m_num)

    # 4. "May" only when capitalized or used in a clear date context
    if _MONTH_PREPOSITION_MAY_RE.search(question):
        add_month_num(5)

    return sorted(selected)


def is_energy_question(question: str) -> bool:
    """Detect questions about energy, drain, stress, burnout, mood, or overwhelm."""
    q_low = (question or "").lower()
    return any(kw in q_low for kw in ENERGY_KEYWORDS)


def _evidence_search_text(ev: Evidence) -> str:
    themes = " ".join(str(t) for t in (ev.themes or []))
    date_str = ev.timestamp.strftime("%Y-%m-%d %Y-%m %B %b")
    return f"{ev.source_type} {ev.locator} {date_str} {themes} {ev.text}"


def retrieve_evidence_bm25(
    question: str,
    evidences: list[Evidence],
    month_filters: list[str] | None = None,
    *,
    limit: int = MAX_CONTEXT_CHUNKS,
    energy_focus: bool = False,
) -> list[Evidence]:
    """Retrieve candidate Evidence chunks using BM25Okapi over text, source_type, locator, and themes.

    If `month_filters` are provided, prioritize matching month evidence first and only pad with
    top global matches if the filtered month(s) have very few rows.
    """
    if not evidences or limit <= 0:
        return []

    query_tokens = tokenize(question)
    if energy_focus:
        query_tokens.extend(["energy", "tired", "exhausted", "calm", "meeting", "late", "weekend"])

    corpus_tokens = [tokenize(_evidence_search_text(ev)) for ev in evidences]
    # Guard against empty token docs so BM25 stays stable.
    safe_corpus = [toks if toks else ["_empty"] for toks in corpus_tokens]

    if query_tokens:
        bm25 = BM25Okapi(safe_corpus)
        raw_scores = bm25.get_scores(query_tokens)
        scored_indices = sorted(
            range(len(evidences)),
            key=lambda i: (float(raw_scores[i]), evidences[i].timestamp),
            reverse=True,
        )
    else:
        scored_indices = list(range(len(evidences)))

    ranked_all = [evidences[i] for i in scored_indices]
    month_set = set(month_filters or [])

    selected: list[Evidence] = []
    seen_ids: set[str] = set()

    def add_ev(ev: Evidence) -> None:
        if ev.id not in seen_ids and len(selected) < limit:
            seen_ids.add(ev.id)
            selected.append(ev)

    if month_set:
        month_matches = [ev for ev in ranked_all if ev.timestamp.strftime("%Y-%m") in month_set]
        if energy_focus:
            # Ensure both journal and calendar signals from target months are represented if available
            for stype in ("journal", "calendar"):
                for ev in month_matches:
                    if ev.source_type == stype:
                        add_ev(ev)
                        if sum(1 for s in selected if s.source_type == stype) >= max(4, limit // 3):
                            break
        for ev in month_matches:
            add_ev(ev)
        # If the filtered month(s) have very few rows (e.g., a gap month), pad with top global matches
        if len(month_matches) < 6:
            for ev in ranked_all:
                add_ev(ev)
    else:
        if energy_focus:
            # Guarantee both subjective journal entries and objective calendar entries in top context
            for stype, quota in (("journal", 6), ("calendar", 6)):
                count = 0
                for ev in ranked_all:
                    if ev.source_type == stype:
                        before = len(selected)
                        add_ev(ev)
                        if len(selected) > before:
                            count += 1
                        if count >= quota:
                            break
        for ev in ranked_all:
            add_ev(ev)

    return selected


def build_metric_lookup(metric_rows: list[MonthlyMetric]) -> dict[str, Any]:
    lookup: dict[str, Any] = {}
    for m in metric_rows:
        for k, v in (m.metrics_json or {}).items():
            lookup[f"{m.month}.{k}"] = v
    return lookup


def detect_energy_and_gap_caveats(
    months_to_check: list[str],
    metric_by_month: dict[str, MonthlyMetric],
    gaps: list[Gap],
    *,
    energy_focus: bool,
) -> list[str]:
    """Build explicit honesty caveats for single-signal months and unrecorded gap overlaps."""
    caveats: list[str] = []
    if not months_to_check:
        return caveats

    month_set = set(months_to_check)

    # Gap overlap warnings (always flag explicitly)
    for g in gaps:
        overlap = sorted(month_set.intersection(set(g.months or [])))
        if overlap:
            caveats.append(
                f"Unrecorded gap overlaps {', '.join(overlap)}: {g.note} Avoid assuming activity during this span."
            )

    if energy_focus:
        for mk in sorted(month_set):
            row = metric_by_month.get(mk)
            if row is None:
                continue
            m = row.metrics_json or {}
            has_journal = (
                int(m.get("journal_entry_count", row.journal_entry_count) or 0) > 0
                and m.get("journal_avg_energy", row.journal_avg_energy) is not None
            )
            has_calendar = (
                int(m.get("meeting_count", row.meeting_count) or 0) > 0
                or float(m.get("meeting_hours", row.meeting_hours) or 0.0) > 0.0
                or float(m.get("late_evening_hours", row.late_evening_hours) or 0.0) > 0.0
                or float(m.get("weekend_work_hours", row.weekend_work_hours) or 0.0) > 0.0
            )
            if has_calendar and not has_journal:
                caveats.append(
                    f"{mk} has calendar load data ({m.get('meeting_hours', 0)} meeting hrs) but no journal energy entries — only one signal is available."
                )
            elif has_journal and not has_calendar:
                caveats.append(
                    f"{mk} has journal energy data (avg {m.get('journal_avg_energy')}) but no calendar load records — only one signal is available."
                )

    return _dedupe_strings(caveats)


def _dedupe_strings(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        clean = (item or "").strip()
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def _select_relevant_insights(
    question: str,
    insights: list[Insight],
    month_filters: list[str],
    limit: int = 8,
) -> list[Insight]:
    if not insights:
        return []
    q_tokens = set(tokenize(question))
    month_set = set(month_filters)

    def score(ins: Insight) -> tuple[int, int, int]:
        m_hits = len(month_set.intersection(set(ins.months or [])))
        t_tokens = set(tokenize(f"{ins.title} {ins.claim} {ins.type}"))
        kw_hits = len(q_tokens.intersection(t_tokens))
        strength_bonus = 1 if ins.evidence_strength == "Strong" else 0
        return (m_hits, kw_hits, strength_bonus)

    ordered = sorted(insights, key=score, reverse=True)
    return ordered[:limit]


def _verify_citations_cached(
    claim: str,
    candidate_ids: list[str],
    evidence_by_id: dict[str, Evidence],
) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    """Run Phase 1 citation verification using cached `gemini_json` with `BatchSupportCheckResponse`.

    (a) Drops any ID missing from `evidence_by_id`.
    (b) Grades every existing (claim, evidence chunk) pair as supports|partial|no and keeps only 'supports'.
    """
    unique_ids = list(dict.fromkeys(cid.strip() for cid in candidate_ids if cid and cid.strip()))
    kept_ids: list[str] = []
    dropped_ids: list[str] = []
    checks: list[dict[str, Any]] = []

    to_check: list[Evidence] = []
    for cid in unique_ids:
        ev = evidence_by_id.get(cid)
        if ev is None:
            dropped_ids.append(cid)
            checks.append(
                {
                    "evidence_id": cid,
                    "verdict": "missing",
                    "reason": "Dropped: citation ID does not exist in stored evidence.",
                    "kept": False,
                }
            )
        else:
            to_check.append(ev)

    if not to_check:
        return kept_ids, dropped_ids, checks

    chunks_payload = [
        {
            "evidence_id": ev.id,
            "source_type": ev.source_type,
            "timestamp": ev.timestamp.isoformat(),
            "source_file": ev.source_file,
            "locator": ev.locator,
            "text": ev.text[:500],
        }
        for ev in to_check
    ]
    prompt = f"""You are a strict fact-checker for an evidence-backed year-in-review answer.

For EACH individual (ANSWER, EVIDENCE CHUNK) pair below, independently decide whether that single chunk supports the answer.
Return one check per `evidence_id` copied verbatim:
- `supports`: The chunk directly backs a substantive part of the answer, exemplifies a monthly pattern stated in the answer, or is one of the conflicting records discussed.
- `partial`: The chunk is only vaguely or tangentially related and does not clearly substantiate the answer.
- `no`: The chunk does not support the answer, belongs to an unrelated month/topic, or contradicts it unintentionally.

ANSWER:
{claim}

EVIDENCE CHUNKS TO CHECK INDIVIDUALLY:
{json.dumps(chunks_payload, indent=2)}
"""
    verdicts_by_id: dict[str, SupportCheckResult] = {}
    batch_resp: BatchSupportCheckResponse = gemini_json(
        prompt,
        BatchSupportCheckResponse,
        temperature=0.0,
    )
    for item in batch_resp.checks:
        verdicts_by_id[item.evidence_id] = SupportCheckResult(
            verdict=item.verdict,
            reason=item.reason,
        )

    for ev in to_check:
        res = verdicts_by_id.get(ev.id) or SupportCheckResult(
            verdict="no",
            reason="Missing from verifier response.",
        )
        is_kept = res.verdict == "supports"
        if is_kept:
            kept_ids.append(ev.id)
        else:
            dropped_ids.append(ev.id)
        checks.append(
            {
                "evidence_id": ev.id,
                "verdict": res.verdict,
                "reason": res.reason,
                "kept": is_kept,
            }
        )

    return kept_ids, dropped_ids, checks


def _build_extractive_fallback(
    question: str,
    retrieved: list[Evidence],
    month_filters: list[str],
    metric_by_month: dict[str, MonthlyMetric],
    metric_lookup: dict[str, Any],
    gaps: list[Gap],
    relevant_insights: list[Insight],
    *,
    energy_focus: bool,
    fallback_reason: str,
) -> AskResponse:
    """Deterministic extractive fallback used when Gemini is unconfigured or fails."""
    lines: list[str] = []
    cited_ids: list[str] = []
    cited_metric_keys: list[str] = []
    checks: list[dict[str, Any]] = []

    target_months = month_filters or sorted(metric_by_month.keys())
    if energy_focus and not month_filters:
        # Highlight months with notable energy or calendar load signals
        energy_months = [
            mk
            for mk, row in sorted(metric_by_month.items())
            if row.journal_avg_energy is not None or row.late_evening_hours > 0 or row.weekend_work_hours > 0
        ]
        if energy_months:
            target_months = energy_months[:6]

    metric_summaries: list[str] = []
    for mk in target_months[:4]:
        row = metric_by_month.get(mk)
        if row is None:
            continue
        m = row.metrics_json or {}
        bits: list[str] = []
        if "meeting_hours" in m:
            bits.append(f"{m['meeting_hours']} meeting hrs")
            cited_metric_keys.append(f"{mk}.meeting_hours")
        if energy_focus or m.get("late_evening_hours", 0):
            if f"{mk}.late_evening_hours" in metric_lookup:
                bits.append(f"{m.get('late_evening_hours', 0)} late-evening hrs")
                cited_metric_keys.append(f"{mk}.late_evening_hours")
        if energy_focus and f"{mk}.weekend_work_hours" in metric_lookup:
            bits.append(f"{m.get('weekend_work_hours', 0)} weekend hrs")
            cited_metric_keys.append(f"{mk}.weekend_work_hours")
        if energy_focus and f"{mk}.longest_focus_block_hours" in metric_lookup:
            bits.append(f"{m.get('longest_focus_block_hours', 0)}h longest focus")
            cited_metric_keys.append(f"{mk}.longest_focus_block_hours")
        if f"{mk}.journal_avg_energy" in metric_lookup and m.get("journal_avg_energy") is not None:
            bits.append(f"avg energy {m['journal_avg_energy']}")
            cited_metric_keys.append(f"{mk}.journal_avg_energy")
        if bits:
            metric_summaries.append(f"{mk}: {', '.join(bits)}")

    if metric_summaries:
        lines.append("Recorded metrics — " + "; ".join(metric_summaries) + ".")

    if retrieved:
        top_hits = retrieved[:4]
        snippets = [
            f"[{ev.source_type} · {ev.timestamp.date().isoformat()}] {ev.text[:160].strip()}"
            for ev in top_hits
        ]
        lines.append("Closest matching records: " + " | ".join(snippets))
        for ev in top_hits:
            cited_ids.append(ev.id)
            checks.append(
                {
                    "evidence_id": ev.id,
                    "verdict": "supports",
                    "reason": "Matched deterministically via BM25 fallback (LLM verification unavailable).",
                    "kept": True,
                }
            )
    else:
        lines.append(f"No stored evidence matched \"{question.strip()}\".")

    cited_metric_keys = [k for k in dict.fromkeys(cited_metric_keys) if k in metric_lookup]
    ev_by_id = {ev.id: ev for ev in retrieved}
    supporting_types = {ev_by_id[eid].source_type for eid in cited_ids if eid in ev_by_id}
    answer_months = sorted(
        set(month_filters)
        | {ev_by_id[eid].timestamp.strftime("%Y-%m") for eid in cited_ids if eid in ev_by_id}
        | {k.split(".", 1)[0] for k in cited_metric_keys if "." in k}
    )

    strength, strength_reason, _overlaps, _gap_ids = compute_evidence_strength(
        cited_ids,
        supporting_types,
        answer_months,
        gaps,
    )

    caveats = detect_energy_and_gap_caveats(
        answer_months if month_filters or not energy_focus else sorted(set(answer_months) | set(metric_by_month.keys())),
        metric_by_month,
        gaps,
        energy_focus=energy_focus,
    )
    caveats.insert(0, f"LLM fallback used ({fallback_reason}). Answer is extractive from BM25 hits and stored metrics.")

    related_ids = [ins.id for ins in relevant_insights[:3]]
    return AskResponse(
        answer="\n\n".join(lines),
        cited_evidence_ids=cited_ids,
        cited_metric_keys=cited_metric_keys,
        strength=strength,  # type: ignore[arg-type]
        caveats=_dedupe_strings(caveats),
        strength_reason=strength_reason,
        verification_checks=checks,
        related_insight_ids=related_ids,
    )


def _format_evidence_packet(chunks: list[Evidence]) -> list[dict[str, Any]]:
    packet: list[dict[str, Any]] = []
    for ev in chunks[:MAX_CONTEXT_CHUNKS]:
        item: dict[str, Any] = {
            "id": ev.id,
            "source_type": ev.source_type,
            "date": ev.timestamp.strftime("%Y-%m-%d"),
            "month": ev.timestamp.strftime("%Y-%m"),
            "energy": ev.energy,
            "text": (ev.text or "")[:MAX_CHUNK_TEXT],
        }
        if ev.themes:
            item["themes"] = ev.themes
        packet.append(item)
    return packet


@router.post("/ask", response_model=AskResponse)
def ask_year(
    payload: AskRequest,
    session: Session = Depends(get_session),
) -> AskResponse:
    question = (payload.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question must not be empty.")

    dataset_id = payload.dataset_id or "default"

    evidences = list(
        session.exec(select(Evidence).where(Evidence.dataset_id == dataset_id)).all()
    )
    metric_rows = list(
        session.exec(
            select(MonthlyMetric)
            .where(MonthlyMetric.dataset_id == dataset_id)
            .order_by(MonthlyMetric.month)
        ).all()
    )
    gaps = list(
        session.exec(
            select(Gap).where(Gap.dataset_id == dataset_id).order_by(Gap.start)
        ).all()
    )
    insights = list(
        session.exec(select(Insight).where(Insight.dataset_id == dataset_id)).all()
    )
    overrides = list(
        session.exec(
            select(Override).where(
                Override.dataset_id == dataset_id,
                Override.active == True,  # noqa: E712
            )
        ).all()
    )

    if not evidences and not metric_rows:
        return AskResponse(
            answer="No data has been loaded for this dataset yet. Upload your files or load the demo dataset first.",
            strength="Thin",
            caveats=["Dataset is empty — no evidence or monthly metrics available."],
            strength_reason="Thin evidence: no records found in dataset.",
        )

    evidence_by_id = {ev.id: ev for ev in evidences}
    metric_by_month = {m.month: m for m in metric_rows}
    metric_lookup = build_metric_lookup(metric_rows)
    insight_by_id = {ins.id: ins for ins in insights}

    month_filters = parse_month_filters(question, list(metric_by_month.keys()))
    energy_focus = is_energy_question(question)

    retrieved = retrieve_evidence_bm25(
        question,
        evidences,
        month_filters,
        limit=MAX_CONTEXT_CHUNKS,
        energy_focus=energy_focus,
    )
    relevant_insights = _select_relevant_insights(question, insights, month_filters)

    # Metrics table: relevant months when filtered, otherwise all available months
    if month_filters:
        selected_metrics = [
            {"month": mk, "metrics": metric_by_month[mk].metrics_json}
            for mk in month_filters
            if mk in metric_by_month
        ]
        # Keep surrounding context if requested month isn't in DB
        if not selected_metrics:
            selected_metrics = [{"month": m.month, "metrics": m.metrics_json} for m in metric_rows]
    else:
        selected_metrics = [{"month": m.month, "metrics": m.metrics_json} for m in metric_rows]

    gaps_payload = [
        {
            "id": g.id,
            "source_type": g.source_type,
            "start": g.start.isoformat(),
            "end": g.end.isoformat(),
            "days": g.days,
            "months": g.months,
            "note": g.note,
        }
        for g in gaps
    ]
    insights_payload = [
        {
            "id": ins.id,
            "type": ins.type,
            "title": ins.title,
            "claim": ins.claim,
            "months": ins.months,
            "evidence_strength": ins.evidence_strength,
        }
        for ins in relevant_insights
    ]
    overrides_payload = [
        {
            "target_insight_id": ov.target_insight_id,
            "user_text": ov.user_text,
            "privacy_tier": ov.privacy_tier,
        }
        for ov in overrides
    ]
    evidence_packet = _format_evidence_packet(retrieved)

    energy_instructions = ""
    if energy_focus:
        energy_instructions = (
            "\n- Because this question involves energy/drain/stress/mood/burnout/overwhelm, combine BOTH "
            "subjective journal energy entries AND objective calendar load metrics "
            "(`meeting_hours`, `late_evening_hours`, `weekend_work_hours`, `longest_focus_block_hours`). "
            "Cite exact metric keys for those load figures and explicitly note if any month only has one signal."
        )

    prompt = f"""You are "Year-in-Review Analyst", answering a user's question about their year honestly and concisely.

STRICT GROUNDING RULES:
1. Cite ONLY exact `id` values from EVIDENCE CHUNKS below in `cited_evidence_ids`. Never invent an ID and never cite a `gap.id`.
2. Cite ONLY exact metric keys present in MONTHLY METRICS below in `cited_metric_keys` using format `YYYY-MM.<metric_name>` (e.g., `2026-03.meeting_hours`, `2026-08.late_evening_hours`, `2026-09.journal_avg_energy`). Quote NO numbers not present in MONTHLY METRICS or DETECTED GAPS.
3. Respect ACTIVE USER OVERRIDES — they represent user corrections or additional context about insights.
4. NEVER speculate about activity, mood, or events inside any DETECTED GAP period. Flag unrecorded gaps in `caveats`.
5. Populate `related_insight_ids` with exact `id` values from EXISTING INSIGHTS that relate to the answer (empty list if none).
6. Do NOT invent a confidence/strength label in the prose — strength is computed deterministically in code.{energy_instructions}

USER QUESTION:
{question}

PARSED MONTH FILTERS: {json.dumps(month_filters)}

MONTHLY METRICS:
{json.dumps(selected_metrics, indent=2)}

DETECTED UNRECORDED GAPS:
{json.dumps(gaps_payload, indent=2)}

EXISTING INSIGHTS:
{json.dumps(insights_payload, indent=2)}

ACTIVE USER OVERRIDES (must respect):
{json.dumps(overrides_payload, indent=2)}

EVIDENCE CHUNKS (cite exact `id` values verbatim):
{json.dumps(evidence_packet, indent=1)}
"""

    settings = get_settings()
    try:
        draft: _AskLLMDraft = gemini_json(prompt, _AskLLMDraft, temperature=0.1, settings=settings)
    except (GeminiNotConfiguredError, Exception) as exc:
        logger.warning("Ask LLM call failed; falling back to extractive answer: %s", exc)
        reason = "GEMINI_API_KEY not configured" if isinstance(exc, GeminiNotConfiguredError) else str(exc)[:140]
        return _build_extractive_fallback(
            question,
            retrieved,
            month_filters,
            metric_by_month,
            metric_lookup,
            gaps,
            relevant_insights,
            energy_focus=energy_focus,
            fallback_reason=reason,
        )

    # Filter cited metric keys strictly to real MonthlyMetric keys
    valid_metric_keys = [
        k.strip()
        for k in dict.fromkeys(draft.cited_metric_keys or [])
        if k and k.strip() in metric_lookup
    ]

    # Filter related_insight_ids strictly to real DB insights
    valid_related_insights = [
        iid.strip()
        for iid in dict.fromkeys(draft.related_insight_ids or [])
        if iid and iid.strip() in insight_by_id
    ]

    # Verify cited evidence IDs (existence + cached batch support check)
    raw_cited_ids = [cid.strip() for cid in (draft.cited_evidence_ids or []) if cid and cid.strip()]
    caveats = list(draft.caveats or [])
    try:
        kept_ids, dropped_ids, checks = _verify_citations_cached(
            draft.answer,
            raw_cited_ids,
            evidence_by_id,
        )
    except (GeminiNotConfiguredError, Exception) as exc:
        logger.warning("Ask citation verification failed; checking ID existence only: %s", exc)
        kept_ids = []
        dropped_ids = []
        checks = []
        for cid in dict.fromkeys(raw_cited_ids):
            if cid in evidence_by_id:
                kept_ids.append(cid)
                checks.append(
                    {
                        "evidence_id": cid,
                        "verdict": "supports",
                        "reason": "Existence verified (LLM support check unavailable).",
                        "kept": True,
                    }
                )
            else:
                dropped_ids.append(cid)
                checks.append(
                    {
                        "evidence_id": cid,
                        "verdict": "missing",
                        "reason": "Dropped: citation ID does not exist in stored evidence.",
                        "kept": False,
                    }
                )
        caveats.append("Citation support verifier was unavailable; verified citation ID existence only.")

    if dropped_ids:
        caveats.append(
            f"{len(dropped_ids)} cited evidence reference(s) were dropped during verification (missing or not directly supporting)."
        )

    supporting_types = {evidence_by_id[eid].source_type for eid in kept_ids if eid in evidence_by_id}
    referenced_months = sorted(
        set(month_filters)
        | {evidence_by_id[eid].timestamp.strftime("%Y-%m") for eid in kept_ids if eid in evidence_by_id}
        | {k.split(".", 1)[0] for k in valid_metric_keys if "." in k}
    )

    strength, strength_reason, _overlaps_gap, _gap_ids = compute_evidence_strength(
        kept_ids,
        supporting_types,
        referenced_months,
        gaps,
    )

    # For energy questions with no explicit month filter, also check all months covered in metrics for single-signal gaps
    caveat_months = referenced_months
    if energy_focus and not month_filters:
        caveat_months = sorted(set(referenced_months) | set(metric_by_month.keys()))

    auto_caveats = detect_energy_and_gap_caveats(
        caveat_months,
        metric_by_month,
        gaps,
        energy_focus=energy_focus,
    )
    all_caveats = _dedupe_strings(caveats + auto_caveats)

    return AskResponse(
        answer=(draft.answer or "").strip(),
        cited_evidence_ids=kept_ids,
        cited_metric_keys=valid_metric_keys,
        strength=strength,  # type: ignore[arg-type]
        caveats=all_caveats,
        strength_reason=strength_reason,
        verification_checks=checks,
        related_insight_ids=valid_related_insights,
    )
