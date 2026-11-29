"""Certification policies are configuration files (R-10), validated when the service starts."""

import json
from pathlib import Path

import pytest

from app.core.aggregation import MetricResult, wilson_interval
from app.core.certification import CertificationPolicy, certify, validate_policy
from app.core.enums import Aggregation, CertificationStatus, GateStatus, Verdict
from app.core.orchestrator import available_metric_ids
from app.plugins import build_registry
from app.services.policies import DEFAULT_POLICY_DIR, PolicyConfigError, load_policies

SUPERSEDED = DEFAULT_POLICY_DIR / "superseded"
DEPLOYED_RUN = Path(__file__).resolve().parents[1] / "fixtures" / "deployed_run_metrics.json"
AUDIT_BASELINE = DEFAULT_POLICY_DIR.parents[1] / ".plans/audit/evidence/baseline.json"
RELEASE_V1_CHECKSUM = (
    "sha256:ebd7156cffa1dccc05f6fb62e5d4e1339de3f4c7c2cc48c7ae35d9fd73785d1f")
RELEASE_V2_CHECKSUM = (  # pinned: threshold and scope changes change the policy identity
    "sha256:401d24b185f79e47c84214d5b89ae02006df4e1c81b7bbff3194ee5e535f9333")


def test_the_shipped_rag_policy_loads_and_gates_only_metrics_the_rag_checks_produce():
    policies = load_policies(DEFAULT_POLICY_DIR)

    policy = policies["rag-release"]
    validate_policy(policy, available_metric_ids(build_registry().checks("rag", None)))
    assert {g.metric for g in policy.gates} == {"context_precision_at_k", "context_recall",
                                                "mrr", "refusal_correctness", "latency_p95_ms"}


def test_a_broken_policy_file_stops_startup_naming_the_file(tmp_path):
    (tmp_path / "bad.yaml").write_text("name: bad\ngates:\n  - metric: mrr\n")  # no bound

    with pytest.raises(PolicyConfigError, match="bad.yaml"):
        load_policies(tmp_path)


@pytest.mark.parametrize("bound", ["min", "max"])
@pytest.mark.parametrize("value", [".nan", ".inf", "-.inf"])
def test_non_finite_yaml_gate_names_the_file_and_metric(tmp_path, bound, value):
    (tmp_path / "broken-bound.yaml").write_text(
        f"name: broken\ngates:\n  - metric: first\n    min: 1\n"
        f"  - metric: second\n    {bound}: {value}\n"
    )

    with pytest.raises(PolicyConfigError, match=r"broken-bound\.yaml") as exc:
        load_policies(tmp_path)
    assert f"gate on 'second': {bound} must be finite" in str(exc.value)


def test_two_files_with_the_same_policy_name_are_refused(tmp_path):
    body = "name: same\ngates:\n  - metric: mrr\n    min: 0.5\n"
    (tmp_path / "a.yaml").write_text(body)
    (tmp_path / "b.yaml").write_text(body)

    with pytest.raises(PolicyConfigError, match="same"):
        load_policies(tmp_path)


def test_a_missing_policy_directory_is_an_error_not_an_empty_catalogue(tmp_path):
    with pytest.raises(PolicyConfigError, match="not found"):
        load_policies(tmp_path / "missing")


def test_the_superseded_rag_policy_keeps_the_checksum_every_earlier_run_used():
    """ADRs 0006-0009 compare runs under this policy; any edit must be deliberate."""
    policy = load_policies(SUPERSEDED)["rag-illustrative"]

    assert policy.checksum == (
        "sha256:770e4868662682c29658dc5e7d1296f87dafa3b2c71cf5d4a7c70b3633c5d6bf")


# -- the release policy: the owner's thresholds (Q-6, decided 2026-11-28) ------------------


def test_the_service_offers_each_current_release_policy():
    assert {name: policy.version for name, policy in load_policies(DEFAULT_POLICY_DIR).items()} == {
        "classifier-release": "1",
        "conversation-release": "1",
        "rag-release": "2",
    }


def test_the_superseded_release_v1_keeps_its_checksum_and_thresholds():
    v1 = load_policies(SUPERSEDED)["rag-release"]
    v2 = load_policies(DEFAULT_POLICY_DIR)["rag-release"]

    assert v1.version == "1"
    assert v1.scope is None
    assert v1.checksum == RELEASE_V1_CHECKSUM
    assert v2.gates == v1.gates
    assert v2.max_error_rate == v1.max_error_rate


def test_the_release_policy_has_exactly_the_owner_s_thresholds():
    policy = load_policies(DEFAULT_POLICY_DIR)["rag-release"]

    assert policy.version == "2"
    assert policy.max_error_rate == 0.0
    assert {g.metric: (g.min, g.max) for g in policy.gates} == {
        "context_precision_at_k": (0.4, None),
        "context_recall": (0.9, None),
        "mrr": (0.85, None),
        "refusal_correctness": (0.95, None),
        "latency_p95_ms": (None, 5000),
    }
    assert policy.scope
    assert policy.checksum == RELEASE_V2_CHECKSUM


