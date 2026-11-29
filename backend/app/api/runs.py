"""Applications and runs over HTTP.

`POST /runs` validates and queues a run, answers 202, and the run executes in the
background in this process. `GET /runs/{id}/report` lists every failing or errored
result with its reason and a link to the observation it was computed from (R-12: two
clicks from the report to the cause).
"""

from __future__ import annotations

from collections import Counter
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.main import OPERATOR, DbSession
from app.core.enums import CertificationStatus, Verdict
from app.persistence.models import (
    Application,
    CheckResultRecord,
    DecisionRecord,
    ObservationRecord,
    Run,
    RunStatus,
)
from app.services import runs
from app.services.errors import InvalidInputError

router = APIRouter(tags=["runs"])

_FINISHED_WITHOUT_DECISION = (RunStatus.FAILED, RunStatus.INTERRUPTED)


STRICT = ConfigDict(extra="forbid")
INT32_MAX = 2**31 - 1  # runs.seed is a 4-byte integer on PostgreSQL


class ApplicationIn(BaseModel):
    model_config = STRICT
    name: str = Field(min_length=1, max_length=200)
    plugin_id: str = Field(min_length=1, max_length=100)
    connector_id: str = Field(min_length=1, max_length=100)
    connector_config: dict[str, Any] = Field(default_factory=dict)
    check_ids: list[str] | None = None
    check_config: dict[str, dict[str, Any]] = Field(default_factory=dict)
    description: str = ""
    warmup_url: str | None = Field(default=None, max_length=500)


class RunIn(BaseModel):
    model_config = STRICT
    application_id: str = Field(max_length=32)
    dataset_version_id: str = Field(max_length=32)
    policy: str = Field(max_length=200)
    seed: int = Field(default=0, ge=0, le=INT32_MAX)
    concurrency: int = Field(default=4, ge=1, le=16)
    timeout_s: float = Field(default=30.0, gt=0, le=300)


def application_json(application: Application) -> dict:
    return {"id": application.id, "name": application.name,
            "plugin_id": application.plugin_id, "connector_id": application.connector_id,
            "connector_config": application.connector_config,
            "check_ids": application.check_ids, "check_config": application.check_config,
            "warmup_url": application.warmup_url, "description": application.description,
            "created_at": application.created_at}


def decision_json(decision: DecisionRecord | None) -> dict | None:
    if decision is None:
        return None
    return {"status": decision.status,
            "exit_code": 0 if decision.status is CertificationStatus.CERTIFIED else 1,
            "policy": {"name": decision.policy_name, "version": decision.policy_version,
                       "checksum": decision.policy_checksum},
            "gates": decision.gates, "reasons": decision.reasons}


def exit_code(run: Run) -> int | None:
    """0 certified, 1 anything else that is final; None while the run is not finished."""
    if run.decision is not None:
        return 0 if run.decision.status is CertificationStatus.CERTIFIED else 1
    return 1 if run.status in _FINISHED_WITHOUT_DECISION else None


def run_json(run: Run, *, detail: bool = True) -> dict:
    version = run.dataset_version
    body = {
        "id": run.id, "status": run.status, "exit_code": exit_code(run),
        "application": {"id": run.application_id, "name": run.application.name},
        "dataset": {"version_id": version.id, "dataset_id": version.dataset_id,
                    "name": version.dataset.name, "number": version.number,
                    "checksum": version.checksum},
        "policy": {"name": run.policy["name"], "version": run.policy["version"],
                   "checksum": run.policy_checksum, "scope": run.policy.get("scope")},
        "created_at": run.created_at, "started_at": run.started_at,
        "finished_at": run.finished_at, "failure_reason": run.failure_reason,
        "decision": decision_json(run.decision),
    }
    if detail:
        body |= {"plugin_id": run.plugin_id, "connector_id": run.connector_id,
                 "connector_config": run.connector_config, "check_ids": run.check_ids,
                 "check_config": run.check_config, "policy_snapshot": run.policy,
                 "seed": run.seed, "concurrency": run.concurrency, "timeout_s": run.timeout_s,
                 "warmup": run.warmup, "manifest": run.manifest,
                 "metrics": [m.data for m in run.metrics]}
    return body


