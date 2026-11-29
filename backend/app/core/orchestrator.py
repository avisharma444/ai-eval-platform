"""Evaluation orchestrator.

Responsible for execution and error isolation only:

1. validate and freeze the run configuration,
2. call the connector once per case (bounded concurrency, timeout, core-measured latency),
3. run case-level checks on each observation and run-level checks on all of them,
4. aggregate into metrics.

It defines no metric and contains no application-specific logic. Any exception
raised by plugin code becomes an ERROR, so one bad case or check never sinks a run.
Certification is a separate step (`app.core.certification.certify`).
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from copy import deepcopy
from typing import Any

from pydantic import BaseModel, Field

from app.core.aggregation import MetricResult, aggregate
from app.core.contracts import (
    CaseCheck,
    CaseContext,
    Check,
    CheckResult,
    Connector,
    ConnectorOutput,
    Observation,
    RunContext,
    TestCase,
)
from app.core.enums import Aggregation, Verdict
from app.core.exceptions import RunConfigurationError
from app.core.hashing import dataset_checksum, sha256_of
from app.core.registry import RESERVED_METRIC_IDS, PluginRegistry

# 0.3.0: evidence isolation (AUD-006), finite gate bounds (AUD-007), policy scope,
# and manifest build revisions (AUD-008).
CORE_VERSION = "0.3.0"


class RunSpec(BaseModel):
    """Everything needed to execute one run. Frozen before execution starts."""

    run_id: str
    plugin_id: str
    connector_id: str
    connector_config: dict[str, Any] = Field(default_factory=dict)
    check_ids: list[str] | None = None  # None = every check the plugin provides
    check_config: dict[str, dict[str, Any]] = Field(default_factory=dict)
    cases: list[TestCase]
    dataset_checksum: str | None = None  # verified against `cases` when given
    seed: int = 0
    concurrency: int = Field(default=4, ge=1)
    timeout_s: float = Field(default=30.0, gt=0)
    evaluator_revision: str | None = None
    target_revision: str | None = None


class RunManifest(BaseModel):
    """What exactly was evaluated and how: the reproducibility record of a run."""

    run_id: str
    core_version: str
    plugin_id: str
    plugin_version: str
    connector_id: str
    connector_version: str
    check_versions: dict[str, str]
    dataset_checksum: str
    case_count: int
    connector_config_checksum: str
    check_config_checksum: str
    seed: int
    evaluator_revision: str | None = None
    target_revision: str | None = None


class RunResult(BaseModel):
    manifest: RunManifest
    observations: list[Observation]
    results: list[CheckResult]
    metrics: dict[str, MetricResult]


def available_metric_ids(checks: Sequence[Check]) -> list[str]:
    """Metric ids a run with these checks will produce (for validating a policy up front)."""
    return [c.id for c in checks] + sorted(RESERVED_METRIC_IDS)


# ---------------------------------------------------------------------------
# Execution with error isolation
# ---------------------------------------------------------------------------


def _describe_exception(exc: BaseException) -> str:
    message = str(exc).strip()
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


async def _observe(
    connector: Connector, case: TestCase, config: dict[str, Any], timeout_s: float,
    gate: asyncio.Semaphore,
) -> Observation:
    async with gate:
        connector_case = case.model_copy(deep=True)
        connector_config = deepcopy(config)
        start = time.perf_counter()
        try:
            async with asyncio.timeout(timeout_s):
                output = await connector.execute(connector_case, connector_config)
            latency_ms = (time.perf_counter() - start) * 1000
            if not isinstance(output, ConnectorOutput):
                return Observation(case_id=case.id, payload=None, latency_ms=latency_ms,
                                   error=f"ContractViolation: connector returned "
                                         f"{type(output).__name__}, expected ConnectorOutput")
            # Capture only JSON data, even if a connector returned custom containers.
            encoded = json.dumps((output.payload, output.metadata), allow_nan=False)
            payload, metadata = json.loads(encoded)
            return Observation(case_id=case.id, payload=payload, latency_ms=latency_ms,
                               metadata=metadata)
        except TimeoutError:
            return Observation(case_id=case.id, payload=None, latency_ms=None,
                               error=f"TimeoutError: no response within {timeout_s:g}s")
        except Exception as exc:  # plugin failure -> recorded, never raised
            return Observation(case_id=case.id, payload=None,
                               latency_ms=(time.perf_counter() - start) * 1000,
                               error=_describe_exception(exc))


def _error(check: Check, case_id: str | None, reason: str, ref: str | None) -> CheckResult:
    return CheckResult(check_id=check.id, case_id=case_id, verdict=Verdict.ERROR,
                       reason=reason, observation_ref=ref)


def _contract_problem(check: Check, result: Any, case_id: str | None) -> str | None:
    if not isinstance(result, CheckResult):
        return f"returned {type(result).__name__}, expected CheckResult"
    if result.check_id != check.id:
        return f"returned check_id '{result.check_id}', expected '{check.id}'"
    if result.case_id != case_id:
        return f"returned case_id '{result.case_id}', expected '{case_id}'"
    if (isinstance(check, CaseCheck) and check.aggregation is Aggregation.MEAN_SCORE
            and result.verdict in (Verdict.PASS, Verdict.FAIL) and result.score is None):
        return "a MEAN_SCORE check must return a score with PASS/FAIL"
    return None


async def _evaluate_case(check: CaseCheck, case: TestCase, obs: Observation,
                         config: dict[str, Any]) -> CheckResult:
    ref = f"observation:{case.id}"
    if not obs.ok:
        return _error(check, case.id, f"not evaluated: the connector failed ({obs.error})", ref)
    try:
        context = CaseContext(case=case, observation=obs, check_config=config)
        result = await check.evaluate(context.model_copy(deep=True))
    except Exception as exc:
        return _error(check, case.id, f"check raised {_describe_exception(exc)}", ref)
    problem = _contract_problem(check, result, case.id)
    if problem:
        return _error(check, case.id, f"check broke its contract: {problem}", ref)
    return result.model_copy(update={"observation_ref": ref})


async def _evaluate_run(check: Check, context: RunContext) -> CheckResult:
    ref = "observations:*"
    try:
        result = await check.evaluate(context.model_copy(deep=True))  # type: ignore[arg-type]
    except Exception as exc:
        return _error(check, None, f"check raised {_describe_exception(exc)}", ref)
    problem = _contract_problem(check, result, None)
    if problem:
        return _error(check, None, f"check broke its contract: {problem}", ref)
    return result.model_copy(update={"observation_ref": result.observation_ref or ref})


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _freeze(spec: RunSpec, registry: PluginRegistry) -> tuple[Connector, list[Check], RunManifest]:
    if not spec.cases:
        raise RunConfigurationError("a run needs at least one test case")
    try:
        checksum = dataset_checksum(spec.cases)
    except ValueError as exc:
        raise RunConfigurationError(str(exc)) from None
    if spec.dataset_checksum is not None and spec.dataset_checksum != checksum:
        raise RunConfigurationError(
            f"dataset checksum mismatch: expected {spec.dataset_checksum}, cases hash to {checksum}"
        )
    plugin = registry.plugin(spec.plugin_id)
    connector = registry.connector(spec.plugin_id, spec.connector_id)
    checks = registry.checks(spec.plugin_id, spec.check_ids)
    unknown_config = set(spec.check_config) - {c.id for c in checks}
    if unknown_config:
        raise RunConfigurationError(
            f"config given for checks not in this run: {sorted(unknown_config)}"
        )
    manifest = RunManifest(
        run_id=spec.run_id,
        core_version=CORE_VERSION,
        plugin_id=plugin.id,
        plugin_version=plugin.version,
        connector_id=connector.id,
        connector_version=connector.version,
        check_versions={c.id: c.version for c in checks},
        dataset_checksum=checksum,
        case_count=len(spec.cases),
        connector_config_checksum=sha256_of(spec.connector_config),
        check_config_checksum=sha256_of(spec.check_config),
        seed=spec.seed,
        evaluator_revision=spec.evaluator_revision,
        target_revision=spec.target_revision,
    )
    return connector, checks, manifest


async def run_evaluation(spec: RunSpec, registry: PluginRegistry) -> RunResult:
    """Execute a run. Raises only for invalid configuration, before any target call."""
    # Serialize the Pydantic containers before hashing to detach caller-owned data.
    spec = RunSpec.model_validate(spec.model_dump())
    connector, checks, manifest = _freeze(spec, registry)

    gate = asyncio.Semaphore(spec.concurrency)
    observations = list(await asyncio.gather(*(
        _observe(connector, case, spec.connector_config, spec.timeout_s, gate)
        for case in spec.cases
    )))

    case_checks = [c for c in checks if isinstance(c, CaseCheck)]
    results: list[CheckResult] = []
    for case, obs in zip(spec.cases, observations, strict=True):
        for check in case_checks:
            results.append(
                await _evaluate_case(check, case, obs, spec.check_config.get(check.id, {}))
            )

    for check in checks:
        if isinstance(check, CaseCheck):
            continue
        context = RunContext(cases=tuple(spec.cases), observations=tuple(observations),
                             check_config=spec.check_config.get(check.id, {}), seed=spec.seed)
        results.append(await _evaluate_run(check, context))

    metrics = aggregate(checks, results, observations, seed=spec.seed)
    return RunResult(manifest=manifest, observations=observations, results=results,
                     metrics=metrics)
