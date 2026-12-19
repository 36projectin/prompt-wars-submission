"""Gemini integration using the official google-genai SDK.

- Stage 1: ONE batched call per month to label journal entries with energy (-2..+2) and themes.
- Stage 2a: Synthesis call with strict JSON response schema (Insight[]).
- Stage 2b: Per-(claim, cited evidence chunk) support check returning supports|partial|no.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from .config import BACKEND_DIR, Settings, get_settings
from .models import Evidence, Gap, MonthlyMetric
from .schemas import (
    BatchSupportCheckResponse,
    MonthlyJournalSignalsResponse,
    RawInsight,
    SupportCheckResult,
    SynthesisResponse,
)

logger = logging.getLogger(__name__)

# Simple pacing lock so free-tier RPM limits (e.g. 15 req/min) aren't tripped
_RATE_LOCK = threading.Lock()
_CACHE_LOCK = threading.Lock()
_LAST_CALL_TS = 0.0
_MIN_CALL_INTERVAL_SEC = 0.5  # 429s are handled by retry/backoff in _generate_structured

# Read-only bundled cache (committed to repo) + writable overlay cache (/tmp on Vercel)
LLM_CACHE_PATH = BACKEND_DIR / "llm_cache.json"
TMP_LLM_CACHE_PATH = Path(tempfile.gettempdir()) / "year_in_review_llm_cache.json"

T = TypeVar("T", bound=BaseModel)


def _read_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.warning("Failed to read LLM cache %s: %s", path, exc)
        return {}


def _read_cache() -> dict[str, Any]:
    """Read merged cache: bundled read-only file first, /tmp overlay overrides."""
    merged = _read_json_file(LLM_CACHE_PATH)
    tmp_data = _read_json_file(TMP_LLM_CACHE_PATH)
    if tmp_data:
        merged.update(tmp_data)
    return merged


def _write_cache_entry(cache_key: str, entry: dict[str, Any]) -> None:
    """Persist new cache entry to bundled file locally, or /tmp on read-only serverless FS."""
    on_serverless = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
    target = TMP_LLM_CACHE_PATH if on_serverless else LLM_CACHE_PATH
    try:
        current = _read_json_file(target)
        current[cache_key] = entry
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(target)
    except OSError:
        # Read-only filesystem fallback (e.g. bundled dir on Vercel)
        if target != TMP_LLM_CACHE_PATH:
            try:
                current = _read_json_file(TMP_LLM_CACHE_PATH)
                current[cache_key] = entry
                tmp = TMP_LLM_CACHE_PATH.with_suffix(".tmp")
                tmp.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
                tmp.replace(TMP_LLM_CACHE_PATH)
            except Exception as exc:
                logger.warning("Failed to write /tmp LLM cache %s: %s", TMP_LLM_CACHE_PATH, exc)
    except Exception as exc:
        logger.warning("Failed to write LLM cache %s: %s", target, exc)


def _lookup_cache(model: str, schema: type[T], prompt: str) -> tuple[str, T | None]:
    key_raw = f"{model}|{schema.__name__}|{prompt}"
    cache_key = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()
    with _CACHE_LOCK:
        cache = _read_cache()
        hit = cache.get(cache_key)
    if hit is not None:
        try:
            payload = hit["value"] if isinstance(hit, dict) and "value" in hit else hit
            return cache_key, schema.model_validate(payload)
        except Exception as exc:
            logger.warning("Stale/invalid cache entry %s: %s", cache_key[:12], exc)
    return cache_key, None


def gemini_json(
    prompt: str,
    schema: type[T],
    *,
    temperature: float = 0.1,
    model: str | None = None,
    settings: Settings | None = None,
    use_cache: bool = True,
    max_retries: int = 4,
) -> T:
    """Call Gemini for strict structured JSON output with retries/backoff and disk caching.

    Reads from committed `backend/llm_cache.json` (read-only on Vercel) and `/tmp` overlay.
    Repeat demo runs return instantly from cache even without `GEMINI_API_KEY`.
    """
    cfg = settings or get_settings()
    chosen_model = model or cfg.gemini_model
    cache_key = ""

    if use_cache:
        cache_key, cached = _lookup_cache(chosen_model, schema, prompt)
        if cached is not None:
            return cached
    else:
        key_raw = f"{chosen_model}|{schema.__name__}|{prompt}"
        cache_key = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()

    client = _make_client(cfg)
    result = _generate_structured(
        client,
        chosen_model,
        prompt,
        schema,
        temperature=temperature,
        max_retries=max_retries,
    )
    if not isinstance(result, schema):
        result = schema.model_validate(result)

    if use_cache:
        with _CACHE_LOCK:
            _write_cache_entry(
                cache_key,
                {
                    "schema": schema.__name__,
                    "model": chosen_model,
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "value": result.model_dump(mode="json"),
                },
            )

    return result


class GeminiNotConfiguredError(RuntimeError):
    """Raised when GEMINI_API_KEY is missing or still set to the placeholder value."""


def _pace_call() -> None:
    global _LAST_CALL_TS
    with _RATE_LOCK:
        now = time.monotonic()
        wait = _MIN_CALL_INTERVAL_SEC - (now - _LAST_CALL_TS)
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL_TS = time.monotonic()


def _parse_retry_delay(err_text: str) -> float | None:
    m = re.search(r"retry in\s+([0-9]+(?:\.[0-9]+)?)s", err_text, re.IGNORECASE)
    if m:
        return min(65.0, float(m.group(1)) + 1.0)
    m2 = re.search(r"retryDelay['\"]?\s*[:=]\s*['\"]?([0-9]+)s", err_text, re.IGNORECASE)
    if m2:
        return min(65.0, float(m2.group(1)) + 1.0)
    return None


def _make_client(settings: Settings) -> genai.Client:
    if not settings.gemini_configured:
        raise GeminiNotConfiguredError(
            "GEMINI_API_KEY is not configured. Add a valid key to .env to run Gemini journal labeling, synthesis, and verification."
        )
    return genai.Client(api_key=settings.gemini_api_key)


def _generate_structured(
    client: genai.Client,
    model: str,
    prompt: str,
    schema_cls: type,
    temperature: float = 0.1,
    max_retries: int = 4,
) -> Any:
    last_err: Exception | None = None
    for attempt in range(max_retries):
        try:
            _pace_call()
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=schema_cls,
                    temperature=temperature,
                ),
            )
            parsed = getattr(response, "parsed", None)
            if parsed is not None:
                return parsed
            text = (response.text or "").strip()
            return schema_cls.model_validate_json(text)
        except Exception as exc:
            last_err = exc
            if attempt < max_retries - 1:
                parsed_delay = _parse_retry_delay(str(exc))
                sleep_s = parsed_delay if parsed_delay is not None else 2.5 * (2 ** attempt)
                logger.warning("Gemini call failed (attempt %d/%d): %s; retrying in %.1fs", attempt + 1, max_retries, exc, sleep_s)
                time.sleep(sleep_s)
            else:
                logger.error("Gemini call failed permanently: %s", exc)
    raise RuntimeError(f"Gemini request failed after {max_retries} attempts: {last_err}")


def label_journal_entries_by_month(
    settings: Settings,
    journal_entries: list[Evidence],
) -> dict[str, dict[str, Any]]:
    """Run ONE batched Gemini call per month to label each journal entry with energy (-2..+2) and themes.

    Returns mapping: {evidence_id: {"energy": int, "themes": list[str]}}.
    Never computes monthly averages—those are computed deterministically in code.
    """
    if not journal_entries:
        return {}

    by_month: dict[str, list[Evidence]] = defaultdict(list)
    for ev in journal_entries:
        mk = ev.timestamp.strftime("%Y-%m")
        by_month[mk].append(ev)

    all_labels: dict[str, dict[str, Any]] = {}
    for month in sorted(by_month.keys()):
        entries = sorted(by_month[month], key=lambda x: (x.timestamp, x.id))
        valid_ids = {e.id for e in entries}
        payload = [
            {
                "evidence_id": e.id,
                "date": e.timestamp.date().isoformat(),
                "text": e.text,
            }
            for e in entries
        ]
        prompt = f"""You are labeling personal journal entries from {month} for an honest year-in-review analyst.

