"""Focused tests for the Ask-your-year router."""

from __future__ import annotations

from datetime import date, datetime
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.contracts import Override
from app.db import get_session
from app.llm import GeminiNotConfiguredError
from app.main import app
from app.models import Evidence, Gap, Insight, MonthlyMetric
from app.routers.ask import (
    _AskLLMDraft,
    detect_energy_and_gap_caveats,
    is_energy_question,
    parse_month_filters,
    retrieve_evidence_bm25,
)
from app.schemas import BatchSupportCheckItem, BatchSupportCheckResponse


def _make_evidence(
    ev_id: str,
    source_type: str,
    ts: datetime,
    text: str,
    *,
    locator: str = "row 1",
    energy: int | None = None,
    themes: list[str] | None = None,
) -> Evidence:
    return Evidence(
        id=ev_id,
        dataset_id="default",
        source_file=f"{source_type}.csv",
        source_type=source_type,
        timestamp=ts,
        locator=locator,
        text=text,
        structured={},
        privacy_tier="team",
        energy=energy,
        themes=themes,
    )


def _make_metric(
    month: str,
    *,
    meeting_count: int = 0,
    meeting_hours: float = 0.0,
    late_evening_hours: float = 0.0,
    weekend_work_hours: float = 0.0,
    longest_focus_block_hours: float = 0.0,
    journal_entry_count: int = 0,
    journal_avg_energy: float | None = None,
) -> MonthlyMetric:
    metrics_json = {
        "meeting_count": meeting_count,
        "meeting_hours": meeting_hours,
        "late_evening_hours": late_evening_hours,
        "weekend_work_hours": weekend_work_hours,
        "longest_focus_block_hours": longest_focus_block_hours,
        "journal_entry_count": journal_entry_count,
        "journal_avg_energy": journal_avg_energy,
    }
    return MonthlyMetric(
        id=f"default:{month}",
        dataset_id="default",
        month=month,
        meeting_count=meeting_count,
        meeting_hours=meeting_hours,
        late_evening_hours=late_evening_hours,
        weekend_work_hours=weekend_work_hours,
        longest_focus_block_hours=longest_focus_block_hours,
        journal_entry_count=journal_entry_count,
        journal_avg_energy=journal_avg_energy,
        metrics_json=metrics_json,
    )


def test_parse_month_filters() -> None:
    avail = [f"2026-{m:02d}" for m in range(1, 13)]

    assert parse_month_filters("Why did March feel calm?", avail) == ["2026-03"]
    assert parse_month_filters("Compare mar and aug 2026-10", avail) == [
        "2026-03",
        "2026-08",
        "2026-10",
    ]
    assert parse_month_filters("How was Q1?", avail) == [
        "2026-01",
        "2026-02",
        "2026-03",
    ]
    # Lowercase modal "may" should not falsely trigger a May filter
    assert parse_month_filters("What may drain my energy?", avail) == []
    # Explicit "in May" / capitalized "May" should filter to May
    assert parse_month_filters("What happened in May?", avail) == ["2026-05"]


