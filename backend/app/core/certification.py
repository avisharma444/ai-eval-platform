"""Certification engine.

Consumes metrics and a policy; knows nothing about what any metric means and
nothing about how the run was executed. The evaluator decides what happened;
this module decides whether that is acceptable.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

from pydantic import BaseModel, Field, model_validator

from app.core.aggregation import MetricResult
from app.core.contracts import Interval
from app.core.enums import CertificationStatus, GateStatus, Verdict
from app.core.exceptions import PolicyError
from app.core.hashing import sha256_of


class Gate(BaseModel):
    metric: str
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _has_bound(self) -> Gate:
        for name, value in (("min", self.min), ("max", self.max)):
            if value is not None and not math.isfinite(value):
                raise ValueError(f"gate on '{self.metric}': {name} must be finite")
        if self.min is None and self.max is None:
            raise ValueError(f"gate on '{self.metric}' needs a min or a max")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError(f"gate on '{self.metric}' has min > max")
        return self

    def describe(self) -> str:
        parts = []
        if self.min is not None:
            parts.append(f">= {self.min:g}")
        if self.max is not None:
            parts.append(f"<= {self.max:g}")
        return " and ".join(parts)


class CertificationPolicy(BaseModel):
    name: str
    version: str = "1"
    gates: list[Gate] = Field(min_length=1)
    max_error_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    scope: str | None = None

    @model_validator(mode="after")
    def _unique_metrics(self) -> CertificationPolicy:
        metrics = [g.metric for g in self.gates]
        if len(metrics) != len(set(metrics)):
            raise ValueError("a policy may gate each metric only once")
        return self

    @property
    def checksum(self) -> str:
        # Historical policy hashes include null gate bounds and predate the scope field.
        excluded = {"scope"} if self.scope is None else None
        return sha256_of(self.model_dump(mode="json", exclude=excluded))


class GateResult(BaseModel):
    metric: str
    threshold: str
    status: GateStatus
    observed: float | None
    interval: Interval | None = None
    borderline: bool = False
    low_confidence: bool = False
    reason: str


class CertificationDecision(BaseModel):
    status: CertificationStatus
    policy_name: str
    policy_version: str
    policy_checksum: str
    gates: list[GateResult]
    reasons: list[str]

    @property
    def exit_code(self) -> int:
        return 0 if self.status is CertificationStatus.CERTIFIED else 1


def validate_policy(policy: CertificationPolicy, available_metrics: Iterable[str]) -> None:
    """Refuse, before a run starts, a policy that gates metrics the run cannot produce."""
    available = set(available_metrics)
    missing = [g.metric for g in policy.gates if g.metric not in available]
    if missing:
        raise PolicyError(
            f"policy '{policy.name}' gates metrics the selected checks do not produce: {missing}"
        )


def _straddles(interval: Interval | None, gate: Gate) -> bool:
    if interval is None:
        return False
    return any(t is not None and interval.low <= t <= interval.high for t in (gate.min, gate.max))


def _evaluate_gate(gate: Gate, metric: MetricResult | None, max_error_rate: float) -> GateResult:
    threshold = gate.describe()
    if metric is None:
        return GateResult(metric=gate.metric, threshold=threshold, status=GateStatus.FAIL,
                          observed=None, reason=f"{gate.metric} was not produced by this run")

    common = {"metric": gate.metric, "threshold": threshold, "observed": metric.value,
              "interval": metric.interval, "low_confidence": metric.low_confidence}

    if metric.error_rate is not None and metric.error_rate > max_error_rate:
        errors = metric.counts.get(Verdict.ERROR, 0)
        return GateResult(**common, status=GateStatus.FAIL, reason=(
            f"{gate.metric}: {errors} errored result(s), error rate {metric.error_rate:.1%} "
            f"exceeds the allowed {max_error_rate:.1%}"))

    if metric.value is None:
        detail = "; ".join(metric.notes) or "no applicable results"
        return GateResult(**common, status=GateStatus.INSUFFICIENT_EVIDENCE,
                          reason=f"{gate.metric}: insufficient evidence ({detail})")

    below = gate.min is not None and metric.value < gate.min
    above = gate.max is not None and metric.value > gate.max
    # With no interval (e.g. identical values, W-7), a value sitting exactly on its bound
    # is still borderline: the evidence cannot say which side of it the truth is on.
    borderline = _straddles(metric.interval, gate) or (
        metric.interval is None and metric.value in (gate.min, gate.max))
    if below or above:
        bound = f"minimum {gate.min:g}" if below else f"maximum {gate.max:g}"
        return GateResult(**common, status=GateStatus.FAIL, borderline=borderline,
                          reason=f"{gate.metric} = {metric.value:.4g} breaks the {bound}")
    return GateResult(**common, status=GateStatus.PASS, borderline=borderline,
                      reason=f"{gate.metric} = {metric.value:.4g} meets {threshold}")


def certify(
    metrics: Mapping[str, MetricResult], policy: CertificationPolicy
) -> CertificationDecision:
    gates = [_evaluate_gate(g, metrics.get(g.metric), policy.max_error_rate)
             for g in policy.gates]
    failing = [g for g in gates if g.status is not GateStatus.PASS]
    return CertificationDecision(
        status=CertificationStatus.NOT_CERTIFIED if failing else CertificationStatus.CERTIFIED,
        policy_name=policy.name,
        policy_version=policy.version,
        policy_checksum=policy.checksum,
        gates=gates,
        reasons=[g.reason for g in failing],
    )