For EACH entry below, assign:
- `energy`: an integer from -2 (exhausted, depleted, burned out, depressed) to +2 (energized, joyful, sharp, thriving). Use 0 for neutral/mixed.
- `themes`: 1 to 4 concise lowercase theme tags (1-3 words each), e.g. ["release push", "fatigue", "calm claim", "mentoring", "travel recovery"].

Do NOT compute any monthly average or aggregate. Label every single entry individually and copy `evidence_id` verbatim.

Entries for {month}:
{json.dumps(payload, indent=2)}
"""
        resp: MonthlyJournalSignalsResponse = gemini_json(
            prompt,
            MonthlyJournalSignalsResponse,
            temperature=0.1,
            settings=settings,
        )
        for sig in resp.signals:
            if sig.evidence_id not in valid_ids:
                continue
            clamped_energy = max(-2, min(2, int(sig.energy)))
            cleaned_themes = [str(t).strip().lower()[:32] for t in (sig.themes or []) if str(t).strip()][:4]
            all_labels[sig.evidence_id] = {
                "energy": clamped_energy,
                "themes": cleaned_themes,
            }

    return all_labels


def _select_evidence_for_synthesis(evidences: list[Evidence]) -> list[dict[str, Any]]:
    """Build a compact, representative, ID-bearing evidence packet for Gemini synthesis.

    Includes ALL journal, retro, project, and note entries, ALL high-value expenses (plus
    top items per month), and representative calendar events per month (prioritizing
    late-evening, weekend, war-room, migration, and recurring meetings so claims can cite real IDs).
    """
    packet: list[dict[str, Any]] = []
    by_type: dict[str, list[Evidence]] = defaultdict(list)
    for ev in evidences:
        by_type[ev.source_type].append(ev)

    # All journals, retros, projects, notes
    for stype in ("journal", "retro", "project", "note"):
        for ev in sorted(by_type[stype], key=lambda x: x.timestamp):
            item: dict[str, Any] = {
                "id": ev.id,
                "source_type": ev.source_type,
                "date": ev.timestamp.date().isoformat(),
                "month": ev.timestamp.strftime("%Y-%m"),
                "text": ev.text[:500],
            }
            if ev.source_type == "journal":
                item["energy"] = ev.energy
                item["themes"] = ev.themes or []
            packet.append(item)

    # Expenses: include top items per month + any item >= $250 so spikes are fully citable
    exp_by_month: dict[str, list[Evidence]] = defaultdict(list)
    for ev in by_type["expense"]:
        exp_by_month[ev.timestamp.strftime("%Y-%m")].append(ev)
    chosen_exp_ids: set[str] = set()
    for mk in sorted(exp_by_month.keys()):
        sorted_exps = sorted(
            exp_by_month[mk],
            key=lambda e: float((e.structured or {}).get("amount", 0.0)),
            reverse=True,
        )
        for ev in sorted_exps[:8]:
            amt = float((ev.structured or {}).get("amount", 0.0))
            if amt >= 250 or len([x for x in sorted_exps[:3] if x.id == ev.id]) > 0:
                if ev.id not in chosen_exp_ids:
                    chosen_exp_ids.add(ev.id)
                    packet.append({
                        "id": ev.id,
                        "source_type": "expense",
                        "date": ev.timestamp.date().isoformat(),
                        "month": mk,
                        "text": ev.text,
                    })

    # Calendar: prioritize late-evening (>=20:00), weekend, war room/release/migration, plus spread samples
    cal_by_month: dict[str, list[Evidence]] = defaultdict(list)
    for ev in by_type["calendar"]:
        cal_by_month[ev.timestamp.strftime("%Y-%m")].append(ev)

    for mk in sorted(cal_by_month.keys()):
        items = sorted(cal_by_month[mk], key=lambda x: x.timestamp)
        selected: list[Evidence] = []
        seen_ids: set[str] = set()

        def add_ev(e: Evidence, limit: int) -> None:
            if e.id not in seen_ids and len(selected) < limit:
                seen_ids.add(e.id)
                selected.append(e)

        # 1. Late evening events (after 20:00)
        for e in items:
            if e.timestamp.hour >= 20:
                add_ev(e, 24)
        # 2. Weekend events
        for e in items:
            if e.timestamp.weekday() >= 5:
                add_ev(e, 24)
        # 3. High-signal release/migration/war-room/incident titles (deduplicate repeated titles lightly)
        seen_titles: dict[str, int] = defaultdict(int)
        for e in items:
            summary = str((e.structured or {}).get("summary", "")).lower()
            if any(k in summary for k in ("war room", "release", "migration", "cutover", "hypercare", "incident", "bug bash", "blocker", "go/no-go")):
                if seen_titles[summary] < 2:
                    seen_titles[summary] += 1
                    add_ev(e, 26)
        # 4. General evenly spaced daytime samples so every month (esp. March & June) is citable
        cap = 26 if len(items) > 150 else 10
        if items:
            step = max(1, len(items) // 8)
            for e in items[::step]:
                add_ev(e, cap)

        for e in selected:
            packet.append({
                "id": e.id,
                "source_type": "calendar",
                "date": e.timestamp.strftime("%Y-%m-%d %H:%M"),
                "month": mk,
                "text": e.text[:240],
            })

    return packet


def synthesize_insights(
    settings: Settings,
    monthly_metrics: list[MonthlyMetric],
    summary: dict[str, Any],
    gaps: list[Gap],
    evidences: list[Evidence],
) -> list[RawInsight]:
    """Generate structured evidence-backed insights via Gemini (cached)."""
    metrics_table = [
        {
            "month": m.month,
            "metrics": m.metrics_json,
        }
        for m in monthly_metrics
    ]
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
    evidence_packet = _select_evidence_for_synthesis(evidences)

    prompt = f"""You are "Year-in-Review Analyst", an exceptionally honest analyst synthesizing a person's year of records into evidence-backed insights.

