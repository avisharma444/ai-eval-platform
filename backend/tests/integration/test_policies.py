"""Certification policies are configuration files (R-10), validated when the service starts."""

import pytest

from app.core.certification import validate_policy
from app.core.orchestrator import available_metric_ids
from app.plugins import build_registry
from app.services.policies import DEFAULT_POLICY_DIR, PolicyConfigError, load_policies


def test_the_shipped_rag_policy_loads_and_gates_only_metrics_the_rag_checks_produce():
    policies = load_policies(DEFAULT_POLICY_DIR)

    policy = policies["rag-illustrative"]
    validate_policy(policy, available_metric_ids(build_registry().checks("rag", None)))
    assert {g.metric for g in policy.gates} == {"context_precision_at_k", "context_recall",
                                                "mrr", "refusal_correctness", "latency_p95_ms"}


def test_a_broken_policy_file_stops_startup_naming_the_file(tmp_path):
    (tmp_path / "bad.yaml").write_text("name: bad\ngates:\n  - metric: mrr\n")  # no bound

    with pytest.raises(PolicyConfigError, match="bad.yaml"):
        load_policies(tmp_path)


def test_two_files_with_the_same_policy_name_are_refused(tmp_path):
    body = "name: same\ngates:\n  - metric: mrr\n    min: 0.5\n"
    (tmp_path / "a.yaml").write_text(body)
    (tmp_path / "b.yaml").write_text(body)

    with pytest.raises(PolicyConfigError, match="same"):
        load_policies(tmp_path)


def test_a_missing_policy_directory_is_an_error_not_an_empty_catalogue(tmp_path):
    with pytest.raises(PolicyConfigError, match="not found"):
        load_policies(tmp_path / "missing")


def test_the_shipped_rag_policy_has_the_checksum_every_earlier_run_used():
    """ADRs 0006-0009 compare runs under this policy; any edit must be deliberate."""
    policy = load_policies(DEFAULT_POLICY_DIR)["rag-illustrative"]

    assert policy.checksum == (
        "sha256:770e4868662682c29658dc5e7d1296f87dafa3b2c71cf5d4a7c70b3633c5d6bf")
