"""Tests for GET /api/coverage endpoint."""

from __future__ import annotations

from datetime import date, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.db import get_session
from app.models import Evidence, Gap, MonthlyMetric
from app.routers import coverage as coverage_router


def _make_client() -> tuple[TestClient, object]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    app = FastAPI()
    app.include_router(coverage_router.router)

    def _override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = _override_session
    return TestClient(app), engine


def test_coverage_detects_missing_june_journal_and_gap_flag():
    client, engine = _make_client()

    with Session(engine) as session:
        for m in range(1, 13):
            month_key = f"2026-{m:02d}"
            session.add(
                MonthlyMetric(
                    id=f"default:{month_key}",
                    dataset_id="default",
                    month=month_key,
                )
            )
            ts = datetime(2026, m, 15, 10, 0)
            for stype in ("calendar", "expense", "project"):
                session.add(
                    Evidence(
                        id=f"ev-{stype}-{m:02d}",
                        dataset_id="default",
                        source_file=f"{stype}.csv",
                        source_type=stype,
                        timestamp=ts,
                        locator=f"{stype}:{m}",
                        text=f"{stype} record {m}",
                    )
                )
            if m != 6:
                session.add(
                    Evidence(
                        id=f"ev-journal-{m:02d}",
                        dataset_id="default",
                        source_file="journal.md",
                        source_type="journal",
                        timestamp=ts,
                        locator=f"journal:{m}",
                        text=f"journal entry {m}",
                    )
                )
            if m in (3, 6, 9, 12):
                session.add(
                    Evidence(
                        id=f"ev-retro-{m:02d}",
                        dataset_id="default",
                        source_file="retro.md",
                        source_type="retro",
                        timestamp=ts,
                        locator=f"retro:{m}",
                        text=f"retro {m}",
                    )
                )

        session.add(
            Gap(
                id="gap-june-journal",
                dataset_id="default",
                start=date(2026, 5, 30),
                end=date(2026, 7, 1),
                days=33,
                source_type="journal",
                months=["2026-06"],
                touched_months=["2026-05", "2026-06", "2026-07"],
                note="33-day journal silence",
            )
        )
        session.commit()

    res = client.get("/api/coverage?dataset_id=default")
    assert res.status_code == 200
    data = res.json()

    assert data["dataset_id"] == "default"
    assert data["all_source_types"] == ["calendar", "expense", "journal", "project", "retro"]
    assert data["expected_monthly_types"] == ["calendar", "expense", "journal", "project"]
    # 11 months * 4 + June * 3 = 47 / 48 = 97.9%
    assert data["visible_year_pct"] == 97.9
    assert data["summary"]["total_months"] == 12
    assert data["summary"]["gap_months"] == 1
    assert data["summary"]["full_coverage_months"] == 11

    by_month = {m["month"]: m for m in data["months"]}
    assert by_month["2026-01"]["coverage_pct"] == 100.0
    assert by_month["2026-01"]["missing_sources"] == []
    assert by_month["2026-01"]["has_gap"] is False
    assert by_month["2026-01"]["record_count"] == 4

    june = by_month["2026-06"]
    assert june["missing_sources"] == ["journal"]
    assert june["coverage_pct"] == 75.0
    assert june["has_gap"] is True
    assert "retro" in june["sources_present"]
    assert june["record_count"] == 4  # calendar, expense, project, retro


def test_coverage_empty_and_partial_dataset():
    client, engine = _make_client()

    empty_res = client.get("/api/coverage?dataset_id=empty")
    assert empty_res.status_code == 200
    empty_data = empty_res.json()
    assert empty_data["visible_year_pct"] == 0.0
    assert empty_data["months"] == []
    assert empty_data["summary"]["total_months"] == 0
    assert empty_data["summary"]["gap_months"] == 0
    assert empty_data["summary"]["full_coverage_months"] == 0

    with Session(engine) as session:
        for stype in ("calendar", "expense", "journal", "project"):
            session.add(
                Evidence(
                    id=f"p-01-{stype}",
                    dataset_id="partial",
                    source_file=f"{stype}.dat",
                    source_type=stype,
                    timestamp=datetime(2026, 1, 10, 9, 0),
                    locator=f"1:{stype}",
                    text="ok",
                )
            )
        for stype in ("calendar", "expense"):
            session.add(
                Evidence(
                    id=f"p-02-{stype}",
                    dataset_id="partial",
                    source_file=f"{stype}.dat",
                    source_type=stype,
                    timestamp=datetime(2026, 2, 10, 9, 0),
                    locator=f"2:{stype}",
                    text="ok",
                )
            )
        session.add(
            Gap(
                id="p-gap-feb",
                dataset_id="partial",
                start=date(2026, 2, 1),
                end=date(2026, 2, 28),
                days=28,
                source_type="journal",
                months=["2026-02"],
                touched_months=["2026-02"],
                note="February gap",
            )
        )
        session.commit()

    partial_res = client.get("/api/coverage?dataset_id=partial")
    assert partial_res.status_code == 200
    p = partial_res.json()
    # (4 + 2) / (2 * 4) = 6 / 8 = 75.0%
    assert p["visible_year_pct"] == 75.0
    assert p["summary"]["total_months"] == 2
    assert p["summary"]["gap_months"] == 1
    assert p["summary"]["full_coverage_months"] == 1

    feb = {m["month"]: m for m in p["months"]}["2026-02"]
    assert feb["missing_sources"] == ["journal", "project"]
    assert feb["coverage_pct"] == 50.0
    assert feb["has_gap"] is True
