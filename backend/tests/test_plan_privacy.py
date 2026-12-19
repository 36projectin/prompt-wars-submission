"""Tests for privacy control routes and capacity-grounded Next-Year Plan."""

from __future__ import annotations

from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select
from sqlalchemy.pool import StaticPool

from app.contracts import Override, PlanItem, Story
from app.db import get_session
from app.models import Evidence, Insight, MonthlyMetric
from app.routers import plan as plan_router
from app.routers import privacy_routes as privacy_router


def _build_test_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    app = FastAPI()
    app.include_router(privacy_router.router)
    app.include_router(plan_router.router)

    def _override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = _override_session
    return TestClient(app), engine


def test_patch_privacy_source_month_filter_immutability_and_stale():
    client, engine = _build_test_client()
    with Session(engine) as session:
        ev_sep = Evidence(
            id="ev-sep",
            dataset_id="default",
            source_file="expenses.csv",
            source_type="expense",
            timestamp=datetime(2026, 9, 12, 10, 0),
            locator="row 2",
            text="September coffee $12",
            structured={"amount": 12.0},
            privacy_tier="team",
        )
        ev_oct = Evidence(
            id="ev-oct",
            dataset_id="default",
            source_file="expenses.csv",
            source_type="expense",
            timestamp=datetime(2026, 10, 18, 14, 0),
            locator="row 8",
            text="October large expense $1850",
            structured={"amount": 1850.0},
            privacy_tier="team",
        )
        ins = Insight(
            id="ins-oct-spend",
            dataset_id="default",
            type="pattern",
            title="October expense spike",
            claim="Spending surged in October.",
            months=["2026-10"],
            cited_evidence_ids=["ev-oct"],
            cited_metric_keys=[],
            evidence_strength="Mixed",
            privacy_tier="public",
        )
        story = Story(
            share_id="st-pub-1",
            dataset_id="default",
            audience="public",
            stale=False,
        )
        session.add_all([ev_sep, ev_oct, ins, story])
        session.commit()

    # Patch only October rows of expenses.csv -> private
    res = client.patch(
        "/api/privacy/source",
        json={
            "source_file": "expenses.csv",
            "privacy_tier": "private",
            "month": "2026-10",
            "dataset_id": "default",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["updated_count"] == 1
    assert body["stale_stories_marked"] == 1
    assert body["privacy_tier"] == "private"

    with Session(engine) as session:
        refreshed_sep = session.get(Evidence, "ev-sep")
        refreshed_oct = session.get(Evidence, "ev-oct")
        refreshed_story = session.get(Story, "st-pub-1")
        assert refreshed_sep is not None and refreshed_sep.privacy_tier == "team"
        assert refreshed_oct is not None and refreshed_oct.privacy_tier == "private"
        # Immutable fields untouched
        assert refreshed_oct.text == "October large expense $1850"
        assert refreshed_oct.structured == {"amount": 1850.0}
        assert refreshed_oct.locator == "row 8"
        assert refreshed_oct.source_type == "expense"
        # Existing story marked stale
        assert refreshed_story is not None and refreshed_story.stale is True

    # GET /api/privacy/sources reports accurate breakdown & most restrictive tier
    sources_res = client.get("/api/privacy/sources?dataset_id=default")
    assert sources_res.status_code == 200
    sources = sources_res.json()
    assert len(sources) == 1
    assert sources[0]["source_file"] == "expenses.csv"
    assert sources[0]["privacy_tier"] == "private"
    assert sources[0]["tiers_breakdown"] == {"private": 1, "team": 1, "public": 0}
    assert sources[0]["months"] == ["2026-09", "2026-10"]

    # Insight PATCH returns effective_tier pulled down by cited private evidence
    ins_res = client.patch(
        "/api/privacy/insight/ins-oct-spend",
        json={"privacy_tier": "public", "dataset_id": "default"},
    )
    assert ins_res.status_code == 200
    ins_body = ins_res.json()
    assert ins_body["effective_tier"] == "private"
    assert len(ins_body["effective_tier_reasons"]) >= 1

    # Missing IDs return 404
    assert (
        client.patch("/api/privacy/evidence/missing", json={"privacy_tier": "private"}).status_code
        == 404
    )
    assert (
        client.patch("/api/privacy/insight/missing", json={"privacy_tier": "private"}).status_code
        == 404
    )


def test_compute_historical_capacity_and_overload_detection():
    metrics = [
        MonthlyMetric(
            id="default:2026-01",
            dataset_id="default",
            month="2026-01",
            meeting_hours=40.0,
            late_evening_hours=2.0,
            weekend_work_hours=0.0,
            spend_total=1000.0,
            journal_avg_energy=0.5,
            project_finishes=1,
        ),
        MonthlyMetric(
            id="default:2026-02",
            dataset_id="default",
            month="2026-02",
            meeting_hours=40.0,
            late_evening_hours=11.0,  # overload via late evenings >= 10
            weekend_work_hours=1.0,
            spend_total=1200.0,
            journal_avg_energy=0.1,
            project_finishes=2,
        ),
        MonthlyMetric(
            id="default:2026-03",
            dataset_id="default",
            month="2026-03",
            meeting_hours=100.0,  # overload via > 1.25 * mean (mean = 60.0 -> 75.0)
            late_evening_hours=3.0,
            weekend_work_hours=0.0,
            spend_total=800.0,
            journal_avg_energy=-0.9,  # also low energy
            project_finishes=0,
        ),
    ]
    cap = plan_router.compute_historical_capacity(metrics)
    # 3 months = 1 quarter, total 3 finishes -> 3.0 / qtr
    assert cap["avg_projects_finished_per_quarter"] == 3.0
    assert cap["max_sustainable_projects_per_quarter"] == 3.75
    # mean meeting hrs = 60.0 -> 60 / 4.33 = 13.86 hrs/wk
    assert cap["avg_meeting_hours_per_week"] == round(60.0 / 4.33, 2)
    assert cap["max_sustainable_meeting_hours_per_week"] == round(cap["avg_meeting_hours_per_week"] * 1.25, 2)
    assert cap["overload_months"] == ["2026-02", "2026-03"]
    assert cap["yearly_mean_spend"] == 1000.0
    assert cap["total_spend"] == 3000.0
    assert cap["monthly_meeting_hours_per_week"]["2026-03"] == round(100.0 / 4.33, 2)


def test_plan_flags_overcommit_and_uses_private_insights(monkeypatch):
    client, engine = _build_test_client()
    plan_router._LATEST_PLANS.clear()

    with Session(engine) as session:
        # 6 months = 2 quarters, 4 finishes total -> avg 2.0 projects/quarter (+25% = 2.5)
        # avg monthly meeting_hours = 43.3 -> 10.0 hrs/wk (+25% = 12.5 hrs/wk)
        for m in range(1, 7):
            session.add(
                MonthlyMetric(
                    id=f"default:2026-{m:02d}",
                    dataset_id="default",
                    month=f"2026-{m:02d}",
                    meeting_hours=43.3,
                    late_evening_hours=2.0,
                    weekend_work_hours=0.0,
                    spend_total=1500.0,
                    journal_avg_energy=0.2,
                    project_finishes=1 if m in (1, 2, 4, 5) else 0,
                )
            )
        ev_priv = Evidence(
            id="ev-priv-oct",
            dataset_id="default",
            source_file="journal_private.md",
            source_type="journal",
            timestamp=datetime(2026, 9, 20, 21, 0),
            locator="entry 3",
            text="Quiet recovery week restored energy.",
            structured={},
            privacy_tier="private",
        )
        ins_pub = Insight(
            id="ins-pub-1",
            dataset_id="default",
            type="pattern",
            title="Steady delivery pace",
            claim="Consistent pacing yields reliable finishes.",
            months=["2026-01", "2026-02"],
            cited_evidence_ids=[],
            cited_metric_keys=[],
            evidence_strength="Mixed",
            privacy_tier="public",
        )
        ins_priv = Insight(
            id="ins-priv-sep",
            dataset_id="default",
            type="turning_point",
            title="September energy recovery",
            claim="Stepping back restored energy in private journal.",
            months=["2026-09"],
            cited_evidence_ids=["ev-priv-oct"],
            cited_metric_keys=[],
            evidence_strength="Mixed",
            privacy_tier="private",
        )
        ov = Override(
            id="ov-1",
            dataset_id="default",
            target_insight_id="ins-pub-1",
            user_text="Exclude maintenance tickets from project count.",
            privacy_tier="private",
            active=True,
        )
        session.add_all([ev_priv, ins_pub, ins_priv, ov])
        session.commit()

    captured_prompt: dict[str, str] = {}

    def _fake_gemini_json(prompt: str, schema, **_kwargs):
        captured_prompt["text"] = prompt
        return schema(
            summary="Focused plan balancing recovery and ambitious Q1 delivery.",
            items=[
                # Q1 OVERLOADED: 4 projects > 2.5 threshold AND 18 hrs/wk > 12.5 threshold
                PlanItem(
                    quarter="Q1",
                    kind="goal",
                    text="Launch four major initiatives simultaneously.",
                    justification_insight_ids=["ins-pub-1", "hallucinated-id-999"],
                    estimated_projects=4,
                    estimated_meeting_hours_per_week=18.0,
                ),
                PlanItem(
                    quarter="Q1",
                    kind="guardrail",
                    text="Cap weekly war rooms.",
                    justification_insight_ids=["ins-priv-sep"],
                    estimated_projects=0,
                    estimated_meeting_hours_per_week=10.0,
                ),
                # Q2 SUSTAINABLE: 2 projects <= 2.5 and 10 hrs/wk <= 12.5
                PlanItem(
                    quarter="Q2",
                    kind="goal",
                    text="Ship two scoped deliverables.",
                    justification_insight_ids=["ins-priv-sep"],
                    estimated_projects=2,
                    estimated_meeting_hours_per_week=10.0,
                ),
            ],
        )

    monkeypatch.setattr(plan_router, "gemini_json", _fake_gemini_json)

    res = client.post("/api/plan", json={"goals": "Ship cleanly", "dataset_id": "default"})
    assert res.status_code == 200
    body = res.json()

    # Prompt included private insight and active override
    assert "ins-priv-sep" in captured_prompt["text"]
    assert "Exclude maintenance tickets from project count." in captured_prompt["text"]

    assert body["used_private_insights"] is True
    assert "Q1" in body["overcommit_quarters"]
    assert "Q2" not in body["overcommit_quarters"]

    q1_goal = next(it for it in body["items"] if it["quarter"] == "Q1" and it["kind"] == "goal")
    assert q1_goal["risk_flag"] == "Over-commitment risk"
    # Hallucinated ID stripped, valid ID kept
    assert q1_goal["justification_insight_ids"] == ["ins-pub-1"]

    q2_goal = next(it for it in body["items"] if it["quarter"] == "Q2" and it["kind"] == "goal")
    assert q2_goal["risk_flag"] is None
    assert q2_goal["justification_insight_ids"] == ["ins-priv-sep"]

    assert "Over-commitment risk" in body["markdown"]
    assert "ins-priv-sep" in body["markdown"]

    # GET /api/plan/latest returns the same plan
    latest = client.get("/api/plan/latest?dataset_id=default")
    assert latest.status_code == 200
    assert latest.json()["overcommit_quarters"] == ["Q1"]
