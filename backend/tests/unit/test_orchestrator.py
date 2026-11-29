import pytest

from app.core.contracts import TestCase
from app.core.enums import Verdict
from app.core.exceptions import RegistryError, RunConfigurationError
from app.core.hashing import dataset_checksum
from app.core.orchestrator import run_evaluation
from app.core.registry import PluginRegistry
from tests.fixtures.lookup_plugin import ANSWERS, make_cases, make_registry, make_spec
from tests.fixtures.mutating_plugin import MutatingPlugin, RetainedList, evidence_case


def _config(**extra):
    return {"answers": dict(ANSWERS), **extra}


def _comparable(result):
    """Everything about a run except wall-clock latency."""
    results = [r.model_dump(mode="json") for r in result.results]
    metrics = {k: m.model_dump(mode="json") for k, m in result.metrics.items()
               if not k.startswith("latency_")}
    return results, metrics, result.manifest.model_dump(mode="json")


async def test_full_run_produces_observation_and_result_per_case_and_check():
    spec = make_spec()
    result = await run_evaluation(spec, make_registry())

    assert [o.case_id for o in result.observations] == [c.id for c in spec.cases]
    assert all(o.ok for o in result.observations)
    case_results = [r for r in result.results if r.case_id is not None]
    assert len(case_results) == len(spec.cases) * 2  # exact_match + token_overlap
    assert [r.check_id for r in result.results if r.case_id is None] == ["non_empty_rate"]
    assert all(r.reason.strip() for r in result.results)
    assert all(r.observation_ref for r in result.results)
    assert set(result.metrics) == {"exact_match", "token_overlap", "non_empty_rate",
                                   "latency_p50_ms", "latency_p95_ms"}


async def test_cases_without_expected_answer_are_not_applicable_with_reason():
    result = await run_evaluation(make_spec(), make_registry())
    open_results = [r for r in result.results if r.case_id in ("c90", "c91")]
    assert open_results and all(r.verdict is Verdict.NOT_APPLICABLE for r in open_results)
    assert all(r.score is None and "no expected answer" in r.reason for r in open_results)


async def test_connector_crash_becomes_error_results_not_exception():
    cases = make_cases()
    crashed = cases[0]
    spec = make_spec(connector_config=_config(crash_on=[crashed.input["text"]]))

    result = await run_evaluation(spec, make_registry())

    obs = result.observations[0]
    assert not obs.ok and obs.payload is None and "ConnectionError" in obs.error
    mine = [r for r in result.results if r.case_id == crashed.id]
    assert len(mine) == 2 and all(r.verdict is Verdict.ERROR for r in mine)
    assert all("connector failed" in r.reason and "simulated target crash" in r.reason
               for r in mine)
    others = [r for r in result.results if r.case_id not in (None, crashed.id)]
    assert others and all(r.verdict is not Verdict.ERROR for r in others)


async def test_connector_timeout_becomes_error():
    text = make_cases()[1].input["text"]
    spec = make_spec(connector_config=_config(hang_on=[text]), timeout_s=0.05)

    result = await run_evaluation(spec, make_registry())

    obs = result.observations[1]
    assert not obs.ok and obs.error.startswith("TimeoutError")
    assert all(r.verdict is Verdict.ERROR for r in result.results if r.case_id == obs.case_id)


async def test_connector_returning_wrong_type_is_recorded_as_error():
    text = make_cases()[2].input["text"]
    spec = make_spec(connector_config=_config(garbage_on=[text]))

    result = await run_evaluation(spec, make_registry())

    assert result.observations[2].error.startswith("ContractViolation")


async def test_crashing_check_is_isolated_as_error():
    spec = make_spec(check_ids=["exact_match", "exploding"])

    result = await run_evaluation(spec, make_registry())

    exploding = [r for r in result.results if r.check_id == "exploding"]
    assert len(exploding) == len(spec.cases)
    assert all(r.verdict is Verdict.ERROR and "RuntimeError: boom" in r.reason for r in exploding)
    exact = [r for r in result.results if r.check_id == "exact_match"]
    assert all(r.verdict is not Verdict.ERROR for r in exact)


