import pytest
from pydantic import ValidationError

from app.core.aggregation import MetricResult
from app.core.certification import CertificationPolicy, Gate, certify, validate_policy
from app.core.contracts import Interval
from app.core.enums import CertificationStatus, CheckScope, GateStatus, MetricStatus, Verdict
from app.core.exceptions import PolicyError


def metric(metric_id, value, *, interval=None, errors=0, judged=30, low=False):
    return MetricResult(
        metric_id=metric_id, source="check", scope=CheckScope.CASE,
        status=MetricStatus.OK if value is not None else MetricStatus.INSUFFICIENT_EVIDENCE,
        value=value, interval=interval, n=judged - errors,
        counts={Verdict.ERROR: errors},
        error_rate=errors / judged if judged else None,
        low_confidence=low, notes=[] if value is not None else ["no applicable results"],
    )


POLICY = CertificationPolicy(name="release", gates=[
    Gate(metric="context_recall", min=0.85),
    Gate(metric="latency_p95_ms", max=3000),
])


def test_all_gates_pass_is_certified_with_exit_code_0():
    decision = certify({"context_recall": metric("context_recall", 0.9),
                        "latency_p95_ms": metric("latency_p95_ms", 2400)}, POLICY)

    assert decision.status is CertificationStatus.CERTIFIED
    assert decision.exit_code == 0 and decision.reasons == []


def test_threshold_failure_is_not_certified_with_reason():
    decision = certify({"context_recall": metric("context_recall", 0.72),
                        "latency_p95_ms": metric("latency_p95_ms", 2400)}, POLICY)

    assert decision.status is CertificationStatus.NOT_CERTIFIED and decision.exit_code == 1
    assert decision.reasons == ["context_recall = 0.72 breaks the minimum 0.85"]


def test_max_threshold_fails_when_exceeded():
    decision = certify({"context_recall": metric("context_recall", 0.9),
                        "latency_p95_ms": metric("latency_p95_ms", 3500)}, POLICY)

    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert "maximum 3000" in decision.reasons[0]


def test_value_exactly_at_threshold_passes():
    decision = certify({"context_recall": metric("context_recall", 0.85),
                        "latency_p95_ms": metric("latency_p95_ms", 3000)}, POLICY)

    assert decision.status is CertificationStatus.CERTIFIED


def test_gated_metric_without_evidence_is_not_certified():
    decision = certify({"context_recall": metric("context_recall", None),
                        "latency_p95_ms": metric("latency_p95_ms", 100)}, POLICY)

    gate = decision.gates[0]
    assert gate.status is GateStatus.INSUFFICIENT_EVIDENCE
    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert "insufficient evidence" in decision.reasons[0]


def test_errors_fail_certification_even_when_score_passes():
    decision = certify({"context_recall": metric("context_recall", 0.95, errors=3),
                        "latency_p95_ms": metric("latency_p95_ms", 100)}, POLICY)

    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert "3 errored result(s)" in decision.reasons[0]


def test_error_tolerance_must_be_explicit_in_policy():
    tolerant = POLICY.model_copy(update={"max_error_rate": 0.2})

    decision = certify({"context_recall": metric("context_recall", 0.95, errors=3),
                        "latency_p95_ms": metric("latency_p95_ms", 100)}, tolerant)

    assert decision.status is CertificationStatus.CERTIFIED


def test_metric_missing_from_run_fails_its_gate():
    decision = certify({"latency_p95_ms": metric("latency_p95_ms", 100)}, POLICY)

    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert "not produced" in decision.reasons[0]


def test_validate_policy_rejects_gates_on_metrics_the_run_cannot_produce():
    with pytest.raises(PolicyError, match="context_recall"):
        validate_policy(POLICY, ["latency_p50_ms", "latency_p95_ms"])


def test_policy_needs_at_least_one_gate_and_each_gate_a_bound():
    with pytest.raises(ValidationError):
        CertificationPolicy(name="empty", gates=[])
    with pytest.raises(ValidationError):
        Gate(metric="x")
    with pytest.raises(ValidationError):
        CertificationPolicy(name="dup", gates=[Gate(metric="x", min=1), Gate(metric="x", max=2)])


def test_gate_is_borderline_when_interval_straddles_threshold():
    straddling = Interval(low=0.78, high=0.93, method="test")
    clear = Interval(low=0.88, high=0.95, method="test")

    passing_but_borderline = certify(
        {"context_recall": metric("context_recall", 0.86, interval=straddling),
         "latency_p95_ms": metric("latency_p95_ms", 100)}, POLICY).gates[0]
    passing_clearly = certify(
        {"context_recall": metric("context_recall", 0.91, interval=clear),
         "latency_p95_ms": metric("latency_p95_ms", 100)}, POLICY).gates[0]

    assert passing_but_borderline.status is GateStatus.PASS and passing_but_borderline.borderline
    assert passing_clearly.status is GateStatus.PASS and not passing_clearly.borderline


def test_low_confidence_is_carried_onto_the_gate():
    gate = certify({"context_recall": metric("context_recall", 0.9, low=True),
                    "latency_p95_ms": metric("latency_p95_ms", 100)}, POLICY).gates[0]

    assert gate.low_confidence is True


def test_policy_checksum_is_stable_and_content_sensitive():
    same = CertificationPolicy.model_validate(POLICY.model_dump())
    changed = POLICY.model_copy(update={"max_error_rate": 0.1})

    assert POLICY.checksum == same.checksum
    assert POLICY.checksum != changed.checksum
    assert certify({}, POLICY).policy_checksum == POLICY.checksum