def deployed_run() -> dict[str, MetricResult]:
    """The metrics of run 60a10216 on the deployed service (LLM bot, rag-policy-v1), as the
    current core reports them.

    The fixture was stored by core 0.1.0, whose bootstrap gave refusal's 45/45 the point
    interval [1.0, 1.0] (W-7). Core 0.2.0 gives pass rates a Wilson interval, so that
    interval is re-derived from the stored counts. The retrieval metrics are mean scores
    whose values differ, so their stored bootstrap intervals are what 0.2.0 reports too.
    """
    rows = json.loads(DEPLOYED_RUN.read_text())["metrics"]
    metrics = {row["metric_id"]: MetricResult.model_validate(row) for row in rows}
    for metric_id, metric in metrics.items():
        if metric.aggregation is Aggregation.PASS_RATE:
            passes = metric.counts[Verdict.PASS]
            judged = passes + metric.counts[Verdict.FAIL] + metric.counts[Verdict.ERROR]
            metrics[metric_id] = metric.model_copy(
                update={"interval": wilson_interval(passes, judged)})
    return metrics


def with_value(metrics, metric_id, value, **changes):
    return {**metrics, metric_id: metrics[metric_id].model_copy(update={"value": value, **changes})}


def audited_certified_run():
    return json.loads(AUDIT_BASELINE.read_text())["historical_live"]["runs"]["certified-run"]


def audited_certified_metrics(run):
    metrics = deployed_run()
    for metric_id, recorded in run["metrics"].items():
        metric = metrics[metric_id]
        interval = metric.interval
        if interval is not None:
            low, high = recorded["interval"]
            interval = interval.model_copy(update={"low": low, "high": high})
        metrics[metric_id] = metric.model_copy(update={
            "value": recorded["value"], "interval": interval,
        })
    return metrics


def test_the_release_policy_certifies_the_deployed_bot_with_only_refusal_borderline():
    """45/45 refusals cannot rule out a true rate of about 0.92 (Wilson), so the 0.95 gate
    passes but is borderline. Every retrieval gate sits below its interval (ADR 0010)."""
    recorded = audited_certified_run()  # 494a6424, already scored with Wilson intervals.
    decision = certify(
        audited_certified_metrics(recorded), load_policies(DEFAULT_POLICY_DIR)["rag-release"],
    )

    assert decision.status is CertificationStatus.CERTIFIED
    assert decision.reasons == []
    assert [g.metric for g in decision.gates if g.borderline] == ["refusal_correctness"]
    refusal = next(g for g in decision.gates if g.metric == "refusal_correctness")
    assert refusal.interval.low == pytest.approx(0.9213, abs=1e-4)


def test_a_historical_policy_snapshot_replays_its_stored_decision_and_checksum():
    recorded = audited_certified_run()
    snapshot = {
        "name": "rag-release",
        "version": "1",
        "max_error_rate": 0.0,
        "gates": [{"metric": name, "min": gate["min"], "max": gate["max"]}
                  for name, gate in recorded["gates"].items()],
    }

    decision = certify(
        audited_certified_metrics(recorded), CertificationPolicy.model_validate(snapshot),
    )

    assert decision.status.value == recorded["decision"]
    assert decision.policy_checksum == recorded["policy_checksum"] == RELEASE_V1_CHECKSUM
    assert [(gate.metric, gate.status is GateStatus.PASS, gate.borderline)
            for gate in decision.gates] == [
        (name, gate["pass"], gate["borderline"]) for name, gate in recorded["gates"].items()
    ]


def test_the_superseded_policy_does_not_certify_the_same_run_on_latency():
    decision = certify(deployed_run(), load_policies(SUPERSEDED)["rag-illustrative"])

    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert decision.reasons == ["latency_p95_ms = 3628 breaks the maximum 2000"]


@pytest.mark.parametrize(("metric_id", "value", "reason"), [
    ("latency_p95_ms", 5001, "latency_p95_ms = 5001 breaks the maximum 5000"),
    ("context_precision_at_k", 0.39, "context_precision_at_k = 0.39 breaks the minimum 0.4"),
    ("context_recall", 0.89, "context_recall = 0.89 breaks the minimum 0.9"),
    ("mrr", 0.84, "mrr = 0.84 breaks the minimum 0.85"),
    ("refusal_correctness", 42 / 45, "refusal_correctness = 0.9333 breaks the minimum 0.95"),
])
def test_the_release_policy_fails_a_run_just_past_any_threshold(metric_id, value, reason):
    metrics = with_value(deployed_run(), metric_id, value, interval=None)

    decision = certify(metrics, load_policies(DEFAULT_POLICY_DIR)["rag-release"])

    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert decision.reasons == [reason]


@pytest.mark.parametrize(("misses", "status"), [(2, GateStatus.PASS), (3, GateStatus.FAIL)])
def test_the_refusal_gate_allows_two_misses_out_of_45_but_not_three(misses, status):
    metrics = with_value(deployed_run(), "refusal_correctness", (45 - misses) / 45, interval=None)

    decision = certify(metrics, load_policies(DEFAULT_POLICY_DIR)["rag-release"])

    gate = next(g for g in decision.gates if g.metric == "refusal_correctness")
    assert gate.status is status


def test_a_single_errored_call_still_fails_the_release_policy():
    metrics = deployed_run()
    recall = metrics["context_recall"]
    metrics["context_recall"] = recall.model_copy(update={"error_rate": 1 / 45})

    decision = certify(metrics, load_policies(DEFAULT_POLICY_DIR)["rag-release"])

    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert "error rate 2.2% exceeds the allowed 0.0%" in decision.reasons[0]
