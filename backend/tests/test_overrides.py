"""Focused tests for overrides, selective recompute, version snapshots, and undo."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select
from sqlmodel.pool import StaticPool

from app.contracts import InsightVersion, Override, Story
from app.db import get_session
from app.models import Evidence, Insight
from app.routers.overrides import _RecomputedInsightLLM, router as overrides_router


@pytest.fixture()
def test_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    app = FastAPI()
    app.include_router(overrides_router)

    def _override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = _override_session
    client = TestClient(app)

    # Seed immutable Evidence rows + 4 Insights (target, shared-ev, shared-month, unrelated) + 1 Story
    with Session(engine) as session:
        ev1 = Evidence(
            id="ev-1",
            dataset_id="default",
            source_file="calendar.ics",
            source_type="calendar",
            timestamp=datetime(2026, 8, 12, 21, 0),
            locator="event:1",
            text="Release war room until 22:00",
            structured={"duration_minutes": 60},
            privacy_tier="team",
        )
        ev2 = Evidence(
            id="ev-2",
            dataset_id="default",
            source_file="journal.md",
            source_type="journal",
            timestamp=datetime(2026, 8, 15, 22, 0),
            locator="line:10",
            text="Tired but pushing to ship v2",
            structured={},
            privacy_tier="team",
        )
        ev3 = Evidence(
            id="ev-3",
            dataset_id="default",
            source_file="calendar.ics",
            source_type="calendar",
            timestamp=datetime(2026, 3, 5, 10, 0),
            locator="event:2",
            text="Quiet spring planning session",
            structured={"duration_minutes": 60},
            privacy_tier="public",
        )
        session.add_all([ev1, ev2, ev3])

        ins_target = Insight(
            id="ins-target",
            dataset_id="default",
            type="pattern",
            title="August burnout spike",
            claim="Late-evening meetings suggest burnout in August.",
            months=["2026-08"],
            cited_evidence_ids=["ev-1", "ev-2"],
            dropped_evidence_ids=[],
            cited_metric_keys=["2026-08.late_evening_hours"],
            evidence_strength="Mixed",
            strength_reason="2 items across 2 source types.",
            privacy_tier="team",
        )
        ins_shared_ev = Insight(
            id="ins-shared-ev",
            dataset_id="default",
            type="conflict",
            title="Late night war rooms",
            claim="Calendar shows evening war rooms in July/August.",
            months=["2026-07"],  # different month, shares ev-1
            cited_evidence_ids=["ev-1"],
            dropped_evidence_ids=[],
            cited_metric_keys=[],
            evidence_strength="Thin",
            strength_reason="1 item.",
            privacy_tier="team",
        )
        ins_shared_month = Insight(
            id="ins-shared-month",
            dataset_id="default",
            type="pattern",
            title="August journal tone",
            claim="Journal notes fatigue during August.",
            months=["2026-08"],  # same month, no shared ev
            cited_evidence_ids=["ev-2"],
            dropped_evidence_ids=[],
            cited_metric_keys=[],
            evidence_strength="Thin",
            strength_reason="1 item.",
            privacy_tier="team",
        )
        ins_unrelated = Insight(
            id="ins-unrelated",
            dataset_id="default",
            type="pattern",
            title="March steady cadence",
            claim="March stayed calm with one planning session.",
            months=["2026-03"],
            cited_evidence_ids=["ev-3"],
            dropped_evidence_ids=[],
            cited_metric_keys=[],
            evidence_strength="Thin",
            strength_reason="1 item.",
            privacy_tier="public",
        )
        story = Story(
            share_id="story-1",
            dataset_id="default",
            audience="public",
            title="My Year",
            stale=False,
        )
        session.add_all([ins_target, ins_shared_ev, ins_shared_month, ins_unrelated, story])
        session.commit()

    return client, engine


def test_dependency_selection_and_evidence_immutability(test_env):
    client, engine = test_env

    def _fake_gemini(prompt, schema, **kwargs):
        return _RecomputedInsightLLM(
            type="pattern",
            title="Planned release push",
            claim="Reframed as planned release push while keeping recorded August evening hours.",
            cited_evidence_ids=["ev-1", "ev-2", "nonexistent-id"],
            cited_metric_keys=["2026-08.late_evening_hours"],
        )

    with patch("app.routers.overrides.gemini_json", side_effect=_fake_gemini) as mock_llm:
        resp = client.post(
            "/api/overrides",
            json={
                "target_insight_id": "ins-target",
                "user_text": "This was a planned release push, not burnout",
                "privacy_tier": "private",
                "dataset_id": "default",
            },
        )

    assert resp.status_code == 200
    data = resp.json()
    changed_ids = {item["insight_id"] for item in data["changed"]}
    assert changed_ids == {"ins-target", "ins-shared-ev", "ins-shared-month"}
    assert "ins-unrelated" not in changed_ids
    assert data["unchanged_count"] == 1
    assert data["stale_stories_marked"] == 1
    assert mock_llm.call_count == 3

    # Verify unrelated insight and ALL Evidence rows are strictly untouched
    with Session(engine) as session:
        unrelated = session.get(Insight, "ins-unrelated")
        assert unrelated is not None
        assert unrelated.title == "March steady cadence"
        assert unrelated.claim == "March stayed calm with one planning session."

        ev1 = session.get(Evidence, "ev-1")
        assert ev1 is not None
        assert ev1.text == "Release war room until 22:00"
        assert ev1.privacy_tier == "team"

        target = session.get(Insight, "ins-target")
        assert target is not None
        assert "nonexistent-id" not in target.cited_evidence_ids
        assert set(target.cited_evidence_ids) == {"ev-1", "ev-2"}


def test_snapshot_created_and_diff_returned(test_env):
    client, engine = test_env

    def _fake_gemini(prompt, schema, **kwargs):
        assert "planned release push, not burnout" in prompt
        return _RecomputedInsightLLM(
            type="turning_point",
            title="Planned August release push",
            claim="August late evenings reflect a planned release push, not burnout.",
            cited_evidence_ids=["ev-1", "ev-2"],
            cited_metric_keys=["2026-08.late_evening_hours"],
        )

    with patch("app.routers.overrides.gemini_json", side_effect=_fake_gemini):
        resp = client.post(
            "/api/overrides",
            json={
                "target_insight_id": "ins-target",
                "user_text": "This was a planned release push, not burnout",
                "privacy_tier": "private",
            },
        )

    assert resp.status_code == 200
    body = resp.json()
    target_diff = next(c for c in body["changed"] if c["insight_id"] == "ins-target")
    assert target_diff["version"] == 1
    assert target_diff["before"]["title"] == "August burnout spike"
    assert target_diff["before"]["effective_tier"] == "team"
    assert target_diff["after"]["title"] == "Planned August release push"
    assert target_diff["after"]["type"] == "turning_point"
    assert target_diff["after"]["effective_tier"] == "private"

    # Snapshot exists via GET /api/insights/{id}/versions
    vers_resp = client.get("/api/insights/ins-target/versions?dataset_id=default")
    assert vers_resp.status_code == 200
    versions = vers_resp.json()
    assert len(versions) == 1
    assert versions[0]["version"] == 1
    assert versions[0]["snapshot"]["title"] == "August burnout spike"

    # Override listed via GET /api/overrides
    ov_resp = client.get("/api/overrides?dataset_id=default&insight_id=ins-target")
    assert ov_resp.status_code == 200
    assert len(ov_resp.json()) == 1
    assert ov_resp.json()[0]["active"] is True

    # Input validation
    assert client.post("/api/overrides", json={"target_insight_id": "ins-target", "user_text": "   "}).status_code == 400
    assert client.post("/api/overrides", json={"target_insight_id": "missing", "user_text": "hi"}).status_code == 404


def test_undo_override_restores_snapshot_and_marks_stories_stale(test_env):
    client, engine = test_env

    def _fake_gemini(prompt, schema, **kwargs):
        return _RecomputedInsightLLM(
            type="pattern",
            title="Planned August push",
            claim="Updated claim with user context.",
            cited_evidence_ids=["ev-1", "ev-2"],
            cited_metric_keys=[],
        )

    with patch("app.routers.overrides.gemini_json", side_effect=_fake_gemini):
        create_resp = client.post(
            "/api/overrides",
            json={
                "target_insight_id": "ins-target",
                "user_text": "This was a planned release push, not burnout",
                "privacy_tier": "private",
            },
        )
    override_id = create_resp.json()["override"]["id"]

    # Reset story stale flag to verify DELETE marks stories stale again
    with Session(engine) as session:
        st = session.get(Story, "story-1")
        st.stale = False
        session.add(st)
        session.commit()

    del_resp = client.delete(f"/api/overrides/{override_id}")
    assert del_resp.status_code == 200
    del_body = del_resp.json()
    assert del_body["undone"] is True
    assert del_body["override_id"] == override_id
    assert del_body["stale_stories_marked"] == 1

    target_change = next(c for c in del_body["changed"] if c["insight_id"] == "ins-target")
    assert target_change["before"]["title"] == "Planned August push"
    assert target_change["after"]["title"] == "August burnout spike"
    assert target_change["after"]["effective_tier"] == "team"

    with Session(engine) as session:
        ov = session.get(Override, override_id)
        assert ov is not None
        assert ov.active is False

        restored = session.get(Insight, "ins-target")
        assert restored.title == "August burnout spike"
        assert restored.claim == "Late-evening meetings suggest burnout in August."

        st = session.get(Story, "story-1")
        assert st.stale is True

        # Ensure snapshot history remains intact for auditability
        snaps = session.exec(
            select(InsightVersion).where(InsightVersion.insight_id == "ins-target")
        ).all()
        assert len(snaps) == 1
