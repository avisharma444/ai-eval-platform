import pytest

from app.core.contracts import ApplicationPlugin, CaseCheck
from app.core.enums import Aggregation
from app.core.exceptions import RegistryError
from app.core.registry import PluginRegistry
from tests.fixtures.lookup_plugin import ExactMatch, LookupConnector, LookupPlugin, make_registry


def _plugin(plugin_id="p", connectors=None, checks=None):
    class P(ApplicationPlugin):
        id = plugin_id
        version = "1"

        def connectors(self):
            return [LookupConnector()] if connectors is None else connectors

        def checks(self):
            return [ExactMatch()] if checks is None else checks

    return P()


def test_duplicate_plugin_id_is_rejected():
    registry = make_registry()
    with pytest.raises(RegistryError, match="already registered"):
        registry.register(LookupPlugin())


def test_duplicate_check_id_is_rejected():
    with pytest.raises(RegistryError, match="duplicate check id"):
        PluginRegistry().register(_plugin(checks=[ExactMatch(), ExactMatch()]))


def test_reserved_metric_id_is_rejected():
    class Sneaky(CaseCheck):
        id = "latency_p95_ms"
        version = "1"
        aggregation = Aggregation.MEAN_SCORE

        async def evaluate(self, context):  # pragma: no cover
            raise NotImplementedError

    with pytest.raises(RegistryError, match="reserved"):
        PluginRegistry().register(_plugin(checks=[Sneaky()]))


def test_case_check_without_aggregation_is_rejected():
    class NoAgg(CaseCheck):
        id = "no_agg"
        version = "1"

        async def evaluate(self, context):  # pragma: no cover
            raise NotImplementedError

    with pytest.raises(RegistryError, match="Aggregation"):
        PluginRegistry().register(_plugin(checks=[NoAgg()]))


def test_plugin_without_connectors_or_checks_is_rejected():
    with pytest.raises(RegistryError, match="no connectors"):
        PluginRegistry().register(_plugin(connectors=[]))
    with pytest.raises(RegistryError, match="no checks"):
        PluginRegistry().register(_plugin(checks=[]))


def test_subset_of_checks_keeps_registration_order():
    checks = make_registry().checks("lookup", ["non_empty_rate", "exact_match"])
    assert [c.id for c in checks] == ["exact_match", "non_empty_rate"]


def test_describe_lists_plugins_connectors_and_checks():
    [entry] = make_registry().describe()
    assert entry["id"] == "lookup"
    assert entry["connectors"] == [{"id": "lookup", "version": "1.0.0"}]
    by_id = {c["id"]: c for c in entry["checks"]}
    assert by_id["exact_match"]["scope"] == "CASE"
    assert by_id["exact_match"]["aggregation"] == "PASS_RATE"
    assert by_id["non_empty_rate"]["scope"] == "RUN"