STRICT RULES (violating any rule invalidates the review):
1. EVERY claim MUST cite exact `evidence_id` strings copied verbatim from the EVIDENCE ITEMS list below. Never invent an ID, and NEVER cite a `gap.id` from the GAPS list (only cite items from EVIDENCE ITEMS!).
2. Quote NO numbers that are NOT literally present in the METRICS TABLE, YEARLY SUMMARY, or GAPS list below (do not invent percentages, counts, or estimates). Whenever you cite a numeric metric, also list its exact key in `cited_metric_keys` using format `YYYY-MM.<metric_name>` (e.g. `2026-08.meeting_hours`, `2026-03.meeting_count`, `2026-10.spend_total`, `2026-09.journal_avg_energy`, `2026-08.late_evening_hours`, `2026-08.weekend_work_hours`, `2026-03.longest_focus_block_hours`).
3. Produce `"conflict"` insights whenever sources DISAGREE — especially when a subjective journal or retro perception contradicts objective calendar/expense/project records (for example, a journal calling a heavily meeting-packed month "calm" or "light" while the calendar shows war rooms, heavy meeting hours, or compressed focus blocks). For conflict insights, cite BOTH the subjective `journal` items AND the objective `calendar` (or `expense`/`project`) items!
4. NEVER invent, speculate about, or extrapolate activity, feelings, or events inside any GAP period listed in GAPS. Treat gaps strictly as unrecorded periods. Include a `"blind_spot"` insight acknowledging each major unrecorded period.
5. Aim for 8 to 12 distinct insights spanning: `pattern`, `turning_point`, `blind_spot`, and `conflict`. Where evidence genuinely supports a claim across multiple sources, cite 5–8 distinct supporting evidence IDs from at least 2 source types (e.g., `journal` + `calendar`, `expense` + `journal`, `project` + `calendar`).
6. Write calmly, plainly, and honestly. No hype, no therapy-speak.