def test_bm25_retrieval_and_energy_caveats() -> None:
    evidences = [
        _make_evidence(
            "ev-mar-j1",
            "journal",
            datetime(2026, 3, 10, 9, 0),
            "Surprisingly calm week despite launch prep",
            energy=1,
            themes=["calm", "launch"],
        ),
        _make_evidence(
            "ev-mar-c1",
            "calendar",
            datetime(2026, 3, 11, 20, 30),
            "Late night release war room",
        ),
        _make_evidence(
            "ev-aug-j1",
            "journal",
            datetime(2026, 8, 12, 21, 0),
            "Exhausted and drained after back-to-back migration calls",
            energy=-2,
            themes=["burnout", "fatigue"],
        ),
        _make_evidence(
            "ev-nov-c1",
            "calendar",
            datetime(2026, 11, 3, 10, 0),
            "Quarterly planning sync",
        ),
    ]

    assert is_energy_question("What drained my energy most this year?") is True
    assert is_energy_question("How much did I spend on travel?") is False

    # Filtered to March prioritizes March entries first
    mar_hits = retrieve_evidence_bm25(
        "Why did March feel calm?",
        evidences,
        ["2026-03"],
        limit=2,
    )
    assert {e.id for e in mar_hits} == {"ev-mar-j1", "ev-mar-c1"}

    # Sparse month (June has 0 rows) pads with global BM25 hits
    jun_hits = retrieve_evidence_bm25(
        "migration burnout",
        evidences,
        ["2026-06"],
        limit=4,
    )
    assert len(jun_hits) == 4
    assert jun_hits[0].id == "ev-aug-j1"

    # Single-signal & gap caveats
    metrics = {
        "2026-06": _make_metric("2026-06", meeting_count=12, meeting_hours=18.5, journal_entry_count=0, journal_avg_energy=None),
        "2026-07": _make_metric("2026-07", meeting_count=0, meeting_hours=0.0, journal_entry_count=5, journal_avg_energy=1.2),
    }
    gaps = [
        Gap(
            id="gap-jun-journal",
            dataset_id="default",
            start=date(2026, 6, 1),
            end=date(2026, 6, 30),
            days=30,
            source_type="journal",
            months=["2026-06"],
            touched_months=["2026-06"],
            note="No journal entries recorded for 30 consecutive days (2026-06-01 to 2026-06-30).",
        )
    ]

    caveats = detect_energy_and_gap_caveats(
        ["2026-06", "2026-07"],
        metrics,
        gaps,
        energy_focus=True,
    )
    joined = "\n".join(caveats).lower()
    assert "unrecorded gap overlaps 2026-06" in joined
    assert "2026-06 has calendar load data" in joined
    assert "no journal energy entries" in joined
    assert "2026-07 has journal energy data" in joined
    assert "no calendar load records" in joined


