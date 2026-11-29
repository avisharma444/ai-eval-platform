"""FastAPI application: the evaluation service's HTTP API.

    uvicorn --factory app.api.main:create_app

Configuration (environment):
    DATABASE_URL        database URL (postgres:// URLs use psycopg 3). Default: a local
                        SQLite file, except on Render, where it is required. The schema
                        comes from Alembic: run `alembic upgrade head` before starting.
    EVAL_API_KEY        operator key. When set, every write needs
                        "Authorization: Bearer <key>" (401 otherwise). Reads stay open so a
                        reviewer can follow a report. Set but blank is a startup error.
    EVAL_POLICIES_DIR   certification policies (default: configs/policies in the repo)
    EVAL_CORS_ORIGINS   origins allowed to call the API from a browser (comma-separated,
                        or *), for the dashboard. Not an access control: writes still need
                        the operator key, which is a bearer header, never a cookie.
    EVAL_TARGET_*       bearer tokens of protected targets, named by `auth_token_env` in an
                        application's connector config; never stored or shown. Each needs
                        <name>_URL, the only URL prefix the token is sent to.

Run in one process (ADR 0001): at startup every run still QUEUED or RUNNING is marked
INTERRUPTED, because no other process can be executing it.
"""

from __future__ import annotations

import hmac
import logging
import os
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.certification import CertificationPolicy
from app.core.registry import PluginRegistry
from app.persistence import models  # noqa: F401  (registers tables)
from app.persistence.database import database_url, make_engine, make_session_factory
from app.persistence.guards import ImmutableRecordError, install_guards
from app.plugins import build_registry
from app.services import runs
from app.services.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PreconditionRequiredError,
    StaleReviewError,
)
from app.services.policies import DEFAULT_POLICY_DIR, load_policies

logger = logging.getLogger(__name__)
# 0.2.0: a review must send the content_sha256 it reviewed (428 / 409; ADR 0011)
API_VERSION = "0.2.0"


def _api_key(explicit: str | None) -> str | None:
    key = explicit if explicit is not None else os.environ.get("EVAL_API_KEY")
    if key is None:
        return None
    if not key.strip():
        raise RuntimeError("EVAL_API_KEY is set but blank; unset it or give it a value")
    return key.strip()


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


# scope="function": the session closes when the endpoint returns, not after the
# background run that POST /runs schedules (which opens its own sessions)
DbSession = Annotated[Session, Depends(get_session, scope="function")]


def require_operator(request: Request,
                     authorization: Annotated[str | None, Header()] = None) -> None:
    key = request.app.state.api_key
    if key is None:
        return
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(supplied.strip().encode(),
                                                              key.encode()):
        raise HTTPException(status_code=401, detail="missing or invalid operator key",
                            headers={"WWW-Authenticate": "Bearer"})


OPERATOR = [Depends(require_operator)]


def create_app(
    *,
    engine: Engine | None = None,
    registry: PluginRegistry | None = None,
    policies: dict[str, CertificationPolicy] | None = None,
    api_key: str | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,  # tests: fake warm-up target
    cors_origins: list[str] | None = None,
) -> FastAPI:
    engine = engine or make_engine(database_url())
    registry = registry or build_registry()
    if policies is None:
        policies = load_policies(Path(os.environ.get("EVAL_POLICIES_DIR", DEFAULT_POLICY_DIR)))
    key = _api_key(api_key)
    if key is None:
        # only tokens with a value: an empty one is never sent, and `make` exports
        # undefined variables as empty strings
        tokens = sorted(name for name, value in os.environ.items()
                        if name.startswith("EVAL_TARGET_") and not name.endswith("_URL")
                        and value.strip())
        if tokens:
            raise RuntimeError(
                f"{', '.join(tokens)} set but EVAL_API_KEY is not: with writes open, anyone "
                "who can reach the API could register their own URL with auth_token_env and "
                "receive that token. Set EVAL_API_KEY.")
    factory = make_session_factory(engine)
    install_guards()  # published datasets stay immutable (idempotent)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with factory() as session:
            interrupted = runs.recover_interrupted_runs(session)
            session.commit()
        if interrupted:
            logger.warning("marked %d unfinished run(s) INTERRUPTED: %s", len(interrupted),
                           ", ".join(interrupted))
        yield

    app = FastAPI(title="AI evaluation and certification service", version=API_VERSION,
                  lifespan=lifespan)
    app.state.session_factory = factory
    app.state.registry = registry
    app.state.policies = policies
    app.state.api_key = key
    app.state.http_transport = http_transport

    if cors_origins is None:
        cors_origins = [o.strip() for o in os.environ.get("EVAL_CORS_ORIGINS", "").split(",")
                        if o.strip()]
    if cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=cors_origins, allow_credentials=False,
                           allow_methods=["GET", "POST", "PATCH", "DELETE"],
                           allow_headers=["Authorization", "Content-Type"])

    for error, status in [(NotFoundError, 404), (ConflictError, 409),
                          (ImmutableRecordError, 409), (InvalidInputError, 422),
                          (PreconditionRequiredError, 428)]:
        app.add_exception_handler(error, _handler(status))
    app.add_exception_handler(StaleReviewError, _stale_review)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": API_VERSION,
                "build": {"revision": os.environ.get("RENDER_GIT_COMMIT", "").strip() or "unknown"},
                "writes": "operator key required" if key else "open (no EVAL_API_KEY set)",
                "plugins": [p["id"] for p in registry.describe()],
                "policies": sorted(policies),
                "targets": _target_tokens()}

    @app.get("/plugins")
    def plugins() -> list[dict]:
        return registry.describe()

    @app.get("/policies")
    def list_policies() -> list[dict]:
        return [{**p.model_dump(mode="json"), "checksum": p.checksum}
                for p in policies.values()]

    from app.api import datasets as dataset_routes
    from app.api import runs as run_routes

    app.include_router(dataset_routes.router)
    app.include_router(run_routes.router)
    return app


def _target_tokens() -> list[dict]:
    """Which target tokens this process holds and where each may be sent; never a value.
    Lets an operator confirm a token arrived (e.g. through Render's fromService)."""
    names = sorted(n for n in os.environ
                   if n.startswith("EVAL_TARGET_") and not n.endswith("_URL"))
    return [{"token_env": n, "token_set": bool(os.environ[n].strip()),
             "allowed_url": os.environ.get(f"{n}_URL") or None} for n in names]


def _handler(status: int):
    async def handle(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status, content={"detail": str(exc)})
    return handle


async def _stale_review(_request: Request, exc: StaleReviewError) -> JSONResponse:
    """409 with the current digest, so the dashboard can show what changed."""
    return JSONResponse(status_code=409, content={"detail": str(exc),
                                                  "content_sha256": exc.current_sha256})
