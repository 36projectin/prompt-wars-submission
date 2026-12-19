"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

# Load root .env first, then backend/.env (allowing backend-specific overrides)
load_dotenv(REPO_ROOT / ".env", override=False)
load_dotenv(BACKEND_DIR / ".env", override=False)


def _resolve_demo_dir() -> Path:
    raw = os.getenv("DEMO_DATA_DIR", "").strip()
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            cand = (BACKEND_DIR / p).resolve()
            if cand.exists():
                return cand
            return (REPO_ROOT / p).resolve()
        return p
    bundled = (BACKEND_DIR / "demo_data").resolve()
    if bundled.exists():
        return bundled
    return (REPO_ROOT / "demo_data").resolve()


def normalize_database_url(raw: str) -> str:
    """Normalize Postgres URLs (e.g. Neon/Vercel postgres://) to SQLAlchemy psycopg3 dialect."""
    url = raw.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and "+psycopg" not in url and "+asyncpg" not in url:
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _resolve_database_url() -> str:
    for var in ("DATABASE_URL", "POSTGRES_URL", "POSTGRES_PRISMA_URL"):
        val = os.getenv(var, "").strip()
        if val:
            return normalize_database_url(val)
    return f"sqlite:///{(BACKEND_DIR / 'year_in_review.db').as_posix()}"


def _parse_cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,https://prompt-wars-submission-eight.vercel.app")
    return [o.strip() for o in raw.split(",") if o.strip()]


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite")
    database_url: str = field(default_factory=_resolve_database_url)
    demo_data_dir: Path = field(default_factory=_resolve_demo_dir)
    cors_origins: list[str] = field(default_factory=_parse_cors_origins)
    cors_origin_regex: str = field(default_factory=lambda: os.getenv("CORS_ORIGIN_REGEX", r"https://.*\.vercel\.app").strip())
    default_dataset_id: str = "default"
    min_gap_days: int = 21

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key != "your_gemini_api_key_here")


def get_settings() -> Settings:
    return Settings()
