import pytest
from pydantic import ValidationError

from app.core.aggregation import MetricResult, aggregate
from app.core.certification import CertificationPolicy, Gate, certify, validate_policy
from app.core.contracts import CaseCheck, CheckResult, Interval
from app.core.enums import (
    Aggregation,
    CertificationStatus,
    CheckScope,
    GateStatus,
    MetricStatus,
    Verdict,
)
from app.core.exceptions import PolicyError
from app.core.hashing import sha256_of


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


@pytest.mark.parametrize("bound", ["min", "max"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_gate_rejects_non_finite_bounds(bound, value):
    with pytest.raises(ValidationError, match=f"deployment_metric.*{bound} must be finite"):
        Gate.model_validate({"metric": "deployment_metric", bound: value})


def test_finite_gate_keeps_its_serialized_bounds():
    assert Gate(metric="score", min=0.4).model_dump() == {
        "metric": "score", "min": 0.4, "max": None,
    }


def test_policy_checksum_includes_scope_only_when_set():
    historical = {"name": "release", "version": "1", "max_error_rate": 0.0,
                  "gates": [{"metric": "score", "min": 0.4, "max": None}]}
    scoped = {**historical, "scope": "Certifies the reported score."}
    assert CertificationPolicy.model_validate(historical).checksum == sha256_of(historical)
    assert CertificationPolicy.model_validate(scoped).checksum == sha256_of(scoped)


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


def test_a_perfect_pass_rate_on_45_cases_is_borderline_against_a_0_95_gate():
    """W-7: the deployed bot's 45/45 refusal score was reported as [1.0, 1.0], so the
    0.95 release gate could not be flagged. 45 cases cannot rule out about 0.92."""

    class Rate(CaseCheck):
        id = "rate"
        version = "1"
        aggregation = Aggregation.PASS_RATE

        async def evaluate(self, context):  # pragma: no cover - not called
            raise NotImplementedError

    results = [CheckResult(check_id="rate", case_id=f"c{i}", verdict=Verdict.PASS,
                           reason="ok") for i in range(45)]
    metrics = aggregate([Rate()], results, [], seed=7)
    policy = CertificationPolicy(name="p", gates=[Gate(metric="rate", min=0.95)])

    decision = certify(metrics, policy)

    assert decision.status is CertificationStatus.CERTIFIED  # the value meets the gate
    assert decision.gates[0].borderline is True  # but the evidence cannot rule out < 0.95


def test_a_value_exactly_on_its_bound_with_no_interval_is_borderline():
    """Identical mean scores report no interval (W-7). Without this rule, 34 scores of 0.9
    against a 0.9 minimum would lose the borderline flag the old point interval gave."""
    metrics = {"context_recall": metric("context_recall", 0.9),
               "latency_p95_ms": metric("latency_p95_ms", 3000)}
    policy = CertificationPolicy(name="p", gates=[Gate(metric="context_recall", min=0.9),
                                                  Gate(metric="latency_p95_ms", max=4000)])

    gates = {g.metric: g for g in certify(metrics, policy).gates}

    assert gates["context_recall"].status is GateStatus.PASS
    assert gates["context_recall"].borderline is True
    assert gates["latency_p95_ms"].borderline is False  # inside its bound, not on it


def test_a_perfect_pass_rate_against_a_gate_of_1_is_borderline():
    """33/33 meets min 1.0, but 33 cases cannot rule out a lower rate."""

    class Rate(CaseCheck):
        id = "rate"
        version = "1"
        aggregation = Aggregation.PASS_RATE

        async def evaluate(self, context):  # pragma: no cover - not called
            raise NotImplementedError

    results = [CheckResult(check_id="rate", case_id=f"c{i}", verdict=Verdict.PASS,
                           reason="ok") for i in range(33)]
    policy = CertificationPolicy(name="p", gates=[Gate(metric="rate", min=1.0)])

    gate = certify(aggregate([Rate()], results, [], seed=7), policy).gates[0]

    assert gate.status is GateStatus.PASS and gate.borderline is True