def observation_url(run_id: str, case_key: str | None) -> str | None:
    return f"/runs/{run_id}/observations/{case_key}" if case_key is not None else None


def result_json(result: CheckResultRecord) -> dict:
    return {"check_id": result.check_id, "case_key": result.case_key,
            "verdict": result.verdict, "score": result.score, "interval": result.interval,
            "reason": result.reason, "evidence": result.evidence,
            "observation_ref": result.observation_ref,
            "observation_url": observation_url(result.run_id, result.case_key)}


def observation_json(observation: ObservationRecord) -> dict:
    return {"run_id": observation.run_id, "case_key": observation.case_key,
            "position": observation.position, "payload": observation.payload,
            "latency_ms": observation.latency_ms, "error": observation.error,
            "metadata": observation.meta}


# -- applications -------------------------------------------------------------------


@router.get("/applications")
def list_applications(session: DbSession) -> list[dict]:
    return [application_json(a) for a in runs.list_applications(session)]


@router.post("/applications", status_code=201, dependencies=OPERATOR)
def register_application(body: ApplicationIn, request: Request,
                         session: DbSession) -> dict:
    application = runs.register_application(
        session, request.app.state.registry, name=body.name, plugin_id=body.plugin_id,
        connector_id=body.connector_id, connector_config=body.connector_config,
        check_ids=body.check_ids, check_config=body.check_config,
        description=body.description, warmup_url=body.warmup_url)
    session.commit()
    return application_json(application)


@router.get("/applications/{application_id}")
def get_application(application_id: str, session: DbSession) -> dict:
    return application_json(runs.get_application(session, application_id))


# -- runs -----------------------------------------------------------------------------


@router.post("/runs", status_code=202, dependencies=OPERATOR)
def start_run(body: RunIn, request: Request, background: BackgroundTasks,
              session: DbSession) -> dict:
    policies = request.app.state.policies
    if body.policy not in policies:
        raise InvalidInputError(
            f"unknown policy '{body.policy}'; available: {', '.join(sorted(policies)) or 'none'}")
    registry = request.app.state.registry
    run = runs.create_run(session, registry, application_id=body.application_id,
                          dataset_version_id=body.dataset_version_id,
                          policy=policies[body.policy], seed=body.seed,
                          concurrency=body.concurrency, timeout_s=body.timeout_s)
    session.commit()
    background.add_task(runs.execute_run, request.app.state.session_factory, registry, run.id,
                        http_transport=request.app.state.http_transport)
    return run_json(run, detail=False)


@router.get("/runs")
def list_runs(session: DbSession, application_id: str | None = None,
              limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict]:
    return [run_json(r, detail=False)
            for r in runs.list_runs(session, application_id=application_id, limit=limit)]


@router.get("/runs/{run_id}")
def get_run(run_id: str, session: DbSession) -> dict:
    return run_json(runs.get_run(session, run_id))


@router.get("/runs/{run_id}/results")
def list_results(run_id: str, session: DbSession,
                 verdict: Annotated[list[Verdict] | None, Query()] = None,
                 check_id: str | None = None, case_key: str | None = None) -> list[dict]:
    return [result_json(r) for r in runs.run_results(session, run_id, verdicts=verdict,
                                                     check_id=check_id, case_key=case_key)]


@router.get("/runs/{run_id}/observations/{case_key}")
def get_observation(run_id: str, case_key: str, session: DbSession
                    ) -> dict:
    return observation_json(runs.get_observation(session, run_id, case_key))


@router.get("/runs/{run_id}/report")
def report(run_id: str, session: DbSession) -> dict:
    """Decision, gates and metrics first; then every failing or errored result, each with
    its reason and a link to the observation behind it."""
    run = runs.get_run(session, run_id)
    failures = runs.run_results(session, run_id, verdicts=[Verdict.FAIL, Verdict.ERROR])
    counts = Counter(r.verdict.value for r in run.results)
    return {"run": run_json(run, detail=False),
            "complete": run.status is RunStatus.COMPLETED,
            "decision": decision_json(run.decision), "warmup": run.warmup,
            "manifest": run.manifest,
            "metrics": [m.data for m in run.metrics],
            "verdict_counts": {v.value: counts.get(v.value, 0) for v in Verdict},
            "failures": [result_json(r) for r in failures]}
