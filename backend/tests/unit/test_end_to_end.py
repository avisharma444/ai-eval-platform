"""The milestone for Phase 1: the core runs an application it knows nothing about,
collects observations, scores them and reaches a certification decision."""

from app.core.certification import CertificationPolicy, Gate, certify, validate_policy
from app.core.enums import CertificationStatus
from app.core.orchestrator import available_metric_ids, run_evaluation
from tests.fixtures.lookup_plugin import ANSWERS, QA, WELL_BEHAVED, make_registry, make_spec

POLICY = CertificationPolicy(name="lookup-release", gates=[
    Gate(metric="exact_match", min=0.8),
    Gate(metric="token_overlap", min=0.7),
    Gate(metric="non_empty_rate", min=0.9),
    Gate(metric="latency_p95_ms", max=1000),
])


async def test_core_certifies_and_rejects_an_arbitrary_application():
    registry = make_registry()
    validate_policy(POLICY, available_metric_ids(registry.checks("lookup", WELL_BEHAVED)))

    good = await run_evaluation(make_spec(), registry)
    good_decision = certify(good.metrics, POLICY)

    wrong = dict(ANSWERS)
    for question, _ in QA[:4]:  # 4 of 12 answerable cases now wrong -> exact match 0.67
        wrong[question] = "something else entirely"
    bad = await run_evaluation(make_spec(connector_config={"answers": wrong}), registry)
    bad_decision = certify(bad.metrics, POLICY)

    assert good_decision.status is CertificationStatus.CERTIFIED and good_decision.exit_code == 0
    assert bad_decision.status is CertificationStatus.NOT_CERTIFIED and bad_decision.exit_code == 1
    assert any(reason.startswith("exact_match") for reason in bad_decision.reasons)


async def test_a_crashing_target_cannot_be_certified():
    registry = make_registry()
    crash_on = [QA[0][0]]
    run = await run_evaluation(
        make_spec(connector_config={"answers": dict(ANSWERS), "crash_on": crash_on}), registry)

    decision = certify(run.metrics, POLICY)

    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert any("errored" in reason for reason in decision.reasons)


async def test_same_inputs_give_the_same_decision():
    registry = make_registry()
    first = certify((await run_evaluation(make_spec(), registry)).metrics, POLICY)
    second = certify((await run_evaluation(make_spec(), registry)).metrics, POLICY)

    def strip_latency(decision):
        return [g for g in decision.model_dump(mode="json")["gates"]
                if not g["metric"].startswith("latency_")]

    assert first.status == second.status
    assert strip_latency(first) == strip_latency(second)