async def test_contract_violating_check_result_becomes_error():
    result = await run_evaluation(make_spec(check_ids=["wrong_case"]), make_registry())

    assert all(r.verdict is Verdict.ERROR and "broke its contract" in r.reason
               for r in result.results)


@pytest.mark.parametrize("mutators", [["case_mutator"], ["run_mutator"],
                                      ["case_mutator", "run_mutator"]])
async def test_nested_check_mutations_do_not_reach_other_checks_or_canonical_evidence(mutators):
    plugin = MutatingPlugin()
    registry = PluginRegistry()
    registry.register(plugin)
    cases = [evidence_case("first"), evidence_case("second")]
    checksum = dataset_checksum(cases)
    sentinels = ["case_sentinel", "run_sentinel"]
    shared_config = {"steps": ["original"]}
    spec = make_spec(plugin_id=plugin.id, connector_id=plugin.connector.id, cases=cases,
                     check_ids=[*mutators, *sentinels], dataset_checksum=checksum,
                     check_config=dict.fromkeys([*mutators, *sentinels], shared_config))
    control = await run_evaluation(spec.model_copy(update={
        "check_ids": sentinels, "check_config": {},
    }), registry)

    result = await run_evaluation(spec, registry)

    assert [r for r in result.results if r.check_id in sentinels] == control.results
    assert all(r.verdict is Verdict.PASS for r in result.results)
    for observation, output in zip(result.observations, plugin.connector.outputs[-2:], strict=True):
        assert observation.payload == output.payload == {"nested": {"values": [1]}}
        assert observation.metadata == output.metadata == {"tags": ["original"]}
    assert result.manifest.dataset_checksum == dataset_checksum(cases) == checksum
    assert spec.cases == cases == [evidence_case("first"), evidence_case("second")]
    assert shared_config == {"steps": ["original"]}


async def test_connector_cannot_mutate_hashed_case_or_keep_a_reference_to_raw_evidence():
    plugin = MutatingPlugin()
    registry = PluginRegistry()
    registry.register(plugin)
    case = evidence_case("first")
    spec = make_spec(plugin_id=plugin.id, connector_id=plugin.connector.id, cases=[case],
                     connector_config={"mutate_case": True, "reuse_output": True},
                     check_ids=["case_sentinel"])

    result = await run_evaluation(spec, registry)
    [output] = plugin.connector.outputs
    assert output.payload["nested"]["values"] == [1, 2]
    output.metadata["tags"].append("changed")

    assert case == spec.cases[0] == evidence_case("first")
    assert result.manifest.dataset_checksum == dataset_checksum([case])
    assert result.results[0].verdict is Verdict.PASS
    assert result.observations[0].payload == {"nested": {"values": [1]}}
    assert result.observations[0].metadata == {"tags": ["original"]}


async def test_json_container_with_custom_copy_cannot_share_canonical_case_or_observation():
    plugin = MutatingPlugin()
    registry = PluginRegistry()
    registry.register(plugin)
    case = evidence_case("first")
    labels = RetainedList(["original"])
    case.metadata["labels"] = labels
    spec = make_spec(plugin_id=plugin.id, connector_id=plugin.connector.id, cases=[case],
                     connector_config={"aliased_output": True}, check_ids=None)

    result = await run_evaluation(spec, registry)

    assert labels == ["original"]
    assert result.manifest.dataset_checksum == dataset_checksum([case])
    assert result.observations[0].payload == {"nested": {"values": [1]}}
    assert all(r.verdict is Verdict.PASS for r in result.results)


async def test_connector_payload_that_cannot_be_stored_as_json_is_an_error():
    plugin = MutatingPlugin()
    registry = PluginRegistry()
    registry.register(plugin)
    spec = make_spec(plugin_id=plugin.id, connector_id=plugin.connector.id,
                     cases=[evidence_case("first")], connector_config={"invalid_output": True},
                     check_ids=["case_sentinel"])

    result = await run_evaluation(spec, registry)

    [observation] = result.observations
    assert observation.payload is None and observation.error.startswith("TypeError:")
    assert result.results[0].verdict is Verdict.ERROR


async def test_mean_score_check_without_score_becomes_error():
    result = await run_evaluation(make_spec(check_ids=["scoreless_mean"]), make_registry())

    assert all(r.verdict is Verdict.ERROR and "must return a score" in r.reason
               for r in result.results)