YEARLY SUMMARY (exact numbers):
{json.dumps(summary, indent=2)}

MONTHLY METRICS TABLE (exact numbers — cite these keys verbatim):
{json.dumps(metrics_table, indent=2)}

DETECTED UNRECORDED GAPS (do NOT invent activity inside these spans):
{json.dumps(gaps_payload, indent=2)}

EVIDENCE ITEMS (cite exact `id` values verbatim):
{json.dumps(evidence_packet, indent=1)}
"""
    resp: SynthesisResponse = gemini_json(
        prompt,
        SynthesisResponse,
        temperature=0.2,
        settings=settings,
    )
    return resp.insights


def verify_single_citation(
    client: genai.Client,
    model: str,
    claim: str,
    evidence: Evidence,
) -> SupportCheckResult:
    """Run a Gemini support check for a single (claim, cited evidence chunk) pair."""
    prompt = f"""You are a strict fact-checker for an evidence-backed year-in-review report.

Decide whether the single EVIDENCE CHUNK below directly supports the CLAIM.
Return strictly one verdict:
- `supports`: The evidence chunk directly backs a substantive part of the claim (or is one of the directly conflicting records cited by a conflict claim).
- `partial`: The evidence chunk is only loosely related or tangential and does not clearly substantiate the claim.
- `no`: The evidence chunk does not support the claim, contradicts it unintentionally, or belongs to an unrelated period/topic.

