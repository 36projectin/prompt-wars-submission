"""Database engine & session utilities (SQLite for local dev, Postgres/Neon on Vercel)."""

from __future__ import annotations

import logging
import threading
from collections.abc import Generator

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from .config import get_settings, normalize_database_url

logger = logging.getLogger(__name__)

_INIT_LOCK = threading.Lock()
_INITIALIZED_URLS: set[str] = set()


def _build_engine(database_url: str | None = None):
    raw_url = database_url or get_settings().database_url
    url = normalize_database_url(raw_url)
    if url.startswith("sqlite"):
        eng = create_engine(url, echo=False, connect_args={"check_same_thread": False})

        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        return eng

    # Serverless Postgres (Neon via Vercel Marketplace)
    return create_engine(
        url,
        echo=False,
        pool_pre_ping=True,
        pool_recycle=300,
    )


engine = _build_engine()


def init_db(target_engine=None) -> None:
    from . import contracts  # noqa: F401
    from . import models  # noqa: F401

    eng = target_engine or engine
    url_str = str(eng.url)
    SQLModel.metadata.create_all(eng)

    # Lightweight additive migrations (idempotent) for pre-Phase-2 databases
    if url_str.startswith("sqlite"):
        with eng.begin() as conn:
            cols = {
                row[1]
                for row in conn.exec_driver_sql("PRAGMA table_info(insights)").fetchall()
            }
            if cols and "privacy_tier" not in cols:
                conn.exec_driver_sql("ALTER TABLE insights ADD COLUMN privacy_tier VARCHAR")
    else:
        try:
            with eng.begin() as conn:
                conn.exec_driver_sql(
                    "ALTER TABLE insights ADD COLUMN IF NOT EXISTS privacy_tier VARCHAR"
                )
        except Exception as exc:
            logger.debug("Skipping Postgres additive migration check: %s", exc)

    _INITIALIZED_URLS.add(url_str)


def ensure_db_initialized() -> None:
    """Ensure tables exist even on serverless cold starts where ASGI lifespan may be skipped."""
    url_str = str(engine.url)
    if url_str in _INITIALIZED_URLS:
        return
    with _INIT_LOCK:
        if url_str not in _INITIALIZED_URLS:
            init_db(engine)


def get_session() -> Generator[Session, None, None]:
    ensure_db_initialized()
    with Session(engine) as session:
        yield session
