"""Tests for shareable story generation, pre-prompt tier filtering, and leakage blocking."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.contracts import Story, StoryChapter, StoryDraftLLM
from app.db import get_session
from app.main import app
from app.models import Evidence, Insight, MonthlyMetric
from app.privacy import populate_metric_sources


def _make_test_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    def _override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = _override_session
    client = TestClient(app)
    return client, engine


def _seed_data(engine) -> None:
    with Session(engine) as session:
        ev_pub_cal = Evidence(
            id="ev-pub-1",
            dataset_id="default",
            source_file="calendar.ics",
            source_type="calendar",
            timestamp=datetime(2026, 3, 12, 10, 0),
            locator="event 1",
            text="Public quarterly planning workshop with crisp goals.",
            structured={},
            privacy_tier="public",
        )
        ev_pub_proj = Evidence(
            id="ev-pub-2",
            dataset_id="default",
            source_file="projects.csv",
            source_type="project",
            timestamp=datetime(2026, 6, 4, 9, 0),
            locator="row 2",
            text="Launched open documentation handbook for new contributors.",
            structured={},
            privacy_tier="public",
        )
        ev_team = Evidence(
            id="ev-team-1",
            dataset_id="default",
            source_file="retro.md",
            source_type="retro",
            timestamp=datetime(2026, 7, 18, 15, 0),
            locator="line 10",
            text="INTERNAL_TEAM_SECRET sprint handoff delayed two weeks.",
            structured={},
            privacy_tier="team",
        )
        ev_priv = Evidence(
            id="ev-priv-1",
            dataset_id="default",
            source_file="private_journal.md",
            source_type="journal",
            timestamp=datetime(2026, 10, 22, 21, 30),
            locator="line 42",
            text=(
                "PRIVATE_TOP_SECRET felt deeply anxious after unexpected medical bill of $1,450 "
                "and called alex.secret@example.com at +1 415-555-0199 late at night."
            ),
            structured={"amount": 1450},
            privacy_tier="private",
        )
        session.add_all([ev_pub_cal, ev_pub_proj, ev_team, ev_priv])

        mm_oct = MonthlyMetric(
            id="default:2026-10",
            dataset_id="default",
            month="2026-10",
            spend_total=1450.0,
            metrics_json={"spend_total": 1450.0},
        )
        mm_mar = MonthlyMetric(
            id="default:2026-03",
            dataset_id="default",
            month="2026-03",
            meeting_count=1,
            metrics_json={"meeting_count": 1},
        )
        session.add_all([mm_mar, mm_oct])

        ins_pub = Insight(
            id="ins-pub",
            dataset_id="default",
            type="pattern",
            title="Clear Spring Planning",
            claim="Spring planning stayed focused and energized contributors.",
            months=["2026-03"],
            cited_evidence_ids=["ev-pub-1"],
            cited_metric_keys=["2026-03.meeting_count"],
            evidence_strength="Mixed",
            privacy_tier="public",
        )
        ins_team = Insight(
            id="ins-team",
            dataset_id="default",
            type="conflict",
            title="Team Handoff Tension",
            claim="INTERNAL_TEAM_SECRET sprint handoff slowed Q3 velocity.",
            months=["2026-07"],
            cited_evidence_ids=["ev-team-1"],
            cited_metric_keys=[],
            evidence_strength="Thin",
            privacy_tier="team",
        )
        ins_priv = Insight(
            id="ins-priv",
            dataset_id="default",
            type="turning_point",
            title="Private Health Expense",
            claim="PRIVATE_TOP_SECRET medical expense of $1,450 disrupted October.",
            months=["2026-10"],
            cited_evidence_ids=["ev-priv-1"],
            cited_metric_keys=["2026-10.spend_total"],
            evidence_strength="Thin",
            privacy_tier="private",
        )
        session.add_all([ins_pub, ins_team, ins_priv])
        session.commit()
        populate_metric_sources(session, "default", [ev_pub_cal, ev_pub_proj, ev_team, ev_priv])


def test_create_story_filters_before_prompt_and_saves():
    client, engine = _make_test_client()
    try:
        _seed_data(engine)
        captured_prompts: list[str] = []

        def fake_gemini(prompt, schema, **_kwargs):
            captured_prompts.append(prompt)
            assert schema is StoryDraftLLM
            return StoryDraftLLM(
                title="A Focused Year",
                chapters=[
                    StoryChapter(
                        season="Spring",
                        title="Steady Momentum",
                        narrative="Quarterly planning brought clarity and steady energy across milestones.",
                        highlights=["Clear quarterly workshop goals", "Documentation handbook shipped"],
                        cited_evidence_ids=["ev-pub-1", "ev-pub-2"],
                    )
                ],
                what_i_learned=["Intentional planning keeps teams calm and aligned."],
            )

        with patch("app.routers.story.gemini_json", side_effect=fake_gemini):
            resp = client.post("/api/story", json={"audience": "public", "dataset_id": "default"})

        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["check_passed"] is True
        assert data["excluded_count"] == 2  # ins-team and ins-priv excluded for public
        assert data["check_details"]["excluded_evidence_count"] == 2  # ev-team-1 and ev-priv-1
        assert data["url"] == f"/story/{data['share_id']}"
        assert "# A Focused Year" in data["markdown"]

        # Verify strict pre-prompt filtering
        assert len(captured_prompts) == 1
        prompt = captured_prompts[0]
        assert "PRIVATE_TOP_SECRET" not in prompt
        assert "INTERNAL_TEAM_SECRET" not in prompt
        assert "$1,450" not in prompt
        assert "alex.secret@example.com" not in prompt
        assert "415-555-0199" not in prompt
        assert "ev-priv-1" not in prompt
        assert "ev-team-1" not in prompt
        assert "ev-pub-1" in prompt

        # Verify GET /api/story/{share_id} and GET /api/stories
        get_resp = client.get(f"/api/story/{data['share_id']}")
        assert get_resp.status_code == 200
        assert get_resp.json()["share_id"] == data["share_id"]

        list_resp = client.get("/api/stories?dataset_id=default")
        assert list_resp.status_code == 200
        assert len(list_resp.json()) == 1
    finally:
        app.dependency_overrides.clear()


def test_leakage_check_blocks_5gram_overlap():
    client, engine = _make_test_client()
    try:
        _seed_data(engine)

        def leaky_ngram_gemini(_prompt, _schema, **_kwargs):
            return StoryDraftLLM(
                title="Leaky Draft",
                chapters=[
                    StoryChapter(
                        season="Fall",
                        title="Tough Autumn",
                        # Exact 5-gram from ev-priv-1: "deeply anxious after unexpected medical"
                        narrative="I felt deeply anxious after unexpected medical challenges this season.",
                        highlights=["Rested more"],
                        cited_evidence_ids=["ev-pub-1"],
                    )
                ],
                what_i_learned=["Pace yourself."],
            )

        with patch("app.routers.story.gemini_json", side_effect=leaky_ngram_gemini):
            resp = client.post("/api/story", json={"audience": "public", "dataset_id": "default"})

        assert resp.status_code == 422, resp.text
        detail = resp.json()["detail"]
        assert detail["blocked"] is True
        assert detail["check_passed"] is False
        assert len(detail["check_details"]["ngram_violations"]) >= 1
        assert any(
            v["evidence_id"] == "ev-priv-1" for v in detail["check_details"]["ngram_violations"]
        )

        # Must NOT persist blocked story
        with Session(engine) as session:
            assert session.exec(select(Story)).all() == []
    finally:
        app.dependency_overrides.clear()


def test_leakage_check_blocks_pii_and_disallowed_tier_id():
    client, engine = _make_test_client()
    try:
        _seed_data(engine)

        def leaky_pii_and_tier_gemini(_prompt, _schema, **_kwargs):
            return StoryDraftLLM(
                title="Double Leak Draft",
                chapters=[
                    StoryChapter(
                        season="Fall",
                        title="Hidden Details",
                        narrative=(
                            "Spent $1,450 and reached out to alex.secret@example.com "
                            "or +1 415-555-0199 to sort things out."
                        ),
                        highlights=["Kept moving forward"],
                        cited_evidence_ids=["ev-pub-1", "ev-priv-1"],
                    )
                ],
                what_i_learned=["Double check privacy tiers."],
            )

        with patch("app.routers.story.gemini_json", side_effect=leaky_pii_and_tier_gemini):
            resp = client.post("/api/story", json={"audience": "public", "dataset_id": "default"})

        assert resp.status_code == 422, resp.text
        detail = resp.json()["detail"]
        assert detail["blocked"] is True
        assert detail["check_passed"] is False

        checks = detail["check_details"]
        assert checks["tier_check_passed"] is False
        assert checks["pii_check_passed"] is False

        tier_ids = {v["evidence_id"] for v in checks["tier_violations"]}
        assert "ev-priv-1" in tier_ids

        pii_kinds = {v["kind"] for v in checks["pii_violations"]}
        assert {"amount", "email", "phone"}.issubset(pii_kinds)

        # Must NOT persist blocked story
        with Session(engine) as session:
            assert session.exec(select(Story)).all() == []
    finally:
        app.dependency_overrides.clear()