async def test_results_are_in_dataset_order_under_concurrency():
    cases = make_cases()
    # later cases answer faster, so completion order is the reverse of dataset order
    delays = {c.input["text"]: 5 * (len(cases) - i) for i, c in enumerate(cases)}
    spec = make_spec(connector_config=_config(delay_ms=delays), concurrency=len(cases))

    result = await run_evaluation(spec, make_registry())

    assert [o.case_id for o in result.observations] == [c.id for c in cases]
    case_order = [r.case_id for r in result.results if r.case_id is not None]
    assert case_order == [c.id for c in cases for _ in range(2)]


async def test_two_runs_give_identical_verdicts_and_scores():
    registry = make_registry()
    first = await run_evaluation(make_spec(), registry)
    second = await run_evaluation(make_spec(), registry)

    assert _comparable(first) == _comparable(second)


async def test_dataset_checksum_mismatch_refuses_to_run():
    calls: list[str] = []
    spec = make_spec(connector_config=_config(calls=calls),
                     dataset_checksum="sha256:" + "0" * 64)

    with pytest.raises(RunConfigurationError, match="checksum mismatch"):
        await run_evaluation(spec, make_registry())
    assert calls == []  # refused before any call to the target


async def test_matching_checksum_runs_and_is_recorded():
    cases = make_cases()
    checksum = dataset_checksum(cases)

    result = await run_evaluation(make_spec(dataset_checksum=checksum), make_registry())

    assert result.manifest.dataset_checksum == checksum


@pytest.mark.parametrize("cases", [
    [],
    [TestCase(id="dup", input={"text": "a"}), TestCase(id="dup", input={"text": "b"})],
])
async def test_empty_or_ambiguous_case_sets_are_refused(cases):
    with pytest.raises(RunConfigurationError):
        await run_evaluation(make_spec(cases=cases), make_registry())


@pytest.mark.parametrize("override", [
    {"plugin_id": "nope"},
    {"connector_id": "nope"},
    {"check_ids": ["nope"]},
])
async def test_unknown_plugin_connector_or_check_is_refused(override):
    with pytest.raises(RegistryError):
        await run_evaluation(make_spec(**override), make_registry())


async def test_config_for_unselected_check_is_refused():
    with pytest.raises(RunConfigurationError, match="config given for checks"):
        await run_evaluation(make_spec(check_config={"exploding": {}}), make_registry())


async def test_manifest_records_versions_and_checksums():
    result = await run_evaluation(make_spec(), make_registry())
    m = result.manifest

    assert (m.plugin_id, m.plugin_version, m.connector_version) == ("lookup", "1.0.0", "1.0.0")
    assert m.check_versions == {"exact_match": "1.0.0", "token_overlap": "1.0.0",
                                "non_empty_rate": "1.0.0"}
    assert m.seed == 42 and m.case_count == 14
    assert m.dataset_checksum.startswith("sha256:")
    assert m.connector_config_checksum.startswith("sha256:")


async def test_manifest_build_revisions_come_only_from_the_run_spec(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "ambient-revision")

    unset = await run_evaluation(make_spec(), make_registry())
    explicit = await run_evaluation(
        make_spec(evaluator_revision="evaluator-123", target_revision="target-456"),
        make_registry(),
    )

    assert unset.manifest.evaluator_revision is unset.manifest.target_revision is None
    assert explicit.manifest.evaluator_revision == "evaluator-123"
    assert explicit.manifest.target_revision == "target-456"


async def test_latency_is_measured_by_the_core():
    cases = make_cases()
    spec = make_spec(connector_config=_config(delay_ms={c.input["text"]: 20 for c in cases}))

    result = await run_evaluation(spec, make_registry())

    assert all(o.latency_ms >= 20 for o in result.observations)
    assert all("latency" not in o.payload for o in result.observations)


async def test_the_manifest_records_the_core_version_for_evidence_isolation_and_provenance():
    """The manifest identifies the core that produced the evidence (invariant 14)."""
    from app.core.orchestrator import CORE_VERSION

    result = await run_evaluation(make_spec(), make_registry())

    assert result.manifest.core_version == CORE_VERSION == "0.3.0"
