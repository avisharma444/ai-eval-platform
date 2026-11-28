"""Which database the service uses, and refusing to fall back to SQLite where that would
silently lose data (Render's free instances have no persistent disk, ADR 0008)."""

import pytest

from app.persistence.database import database_url, make_engine, normalize_url


@pytest.mark.parametrize(("given", "expected"), [
    ("postgres://u:p@db.test/app", "postgresql+psycopg://u:p@db.test/app"),
    ("postgresql://u:p@db.test/app?sslmode=require",
     "postgresql+psycopg://u:p@db.test/app?sslmode=require"),
    ("postgresql+psycopg://u:p@db.test/app", "postgresql+psycopg://u:p@db.test/app"),
    ("sqlite:///./dev.db", "sqlite:///./dev.db"),
])
def test_postgres_urls_use_the_installed_psycopg_driver(given, expected):
    """Neon and Render hand out postgres:// or postgresql:// URLs; SQLAlchemy would read
    those as psycopg2, which is not installed."""
    assert normalize_url(given) == expected


def test_a_postgres_engine_is_built_with_psycopg():
    engine = make_engine("postgresql://u:p@db.test/app")  # no connection is opened

    assert engine.dialect.name == "postgresql" and engine.dialect.driver == "psycopg"


def test_database_url_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db.test/app")

    assert database_url() == "postgresql://u:p@db.test/app"


def test_locally_without_a_url_the_database_is_a_sqlite_file(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("RENDER", raising=False)

    assert database_url() == "sqlite:///./dev.db"


def test_on_render_a_missing_database_url_stops_the_service(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("RENDER", "true")

    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        database_url()
