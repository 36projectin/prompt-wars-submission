"""Unit tests for privacy tier propagation, metric lineage, and story staleness."""

from __future__ import annotations

from datetime import datetime

from sqlmodel import Session, SQLModel, create_engine

from app.contracts import MetricSource, Override, Story
from app.models import Evidence, Insight
from app.privacy import (
    effective_tier,
    mark_stories_stale,
    populate_metric_sources,
    tier_allowed_for_audience,
)


def _make_session() -> Session:
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(eng)
    return Session(eng)


def _ev(eid: str, source_type: str, month: int, tier: str = "public", structured=None) -> Evidence:
    return Evidence(
        id=eid,
        dataset_id="default",
        source_file=f"{source_type}.md",
        source_type=source_type,
        timestamp=datetime(2026, month, 10, 10, 0),
        locator="line 1",
        text=f"Sample {source_type} evidence {eid}",
        structured=structured or {},
        privacy_tier=tier,
    )


def test_effective_tier_most_restrictive_across_all_sources():
    with _make_session() as session:
        ev_pub = _ev("e-pub", "calendar", 3, "public")
        ev_team = _ev("e-team", "journal", 3, "team")
        ev_priv = _ev("e-priv", "expense", 10, "private", structured={"amount": 1200})
        session.add_all([ev_pub, ev_team, ev_priv])

        ins = Insight(
            id="ins-1",
            dataset_id="default",
            type="pattern",
            title="Public test insight",
            claim="Claim backed by public calendar.",
            months=["2026-03"],
            cited_evidence_ids=["e-pub"],
            cited_metric_keys=[],
            evidence_strength="Mixed",
            privacy_tier="public",
        )
        session.add(ins)
        session.commit()

        # Pure public
        assert effective_tier(session, ins) == "public"

        # Cited team evidence pulls it down to team
        ins.cited_evidence_ids = ["e-pub", "e-team"]
        session.add(ins)
        session.commit()
        assert effective_tier(session, ins) == "team"

        # MetricSource pointing to private expense pulls it down to private
        populate_metric_sources(session, "default", [ev_pub, ev_team, ev_priv])
        ins.cited_metric_keys = ["2026-10.spend_total"]
        session.add(ins)
        session.commit()
        assert effective_tier(session, ins) == "private"

        # Removing metric link restores team
        ins.cited_metric_keys = []
        session.add(ins)
        session.commit()
        assert effective_tier(session, ins) == "team"

        # Active private override pulls it down to private
        ov = Override(
            id="ov-1",
            dataset_id="default",
            target_insight_id="ins-1",
            user_text="Actually a private personal push",
            privacy_tier="private",
            active=True,
        )
        session.add(ov)
        session.commit()
        assert effective_tier(session, ins) == "private"

        # Deactivating override restores team
        ov.active = False
        session.add(ov)
        session.commit()
        assert effective_tier(session, ins) == "team"


def test_effective_tier_own_tier_overrides_public_evidence():
    with _make_session() as session:
        ev_pub = _ev("e-1", "project", 5, "public")
        ins = Insight(
            id="ins-own",
            dataset_id="default",
            type="pattern",
            title="Private insight on public data",
            claim="Own tier is private.",
            months=["2026-05"],
            cited_evidence_ids=["e-1"],
            cited_metric_keys=[],
            evidence_strength="Thin",
            privacy_tier="private",
        )
        session.add_all([ev_pub, ins])
        session.commit()
        assert effective_tier(session, ins) == "private"


def test_tier_allowed_and_mark_stories_stale():
    assert tier_allowed_for_audience("public", "public") is True
    assert tier_allowed_for_audience("team", "public") is False
    assert tier_allowed_for_audience("private", "public") is False
    assert tier_allowed_for_audience("team", "team") is True
    assert tier_allowed_for_audience("public", "team") is True
    assert tier_allowed_for_audience("private", "team") is False

    with _make_session() as session:
        st = Story(share_id="sh-1", dataset_id="default", audience="public", stale=False)
        session.add(st)
        session.commit()
        updated = mark_stories_stale(session, "default")
        assert updated == 1
        refreshed = session.get(Story, "sh-1")
        assert refreshed is not None and refreshed.stale is True
