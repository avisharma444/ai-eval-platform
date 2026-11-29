"""The three release policies select checks registered on the shared evaluator."""

from app.core.certification import validate_policy
from app.core.orchestrator import available_metric_ids
from app.plugins import build_registry
from app.services.policies import DEFAULT_POLICY_DIR, load_policies


def test_all_three_plugins_and_their_release_policies_are_available():
    registry = build_registry()
    policies = load_policies(DEFAULT_POLICY_DIR)
    assert {plugin["id"] for plugin in registry.describe()} == {"rag", "conversation", "classifier"}
    for plugin_id, policy_name in (
        ("rag", "rag-release"),
        ("conversation", "conversation-release"),
        ("classifier", "classifier-release"),
    ):
        validate_policy(policies[policy_name], available_metric_ids(registry.checks(plugin_id)))
