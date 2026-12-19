"""Unit tests for serverless configuration, Postgres URL normalization, and read-only cache fallback."""

from __future__ import annotations

from app.config import normalize_database_url
from app import llm


def test_normalize_database_url():
    assert (
        normalize_database_url("postgres://user:pw@host/db?sslmode=require")
        == "postgresql+psycopg://user:pw@host/db?sslmode=require"
    )
    assert (
        normalize_database_url("postgresql://user:pw@host/db")
        == "postgresql+psycopg://user:pw@host/db"
    )
    assert (
        normalize_database_url("postgresql+psycopg://user:pw@host/db")
        == "postgresql+psycopg://user:pw@host/db"
    )
    assert normalize_database_url("sqlite:///./local.db") == "sqlite:///./local.db"


def test_cache_reads_bundled_and_tmp_overlay(tmp_path, monkeypatch):
    bundled = tmp_path / "bundled_cache.json"
    overlay = tmp_path / "tmp_cache.json"
    bundled.write_text('{"k1": {"value": {"v": 1}}}', encoding="utf-8")
    overlay.write_text('{"k2": {"value": {"v": 2}}}', encoding="utf-8")

    monkeypatch.setattr(llm, "LLM_CACHE_PATH", bundled)
    monkeypatch.setattr(llm, "TMP_LLM_CACHE_PATH", overlay)

    merged = llm._read_cache()
    assert merged["k1"]["value"]["v"] == 1
    assert merged["k2"]["value"]["v"] == 2

    # On serverless mode, new writes go to /tmp overlay, never mutating bundled file
    monkeypatch.setenv("VERCEL", "1")
    llm._write_cache_entry("k3", {"value": {"v": 3}})
    assert "k3" not in bundled.read_text(encoding="utf-8")
    assert "k3" in overlay.read_text(encoding="utf-8")
