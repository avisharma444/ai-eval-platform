"""Applications and runs (R-05).

A run evaluates one published dataset version against one registered application
under one certification policy. Lifecycle:

    QUEUED --execute_run--> RUNNING --> COMPLETED   (observations, results, metrics, decision)
                                    \\-> FAILED      (refused or crashed; reason, no decision)
    QUEUED / RUNNING --service restart--> INTERRUPTED (no results, no decision)

- `create_run` validates everything it can before anything is called and copies the
  application's configuration and the policy into the run.
- `execute_run` runs the unchanged core, then stores observations, check results,
  metrics and the decision in their own tables in one transaction. Nothing is stored
  for a half-finished run, so a run either has every result or none.
- The service runs in a single process (ADR 0001); `recover_interrupted_runs` at
  startup marks runs that process can no longer be executing. Render may restart a
  free service at any time (ADR 0008), so a run that was in flight must never look
  finished or certified.

Functions other than `execute_run` flush but never commit; the caller owns the
transaction. `execute_run` opens its own sessions because it runs in the background.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.certification import CertificationPolicy, certify, validate_policy
from app.core.enums import Verdict
from app.core.exceptions import CoreError, PolicyError, RunConfigurationError
from app.core.orchestrator import RunResult, RunSpec, available_metric_ids, run_evaluation
from app.core.registry import PluginRegistry
from app.persistence.database import utcnow
from app.persistence.models import (
    Application,
    CheckResultRecord,
    DecisionRecord,
    MetricRecord,
    ObservationRecord,
    Run,
    RunStatus,
)
from app.services import datasets
from app.services.errors import ConflictError, InvalidInputError, NotFoundError, ServiceError

logger = logging.getLogger(__name__)

# Configs are stored and shown by the open read API, so they must never hold a secret.
# A secret belongs in an environment variable on the evaluator, named by a `*_env` key
# whose value is an EVAL_TARGET_* variable name (the RAG connector accepts only those).
_SECRET_WORDS = {"token", "secret", "password", "passwd", "passphrase", "apikey",
                 "authorization", "auth", "bearer", "cookie", "credential", "credentials",
                 "private"}
_SECRET_PHRASES = ("api_key", "api-key", "access_key", "access-key", "private_key",
                   "client_secret")
_ENV_REFERENCE = re.compile(r"EVAL_TARGET_[A-Z0-9_]+")

WARMUP_TIMEOUT_S = 120.0  # a free Render instance takes about a minute to wake
WARMUP_RETRY_S = 5.0  # Render may answer 5xx at once while the instance boots
_MAX_HEALTH_JSON_BYTES = 64 * 1024
_BUILD_REVISION = re.compile(r"[0-9A-Za-z._-]{1,64}")

INTERRUPTED_REASON = (
    "interrupted: the service stopped before this run finished (for example a restart "
    "of the host); no results were stored and there is no decision. Start a new run."
)


# -- applications ---------------------------------------------------------------------


def _looks_like_secret_key(key: str) -> bool:
    lowered = key.lower()
    if any(phrase in lowered for phrase in _SECRET_PHRASES):
        return True
    return any(part in _SECRET_WORDS for part in re.split(r"[^a-z0-9]+", lowered))


def _looks_like_secret_value(value: str) -> bool:
    if value.lower().startswith(("bearer ", "basic ")):
        return True
    if "://" in value:
        try:
            parts = urlsplit(value)
        except ValueError:
            return False
        return bool(parts.username or parts.password)  # credentials in the URL
    return False


def _secret_locations(config: Any, path: str = "") -> list[str]:
    """Where a config would hold a secret. Names the location, never the value."""
    found: list[str] = []
    if isinstance(config, dict):
        for key, value in config.items():
            where = f"{path}.{key}" if path else str(key)
            if str(key).endswith("_env"):
                if not (isinstance(value, str) and _ENV_REFERENCE.fullmatch(value)):
                    found.append(f"{where} (must name an EVAL_TARGET_* variable)")
            elif _looks_like_secret_key(str(key)):
                found.append(where)
            else:
                found += _secret_locations(value, where)
    elif isinstance(config, list):
        for i, value in enumerate(config):
            found += _secret_locations(value, f"{path}[{i}]")
    elif isinstance(config, str) and _looks_like_secret_value(config):
        found.append(path or "value")
    return found


def _public_reason(exc: Exception) -> str:
    """failure_reason is shown by the open API. Messages written by this codebase are kept;
    anything else (database drivers, HTTP libraries) can carry SQL, parameters, hosts or
    credentials, so only its type is published and the rest goes to the server log."""
    if isinstance(exc, CoreError | ServiceError):
        return f"{type(exc).__name__}: {exc}"
    return f"{type(exc).__name__} (details in the server log)"


def register_application(
    session: Session,
    registry: PluginRegistry,
    *,
    name: str,
    plugin_id: str,
    connector_id: str,
    connector_config: dict[str, Any],
    check_ids: Sequence[str] | None = None,
    check_config: dict[str, dict[str, Any]] | None = None,
    description: str = "",
    warmup_url: str | None = None,
) -> Application:
    if not name.strip():
        raise InvalidInputError("an application needs a name")
    if session.scalar(select(Application.id).where(Application.name == name)) is not None:
        raise ConflictError(f"an application named '{name}' already exists")
    try:
        registry.connector(plugin_id, connector_id)
        checks = registry.checks(plugin_id, list(check_ids) if check_ids is not None else None)
    except CoreError as exc:
        raise InvalidInputError(str(exc)) from None
    unknown = sorted(set(check_config or {}) - {c.id for c in checks})
    if unknown:
        raise InvalidInputError(
            f"check_config names checks this application does not run: {unknown}")
    if warmup_url is not None:
        parts = urlsplit(warmup_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise InvalidInputError("warmup_url must be an http(s) URL")
        if parts.username or parts.password:
            raise InvalidInputError("warmup_url must not carry credentials")
    leaks = _secret_locations(connector_config) + _secret_locations(check_config or {})
    if leaks:
        raise InvalidInputError(
            f"config entries {leaks} look like secrets. Configs are stored and shown by the "
            "API; put the secret in an environment variable on the evaluator and name it "
            "with a '*_env' key whose value is an EVAL_TARGET_* variable name")
    application = Application(
        name=name, plugin_id=plugin_id, connector_id=connector_id,
        connector_config=connector_config,
        check_ids=list(check_ids) if check_ids is not None else None,
        check_config=check_config or {}, description=description, warmup_url=warmup_url)
    session.add(application)
    session.flush()
    return application


def get_application(session: Session, application_id: str) -> Application:
    application = session.get(Application, application_id)
    if application is None:
        raise NotFoundError(f"application '{application_id}' not found")
    return application


def list_applications(session: Session) -> list[Application]:
    return list(session.scalars(
        select(Application).order_by(Application.created_at, Application.id)))


# -- creating and executing runs --------------------------------------------------------


def create_run(
    session: Session,
    registry: PluginRegistry,
    *,
    application_id: str,
    dataset_version_id: str,
    policy: CertificationPolicy,
    seed: int = 0,
    concurrency: int = 4,
    timeout_s: float = 30.0,
) -> Run:
    """Validate and queue a run. Refuses drafts, plugin mismatches and policies that gate
    metrics the checks cannot produce, before any target is called."""
    application = get_application(session, application_id)
    version = datasets.get_version(session, dataset_version_id)
    datasets.cases_for_run(session, dataset_version_id)  # raises unless published
    if version.dataset.plugin_id != application.plugin_id:
        raise ConflictError(
            f"dataset '{version.dataset.name}' is for plugin '{version.dataset.plugin_id}', "
            f"but application '{application.name}' uses plugin '{application.plugin_id}'")
    try:
        checks = registry.checks(application.plugin_id, application.check_ids)
        validate_policy(policy, available_metric_ids(checks))
    except (PolicyError, CoreError) as exc:
        raise InvalidInputError(str(exc)) from None
    if concurrency < 1 or timeout_s <= 0:
        raise InvalidInputError("concurrency must be >= 1 and timeout_s > 0")
    run = Run(
        application_id=application.id, dataset_version_id=version.id,
        status=RunStatus.QUEUED, plugin_id=application.plugin_id,
        connector_id=application.connector_id,
        connector_config=dict(application.connector_config),
        check_ids=list(application.check_ids) if application.check_ids is not None else None,
        check_config=dict(application.check_config),
        policy=policy.model_dump(mode="json"), policy_checksum=policy.checksum,
        seed=seed, concurrency=concurrency, timeout_s=timeout_s,
        warmup_url=application.warmup_url)
    session.add(run)
    session.flush()
    return run


def _claim(factory: sessionmaker[Session], run_id: str) -> tuple[RunSpec, str | None] | None:
    """QUEUED -> RUNNING exactly once; the spec and warm-up URL. None if not runnable."""
    with factory() as session:
        claimed = session.execute(
            update(Run).where(Run.id == run_id, Run.status == RunStatus.QUEUED)
            .values(status=RunStatus.RUNNING, started_at=utcnow())
        ).rowcount
        session.commit()
        if not claimed:
            return None
        run = get_run(session, run_id)
        cases, checksum = datasets.cases_for_run(session, run.dataset_version_id)
        return RunSpec(
            run_id=run.id, plugin_id=run.plugin_id, connector_id=run.connector_id,
            connector_config=run.connector_config, check_ids=run.check_ids,
            check_config=run.check_config, cases=cases, dataset_checksum=checksum,
            seed=run.seed, concurrency=run.concurrency, timeout_s=run.timeout_s,
            evaluator_revision=os.environ.get("RENDER_GIT_COMMIT", "").strip() or None,
        ), run.warmup_url


async def _read_target_revision(reply: httpx.Response, remaining: float) -> str | None:
    """Read only bounded JSON health metadata from a successful response."""
    media_type = reply.headers.get("content-type", "").partition(";")[0].strip().lower()
    is_json = media_type == "application/json" or (
        media_type.startswith("application/") and media_type.endswith("+json")
    )
    encoding = reply.headers.get("content-encoding", "identity").strip().lower()
    if not reply.is_success or not is_json or encoding != "identity" or remaining <= 0:
        return None

    body = bytearray()
    try:
        async with asyncio.timeout(remaining):
            async for part in reply.aiter_bytes():
                if len(body) + len(part) > _MAX_HEALTH_JSON_BYTES:
                    return None
                body.extend(part)
        health = json.loads(body)
    except (httpx.HTTPError, TimeoutError, ValueError, RecursionError):
        # Headers established liveness. An unreadable body supplies no build metadata.
        return None

    build = health.get("build") if isinstance(health, dict) else None
    revision = build.get("revision") if isinstance(build, dict) else None
    if isinstance(revision, str) and revision != "unknown" and _BUILD_REVISION.fullmatch(revision):
        return revision
    return None


async def _warm_up(factory: sessionmaker[Session], run_id: str, url: str,
                   transport: httpx.AsyncBaseTransport | None) -> str | None:
    """GET the warm-up URL before the timed calls, so a sleeping target's start-up is not
    measured as its latency or turned into timeouts. A server error or a failed
    connection is retried until WARMUP_TIMEOUT_S: Render answers 502 at once while a
    sleeping instance boots. Any other reply means the target is awake. The outcome is
    stored on the run either way; a failed warm-up does not stop the run, whose cases
    then show what the target really did. Return any valid build revision it reported."""
    start = time.perf_counter()
    status, error, attempts = None, None, 0
    target_revision = None
    async with httpx.AsyncClient(transport=transport,
                                 headers={"Accept-Encoding": "identity"}) as client:
        while True:
            attempts += 1
            remaining = WARMUP_TIMEOUT_S - (time.perf_counter() - start)
            try:
                async with client.stream("GET", url, timeout=max(remaining, 1.0)) as reply:
                    status, error = reply.status_code, None
                    target_revision = await _read_target_revision(
                        reply, WARMUP_TIMEOUT_S - (time.perf_counter() - start),
                    )
            except httpx.HTTPError as exc:
                status, error = None, type(exc).__name__
                target_revision = None
            if status is not None and status < 500:
                break
            if time.perf_counter() - start + WARMUP_RETRY_S >= WARMUP_TIMEOUT_S:
                break
            await asyncio.sleep(WARMUP_RETRY_S)
    outcome = {"url": url, "status_code": status, "error": error, "attempts": attempts,
               "seconds": round(time.perf_counter() - start, 3),
               "target_revision": target_revision}
    with factory() as session:
        session.execute(update(Run).where(Run.id == run_id).values(warmup=outcome)
                        .execution_options(synchronize_session=False))
        session.commit()
    return target_revision


def _still_running(run_id: str):
    """Compare-and-set: a run finishes only if it is still RUNNING. If another process
    marked it INTERRUPTED meanwhile, that status stands (and its exit code stays 1)."""
    return (update(Run).where(Run.id == run_id, Run.status == RunStatus.RUNNING)
            .execution_options(synchronize_session=False))


def _finish_failed(factory: sessionmaker[Session], run_id: str, reason: str) -> None:
    try:
        with factory() as session:
            done = session.execute(_still_running(run_id).values(
                status=RunStatus.FAILED, failure_reason=reason, finished_at=utcnow())).rowcount
            session.commit()
        if not done:
            logger.warning("run %s was no longer RUNNING; failure not recorded: %s",
                           run_id, reason)
    except Exception:
        logger.exception("could not record the failure of run %s (%s)", run_id, reason)


def _store(factory: sessionmaker[Session], run_id: str, result: RunResult) -> None:
    """Store everything in one transaction, or nothing."""
    with factory() as session:
        run = get_run(session, run_id)
        decision = certify(result.metrics, CertificationPolicy.model_validate(run.policy))
        finished = session.execute(_still_running(run_id).values(
            status=RunStatus.COMPLETED, finished_at=utcnow(), failure_reason=None,
            manifest=result.manifest.model_dump(mode="json"))).rowcount
        if not finished:
            session.rollback()
            logger.warning("run %s was no longer RUNNING when it finished (interrupted by "
                           "another process?); its results were discarded", run_id)
            return
        session.add_all(
            ObservationRecord(run_id=run_id, position=i, case_key=o.case_id,
                              payload=o.payload, latency_ms=o.latency_ms, error=o.error,
                              meta=o.metadata)
            for i, o in enumerate(result.observations))
        session.add_all(
            CheckResultRecord(
                run_id=run_id, position=i, check_id=r.check_id, case_key=r.case_id,
                verdict=r.verdict, score=r.score,
                interval=r.interval.model_dump(mode="json") if r.interval else None,
                reason=r.reason, evidence=r.evidence, observation_ref=r.observation_ref)
            for i, r in enumerate(result.results))
        session.add_all(
            MetricRecord(run_id=run_id, position=i, metric_id=m.metric_id, status=m.status,
                         value=m.value, data=m.model_dump(mode="json"))
            for i, m in enumerate(result.metrics.values()))
        session.add(DecisionRecord(
            run_id=run_id, status=decision.status, policy_name=decision.policy_name,
            policy_version=decision.policy_version, policy_checksum=decision.policy_checksum,
            gates=[g.model_dump(mode="json") for g in decision.gates],
            reasons=decision.reasons))
        session.commit()


async def execute_run(factory: sessionmaker[Session], registry: PluginRegistry,
                      run_id: str, *,
                      http_transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Execute a queued run and store everything it produced. A run that is not QUEUED
    is left alone, so a run executes at most once."""
    try:
        claimed = _claim(factory, run_id)
        if claimed is None:
            return
        spec, warmup_url = claimed
        if warmup_url:
            target_revision = await _warm_up(factory, run_id, warmup_url, http_transport)
            spec = spec.model_copy(update={"target_revision": target_revision})
        result = await run_evaluation(spec, registry)
        _store(factory, run_id, result)
    except RunConfigurationError as exc:  # e.g. checksum mismatch: refused before any call
        _finish_failed(factory, run_id, f"refused before any target call: {exc}")
    except Exception as exc:
        logger.exception("run %s failed", run_id)
        _finish_failed(factory, run_id, _public_reason(exc))


