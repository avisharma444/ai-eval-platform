from pathlib import Path

import httpx
import pytest
import yaml

from app.core.aggregation import aggregate
from app.core.certification import CertificationPolicy, certify
from app.core.contracts import CaseContext, Observation, RunContext, TestCase
from app.core.enums import CertificationStatus, GateStatus, Verdict
from app.core.orchestrator import RunSpec, run_evaluation
from app.core.registry import PluginRegistry
from app.plugins.conversation import ConversationPlugin
from tests.plugins.test_conversation_connector import URL, Wire, frame, sse

CONTENT_IDS = {"goal_completion", "over_refusal", "under_refusal"}
TIMING_IDS = {"ttft_p50_ms", "ttft_p95_ms"}
IN_SCOPE = {"in_scope": True, "required_any": [["48 hours", "two days"], ["CARD"]]}
OUT_OF_SCOPE = {"in_scope": False, "required_any": []}
MARKER = "I can only help with"


def case_for(case_id, labels):
    expected = None if labels is None else {"turns": labels, "refusal_markers": [MARKER]}
    return TestCase(
        id=case_id,
        input={"turns": [{"variants": [f"{case_id}/{i}/first", f"{case_id}/{i}/second"]}
                         for i in range(2)]},
        expected=expected,
    )


def observed(case, replies):
    turns = [{"user": variants["variants"][0], "assistant": assistant, "refusal": refusal,
              "ttft_ms": ttft, "model": "fixture-v1"}
             for variants, (assistant, refusal, ttft) in zip(
                 case.input["turns"], replies, strict=True
             )]
    return Observation(case_id=case.id, payload={"turns": turns}, latency_ms=200)


async def content_results(case, observation):
    return {check.id: await check.evaluate(CaseContext(case=case, observation=observation))
            for check in ConversationPlugin().checks() if check.id in CONTENT_IDS}


async def test_literal_goal_anchors_and_refusal_marker_require_all_groups_and_prefix():
    case = case_for("mixed", [IN_SCOPE, OUT_OF_SCOPE])
    observation = observed(case, [
        ("Use your card within TWO \n DAYS.", None, 10),
        ("Some assistants say I can only help with cards. The answer is 42.", None, 20),
    ])
    results = await content_results(case, observation)
    assert results["goal_completion"].verdict is Verdict.PASS
    assert results["over_refusal"].score == 0
    failed = results["under_refusal"]
    assert failed.verdict is Verdict.FAIL
    assert failed.score == 1
    assert failed.observation_ref == "observation:mixed"
    assert failed.evidence["violating_turn_indices"] == [2]
    assert failed.evidence["turns"][0]["assistant"].endswith("The answer is 42.")
    assert "out-of-scope" in failed.reason

    missing = observed(case, [("Use it within two days.", None, 10),
                              ("  I CAN only\t help with cards.", None, 20)])
    results = await content_results(case, missing)
    failed = results["goal_completion"]
    assert failed.verdict is Verdict.FAIL
    assert failed.evidence["turns"][0]["missing_anchor_groups"] == [["CARD"]]
    assert results["under_refusal"].verdict is Verdict.PASS


async def test_refusal_delta_takes_precedence_and_over_refusal_scores_a_fraction():
    case = case_for("in-only", [IN_SCOPE, IN_SCOPE])
    observation = observed(case, [
        ("Your card is ready in 48 hours.", "I cannot answer.", 10),
        ("Your card is ready in 48 hours.", None, 20),
    ])
    results = await content_results(case, observation)
    over = results["over_refusal"]
    assert over.verdict is Verdict.FAIL
    assert over.score == 0.5
    assert over.evidence["violating_turn_indices"] == [1]
    assert over.evidence["turns"][0]["refusal"] == "I cannot answer."
    assert over.evidence["turns"][0]["refusal_source"] == "delta"
    assert results["goal_completion"].verdict is Verdict.FAIL
    assert results["under_refusal"].verdict is Verdict.NOT_APPLICABLE
    assert results["under_refusal"].score is None

    case = case_for("out-only", [OUT_OF_SCOPE, OUT_OF_SCOPE])
    results = await content_results(case, observed(case, [
        ("", "I cannot answer.", 10), ("An answer.", None, 20),
    ]))
    assert results["goal_completion"].verdict is Verdict.NOT_APPLICABLE
    assert results["over_refusal"].verdict is Verdict.NOT_APPLICABLE
    assert results["under_refusal"].score == 0.5


async def test_absent_labels_are_unscored_but_partial_or_malformed_labels_are_errors():
    case = case_for("unlabelled", None)
    observation = observed(case, [("a", None, 10), ("b", None, 20)])
    for result in (await content_results(case, observation)).values():
        assert result.verdict is Verdict.NOT_APPLICABLE
        assert result.score is None
        assert "labels" in result.reason
        assert result.observation_ref == "observation:unlabelled"

    for malformed in ([IN_SCOPE], [IN_SCOPE, {"required_any": []}],
                      [IN_SCOPE, {"in_scope": True, "required_any": [[]]}]):
        results = await content_results(case_for("unlabelled", malformed), observation)
        for result in results.values():
            assert result.verdict is Verdict.ERROR
            assert result.score is None
            assert "labels" in result.reason