CLAIM:
{claim}

EVIDENCE CHUNK:
- Source type: {evidence.source_type}
- Timestamp: {evidence.timestamp.isoformat()}
- File / Locator: {evidence.source_file} ({evidence.locator})
- Text: {evidence.text}
"""
    return _generate_structured(
        client,
        model,
        prompt,
        SupportCheckResult,
        temperature=0.0,
    )


def verify_insight_citations(
    settings: Settings,
    claim: str,
    candidate_ids: list[str],
    evidence_by_id: dict[str, Evidence],
) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    """Stage 2 verification for a single insight.

    (a) Drop any citation id that doesn't exist in `evidence_by_id`.
    (b) Evaluate every (claim, cited evidence chunk) pair individually returning supports|partial|no.
        Batched inside one structured request per insight to stay well within API RPM quotas while
        still grading every (claim, chunk) pair independently.
        Keep ONLY citations with verdict == 'supports'.

    Returns: (kept_ids, dropped_ids, verification_checks)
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
            checks.append({
                "evidence_id": cid,
                "verdict": "missing",
                "reason": "Dropped: citation ID does not exist in stored evidence.",
                "kept": False,
            })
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
            "text": ev.text,
        }
        for ev in to_check
    ]
    prompt = f"""You are a strict fact-checker for an evidence-backed year-in-review report.

For EACH individual (CLAIM, EVIDENCE CHUNK) pair below, independently decide whether that single chunk supports the claim.
Return one check per `evidence_id` copied verbatim:
- `supports`: The chunk directly backs a substantive part of the claim, directly exemplifies a monthly pattern stated in the claim (e.g., an August after-8pm calendar meeting backing an August late-night workload claim, or a Lisbon travel expense backing the travel part of a travel-and-desk recovery claim), OR is one of the directly conflicting records cited by a conflict claim.
- `partial`: The chunk is only vaguely or tangentially related and does not directly substantiate a concrete part of the claim.
- `no`: The chunk does not support the claim, belongs to an unrelated month/topic, or contradicts the claim unintentionally.

CLAIM:
{claim}

EVIDENCE CHUNKS TO CHECK INDIVIDUALLY:
{json.dumps(chunks_payload, indent=2)}
"""
    verdicts_by_id: dict[str, SupportCheckResult] = {}
    try:
        batch_resp: BatchSupportCheckResponse = gemini_json(
            prompt,
            BatchSupportCheckResponse,
            temperature=0.0,
            settings=settings,
        )
        for item in batch_resp.checks:
            verdicts_by_id[item.evidence_id] = SupportCheckResult(verdict=item.verdict, reason=item.reason)
    except Exception as exc:
        logger.error("Batch verification failed for claim: %s", exc)
        for ev in to_check:
            verdicts_by_id[ev.id] = SupportCheckResult(verdict="no", reason=f"Verification error: {exc}")

    # Preserve original citation order
    for ev in to_check:
        res = verdicts_by_id.get(ev.id) or SupportCheckResult(verdict="no", reason="Missing from verifier response.")
        is_kept = res.verdict == "supports"
        if is_kept:
            kept_ids.append(ev.id)
        else:
            dropped_ids.append(ev.id)
        checks.append({
            "evidence_id": ev.id,
            "verdict": res.verdict,
            "reason": res.reason,
            "kept": is_kept,
        })

    return kept_ids, dropped_ids, checks