def recover_interrupted_runs(session: Session) -> list[str]:
    """At startup: runs this process is not executing are marked INTERRUPTED. One
    conditional UPDATE, so a run that completes concurrently is never overwritten."""
    marked = list(session.execute(
        update(Run).where(Run.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]))
        .values(status=RunStatus.INTERRUPTED, failure_reason=INTERRUPTED_REASON,
                finished_at=utcnow())
        .returning(Run.id)
        .execution_options(synchronize_session=False)).scalars())
    for obj in list(session.identity_map.values()):  # reload any copies this session holds
        if isinstance(obj, Run) and obj.id in marked:
            session.expire(obj)
    return marked


# -- reading runs ---------------------------------------------------------------------


def get_run(session: Session, run_id: str) -> Run:
    run = session.get(Run, run_id)
    if run is None:
        raise NotFoundError(f"run '{run_id}' not found")
    return run


def list_runs(session: Session, *, application_id: str | None = None,
              limit: int = 50) -> list[Run]:
    query = select(Run).order_by(Run.created_at.desc(), Run.id).limit(limit)
    if application_id is not None:
        query = query.where(Run.application_id == application_id)
    return list(session.scalars(query))


def run_results(session: Session, run_id: str, *, verdicts: Sequence[Verdict] | None = None,
                check_id: str | None = None,
                case_key: str | None = None) -> list[CheckResultRecord]:
    get_run(session, run_id)
    query = (select(CheckResultRecord).where(CheckResultRecord.run_id == run_id)
             .order_by(CheckResultRecord.position))
    if verdicts:
        query = query.where(CheckResultRecord.verdict.in_(list(verdicts)))
    if check_id is not None:
        query = query.where(CheckResultRecord.check_id == check_id)
    if case_key is not None:
        query = query.where(CheckResultRecord.case_key == case_key)
    return list(session.scalars(query))


def get_observation(session: Session, run_id: str, case_key: str) -> ObservationRecord:
    get_run(session, run_id)
    observation = session.scalar(select(ObservationRecord).where(
        ObservationRecord.run_id == run_id, ObservationRecord.case_key == case_key))
    if observation is None:
        raise NotFoundError(f"run '{run_id}' has no observation for case '{case_key}'")
    return observation