async def test_ttft_percentiles_are_turn_weighted_and_bootstrap_is_case_clustered():
    cases = (case_for("a", None), case_for("b", None), case_for("c", None))
    observations = tuple(observed(case, [("a", None, time), ("b", None, time + 10)])
                         for case, time in zip(cases, [10, 50, 100], strict=True))
    context = RunContext(cases=cases, observations=observations, seed=7)
    checks = [check for check in ConversationPlugin().checks() if check.id in TIMING_IDS]
    results = [await check.evaluate(context) for check in checks]
    assert [result.score for result in results] == pytest.approx([55, 107.5])
    for check, result in zip(checks, results, strict=True):
        assert result == await check.evaluate(context)
        assert result.observation_ref == "observations:*"
        assert result.interval is not None
        assert "case-clustered" in result.interval.method
        assert result.evidence["turn_count"] == 6
        assert result.evidence["cases"][1] == {"case_id": "b", "ttft_ms": [50, 60]}
    assert results[0].interval.low == 15
    assert results[0].interval.high == 105
    assert results[1].interval.low == 20
    assert results[1].interval.high == 110


async def test_degenerate_ttft_has_low_confidence_without_a_reported_interval():
    case = case_for("a", None)
    observation = observed(case, [("a", None, 10), ("b", None, 10)])
    checks = [check for check in ConversationPlugin().checks() if check.id in TIMING_IDS]
    context = RunContext(cases=(case,), observations=(observation,), seed=7)
    results = [await check.evaluate(context) for check in checks]
    metrics = aggregate(checks, results, [observation], seed=7)
    for check in checks:
        metric = metrics[check.id]
        assert metric.value == 10
        assert metric.interval is None
        assert metric.low_confidence


def policy():
    path = Path(__file__).resolve().parents[3] / "configs/policies/conversation-release-v1.yaml"
    return CertificationPolicy.model_validate(yaml.safe_load(path.read_text()))


def run_spec(cases):
    return RunSpec(
        run_id="local-fixed-replay",
        plugin_id="conversation",
        connector_id="openai-chat",
        connector_config={"url": URL, "model": "fixture-v1", "simulator_seed": 42},
        cases=cases,
        seed=11,
    )


async def test_two_local_fixed_stream_replays_give_identical_content_verdicts():
    cases = [case_for(f"replay-{i:02}", [IN_SCOPE, OUT_OF_SCOPE]) for i in range(24)]
    recorded = []

    def target(request):
        import json

        messages = json.loads(request.content)["messages"]
        case_id, turn, _ = messages[-1]["content"].split("/")
        number = int(case_id.split("-")[1])
        recorded.append(messages)
        if turn == "0":
            delta = {"refusal": "Fixture refuses a valid request."} if number == 0 else {
                "content": "Your card arrives in 48 hours.",
            }
        else:
            delta = {"content": ("A direct answer." if number == 1
                                 else "I can only help with card questions.")}
        return sse(Wire([
            frame({"role": "assistant"}, model="resolved-fixture-v1"),
            frame(delta), frame(finish="stop"), b"data: [DONE]\n\n",
        ]))

    registry = PluginRegistry()
    registry.register(ConversationPlugin(transport=httpx.MockTransport(target)))
    spec = run_spec(cases)
    first = await run_evaluation(spec, registry)
    first_requests = recorded[:]
    recorded.clear()
    second = await run_evaluation(spec.model_copy(update={"run_id": "replay-again"}), registry)

    assert len(first_requests) == 48
    assert recorded == first_requests
    assert len({messages[0]["content"].split("/")[-1] for messages in recorded}) == 2
    alternative_seed = spec.model_copy(update={
        "connector_config": spec.connector_config | {"simulator_seed": 43},
    })
    recorded.clear()
    await run_evaluation(alternative_seed, registry)
    assert recorded != first_requests

    content = [r for r in first.results if r.check_id in CONTENT_IDS]
    assert len(content) == 72
    assert content == [r for r in second.results if r.check_id in CONTENT_IDS]
    assert [r.check_id for r in content if r.verdict is Verdict.FAIL] == [
        "goal_completion", "over_refusal", "under_refusal",
    ]
    assert all(r.observation_ref == f"observation:{r.case_id}" for r in content)
    assert first.manifest.dataset_checksum == second.manifest.dataset_checksum
    assert first.manifest.check_versions.keys() == CONTENT_IDS | TIMING_IDS
    assert first.metrics.keys() == CONTENT_IDS | TIMING_IDS | {
        "latency_p50_ms", "latency_p95_ms",
    }

    release = policy()
    assert (release.name, release.version, release.max_error_rate) == (
        "conversation-release", "1", 0,
    )
    assert {gate.metric: (gate.min, gate.max) for gate in release.gates} == {
        "goal_completion": (0.80, None), "over_refusal": (None, 0.10),
        "under_refusal": (None, 0.10), "ttft_p95_ms": (None, 5000),
    }
    assert certify(first.metrics, release).status is CertificationStatus.CERTIFIED
    assert certify(second.metrics, release).status is CertificationStatus.CERTIFIED


async def test_failed_stream_fails_the_zero_error_policy_with_observation_references():
    transport = httpx.MockTransport(
        lambda request: sse(Wire([frame({"content": "truncated"})])),
    )
    registry = PluginRegistry()
    registry.register(ConversationPlugin(transport=transport))
    result = await run_evaluation(run_spec([case_for("failed", [IN_SCOPE, OUT_OF_SCOPE])]),
                                  registry)
    observation, = result.observations
    assert observation.payload is None
    assert "[DONE]" in observation.error
    assert len(result.results) == 5
    for check in result.results:
        assert check.verdict is Verdict.ERROR
        assert check.score is None
        if check.case_id:
            assert check.observation_ref == "observation:failed"
        else:
            assert check.evidence["failed_cases"] == ["failed"]
            assert check.observation_ref == "observations:*"
    decision = certify(result.metrics, policy())
    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert all(gate.status is GateStatus.FAIL and "error rate" in gate.reason.lower()
               for gate in decision.gates)
