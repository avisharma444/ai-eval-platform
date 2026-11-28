"""Engine, session factory and shared column types.

Portable across SQLite (local tests) and PostgreSQL (deployment): JSON columns
become JSONB on PostgreSQL.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Engine, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

JSONType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC)


DEFAULT_SQLITE_URL = "sqlite:///./dev.db"


def database_url() -> str:
    """DATABASE_URL, else a local SQLite file. On Render (which always sets RENDER=true)
    there is no fallback: the instance disk is not persistent, so a SQLite file there
    would silently lose every run (ADR 0008)."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return url
    if os.environ.get("RENDER"):
        raise RuntimeError("DATABASE_URL is not set. On Render the service needs its "
                           "PostgreSQL URL (Neon); see docs/DEPLOYMENT.md")
    return DEFAULT_SQLITE_URL


def normalize_url(url: str) -> str:
    """postgres:// and postgresql:// (as Neon and Render print them) -> psycopg 3, the
    driver this package installs. SQLAlchemy would otherwise look for psycopg2."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str, *, echo: bool = False) -> Engine:
    url = normalize_url(url)
    if url.startswith("sqlite"):
        kwargs: dict = {"connect_args": {"check_same_thread": False}}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool  # one shared in-memory database
        engine = create_engine(url, echo=echo, **kwargs)

        @event.listens_for(engine, "connect")
        def _sqlite_foreign_keys(dbapi_connection, _record):  # pragma: no cover - trivial
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    return create_engine(url, echo=echo, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)