def test_ask_endpoint_drops_hallucinated_ids_and_computes_strength() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        session.add_all(
            [
                _make_evidence("ev-mar-j1", "journal", datetime(2026, 3, 5, 9, 0), "March felt calm and steady.", energy=1),
                _make_evidence("ev-mar-j2", "journal", datetime(2026, 3, 18, 9, 0), "Surprisingly peaceful sprint.", energy=1),
                _make_evidence("ev-mar-c1", "calendar", datetime(2026, 3, 6, 20, 30), "Release war room meeting"),
                _make_evidence("ev-mar-c2", "calendar", datetime(2026, 3, 14, 10, 0), "Saturday cutover triage"),
                _make_evidence("ev-oct-x1", "expense", datetime(2026, 10, 1, 12, 0), "Flight ticket $800"),
                _make_metric(
                    "2026-03",
                    meeting_count=42,
                    meeting_hours=58.0,
                    late_evening_hours=7.5,
                    weekend_work_hours=4.0,
                    longest_focus_block_hours=1.5,
                    journal_entry_count=2,
                    journal_avg_energy=1.0,
                ),
                _make_metric(
                    "2026-06",
                    meeting_count=10,
                    meeting_hours=14.0,
                    journal_entry_count=0,
                    journal_avg_energy=None,
                ),
                Gap(
                    id="gap-jun",
                    dataset_id="default",
                    start=date(2026, 6, 1),
                    end=date(2026, 6, 30),
                    days=30,
                    source_type="journal",
                    months=["2026-06"],
                    touched_months=["2026-06"],
                    note="No journal entries recorded for 30 consecutive days.",
                ),
                Insight(
                    id="ins-mar-conflict",
                    dataset_id="default",
                    type="conflict",
                    title="March felt calm despite heavy meetings",
                    claim="Journal describes calm while calendar shows heavy load.",
                    months=["2026-03"],
                    cited_evidence_ids=["ev-mar-j1", "ev-mar-c1"],
                    evidence_strength="Mixed",
                ),
                Override(
                    id="ov-1",
                    dataset_id="default",
                    target_insight_id="ins-mar-conflict",
                    user_text="I had a partner shielding ad-hoc requests in March.",
                    privacy_tier="private",
                    active=True,
                ),
            ]
        )
        session.commit()

    def _override_get_session():
        with Session(engine) as session:
            yield session

    seen_prompts: list[str] = []

    def _fake_gemini_json(prompt: str, schema, **_kwargs):
        seen_prompts.append(prompt)
        if schema is _AskLLMDraft:
            if "June" in prompt:
                return _AskLLMDraft(
                    answer="June has calendar meetings recorded, but journal entries are missing.",
                    cited_evidence_ids=[],
                    cited_metric_keys=["2026-06.meeting_hours"],
                    caveats=[],
                    related_insight_ids=[],
                )
            return _AskLLMDraft(
                answer="March felt calm in your journal despite heavy calendar load and late-evening war rooms.",
                cited_evidence_ids=[
                    "ev-mar-j1",
                    "ev-mar-j2",
                    "ev-mar-c1",
                    "ev-mar-c2",
                    "ev-oct-x1",       # real ID but verifier marks 'no'
                    "ev-hallucinated", # does not exist in DB
                ],
                cited_metric_keys=[
                    "2026-03.meeting_hours",
                    "2026-03.fake_metric",  # not in DB lookup
                ],
                caveats=[],
                related_insight_ids=["ins-mar-conflict", "ins-missing"],
            )
        if schema is BatchSupportCheckResponse:
            return BatchSupportCheckResponse(
                checks=[
                    BatchSupportCheckItem(evidence_id="ev-mar-j1", verdict="supports", reason="Mentions calm March."),
                    BatchSupportCheckItem(evidence_id="ev-mar-j2", verdict="supports", reason="Mentions peaceful sprint."),
                    BatchSupportCheckItem(evidence_id="ev-mar-c1", verdict="supports", reason="Shows late war room."),
                    BatchSupportCheckItem(evidence_id="ev-mar-c2", verdict="supports", reason="Shows weekend triage."),
                    BatchSupportCheckItem(evidence_id="ev-oct-x1", verdict="no", reason="Unrelated October flight."),
                ]
            )
        raise AssertionError(f"Unexpected schema: {schema}")

    app.dependency_overrides[get_session] = _override_get_session
    try:
        client = TestClient(app)
        with patch("app.routers.ask.gemini_json", side_effect=_fake_gemini_json):
            res = client.post(
                "/api/ask",
                json={"question": "Why did March feel calm when it was so busy?"},
            )
            assert res.status_code == 200
            body = res.json()

            # Hallucinated & unsupported IDs dropped; 4 supported across 2 types -> Strong
            assert body["cited_evidence_ids"] == ["ev-mar-j1", "ev-mar-j2", "ev-mar-c1", "ev-mar-c2"]
            assert body["strength"] == "Strong"
            assert "4 verified supporting items across 2 distinct source types" in body["strength_reason"]
            assert body["cited_metric_keys"] == ["2026-03.meeting_hours"]
            assert body["related_insight_ids"] == ["ins-mar-conflict"]
            assert any("dropped" in c.lower() for c in body["caveats"])
            # Active override was included in synthesis prompt
            assert "partner shielding ad-hoc requests" in seen_prompts[0]

            # Gap month (June) deterministically evaluates to Thin with gap caveat
            jun_res = client.post("/api/ask", json={"question": "What happened in June?"})
            assert jun_res.status_code == 200
            jun_body = jun_res.json()
            assert jun_body["strength"] == "Thin"
            assert any("unrecorded gap" in c.lower() for c in jun_body["caveats"])

        # Fallback when Gemini is unconfigured returns 200 with deterministic extractive answer
        with patch(
            "app.routers.ask.gemini_json",
            side_effect=GeminiNotConfiguredError("No key"),
        ):
            fb = client.post("/api/ask", json={"question": "What drained my energy in March?"})
            assert fb.status_code == 200
            fb_body = fb.json()
            assert fb_body["cited_evidence_ids"]
            assert any("fallback" in c.lower() for c in fb_body["caveats"])
    finally:
        app.dependency_overrides.clear()
