"""Unit tests for code-computed evidence strength and Evidence immutability."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.metrics import compute_evidence_strength
from app.models import Evidence


def test_evidence_strength_rules():
    gap = SimpleNamespace(id="gap-jun", months=["2026-06"])

    # Strong: >=4 items and >=2 distinct source types, no gap overlap
    s, _, ov, _ = compute_evidence_strength(["1", "2", "3", "4"], {"journal", "calendar"}, ["2026-08"], [gap])
    assert s == "Strong"
    assert ov is False

    # Mixed: >=4 items but only 1 source type
    s, _, ov, _ = compute_evidence_strength(["1", "2", "3", "4"], {"journal"}, ["2026-08"], [gap])
    assert s == "Mixed"
    assert ov is False

    # Mixed: 2-3 items across 2 source types
    s, _, ov, _ = compute_evidence_strength(["1", "2", "3"], {"journal", "calendar"}, ["2026-03"], [gap])
    assert s == "Mixed"
    assert ov is False

    # Thin: <=1 item
    s, _, ov, _ = compute_evidence_strength(["1"], {"journal"}, ["2026-03"], [gap])
    assert s == "Thin"
    assert ov is False

    # Thin: overlaps a Gap even with 5 items across 3 source types!
    s, reason, ov, gids = compute_evidence_strength(
        ["1", "2", "3", "4", "5"], {"journal", "calendar", "project"}, ["2026-06"], [gap]
    )
    assert s == "Thin"
    assert ov is True
    assert gids == ["gap-jun"]
    assert "gap" in reason.lower()


def test_evidence_core_fields_are_immutable():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        ev = Evidence(
            id="ev-1",
            source_file="journal.md",
            source_type="journal",
            timestamp=datetime(2026, 3, 8),
            locator="lines:1-3",
            text="Calm month so far.",
            structured={"date": "2026-03-08"},
            privacy_tier="team",
        )
        session.add(ev)
        session.commit()

        # One-time journal signal labeling succeeds
        ev.energy = -1
        ev.themes = ["calm claim"]
        session.add(ev)
        session.commit()

        # Mutating immutable core text must raise ValueError
        ev.text = "Tampered text!"
        session.add(ev)
        with pytest.raises(ValueError, match="immutable"):
            session.commit()
        session.rollback()

        # Overwriting an already-assigned signal must also raise ValueError
        ev2 = session.get(Evidence, "ev-1")
        assert ev2 is not None
        ev2.energy = 2
        session.add(ev2)
        with pytest.raises(ValueError, match="immutable"):
            session.commit()
        session.rollback()
