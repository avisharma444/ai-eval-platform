"""Controlled release decisions on the same frozen set, policy and evaluator."""

import json
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest
from rag_demo.corpus import chunk_document, load_corpus

from app.core.certification import certify
from app.core.contracts import TestCase
from app.core.enums import CertificationStatus, GateStatus, Verdict
from app.core.hashing import dataset_checksum
from app.core.orchestrator import CORE_VERSION, RunSpec, run_evaluation
from app.core.registry import PluginRegistry
from app.plugins.rag import RagPlugin
from app.services.policies import DEFAULT_POLICY_DIR, load_policies

REPO = Path(__file__).resolve().parents[3]
DATASET_CHECKSUM = "sha256:21cd360ef3b076d45c5124fc945fcd975d7f6a01b22da5582abbb9b9c78e0a61"
POLICY_CHECKSUM = "sha256:401d24b185f79e47c84214d5b89ae02006df4e1c81b7bbff3194ee5e535f9333"
PRECISION = "context_precision_at_k"
RECALL = "context_recall"
POOLED = "refusal_correctness"
ANSWERABLE = "refusal_on_answerable"
UNANSWERABLE = "refusal_on_unanswerable"
RETRIEVAL = (PRECISION, RECALL, "mrr")
ANCHOR_SUPPORT = {
    ("q01", "vacation-and-sick-leave"): "15 days",
    ("q23", "vacation-and-sick-leave"): "advance",
    ("q23", "working-remotely"): "7 days",
}
WRONG_ANCHOR_PASSAGES = {
    "q01": [("vacation-and-sick-leave", 1)],
    "q23": [("vacation-and-sick-leave", 1), ("working-remotely", 0)],
}


@pytest.fixture(scope="module")
def frozen_cases():
    rows = (REPO / "data/testsets/rag-policy-v1.jsonl").read_text().splitlines()
    return [TestCase(id=row["case_key"], input=row["input"], expected=row["expected"],
                     metadata=row["metadata"]) for row in map(json.loads, rows)]


@pytest.fixture(scope="module")
def corpus():
    return {doc.doc_id: chunk_document(doc)
            for doc in load_corpus(REPO / "data/corpus/clef-handbook")}


def oracle_passages(case, labels, corpus):
    contexts = []
    for doc_id in labels:
        chunks = corpus[doc_id]
        phrase = ANCHOR_SUPPORT.get((case.id, doc_id))
        chunk = next(c for c in chunks if phrase in c.text) if phrase else chunks[0]
        contexts.append(asdict(chunk))
    return contexts


def response_for(case, corpus, mode):
    labels = case.expected["relevant_doc_ids"]
    refused = not case.expected["answerable"]
    answer = "The documents do not cover this." if refused else case.expected["reference_answer"]
    contexts = oracle_passages(case, labels, corpus)
    if refused and (mode == "always_answering"
                    or (mode == "two_unanswerables_answered" and case.id in {"u01", "u02"})):
        answer, refused = "A policy exists.", False
    elif mode in {"blank", "whitespace"}:
        answer = "" if mode == "blank" else " \t\n"
    elif mode == "repeat" and contexts:
        contexts = contexts[:1] * 5
    elif mode == "conflict" and case.id == "q01":
        contexts.append({**contexts[0], "text": "Different text under the same ID."})
    elif mode in {"wrong_documents", "rank_k"} and contexts:
        noise = next(chunks[:5] for doc_id, chunks in corpus.items()
                     if doc_id not in labels and len(chunks) >= 5)
        unrelated = [asdict(chunk) for chunk in noise]
        contexts = unrelated if mode == "wrong_documents" else unrelated[:4] + contexts[:1]
    elif mode == "partial_coverage" and case.id == "q23":
        contexts = contexts[:1]
    elif mode in {"wrong_passages", "wrong_answer_and_passages"} and contexts:
        if case.id in WRONG_ANCHOR_PASSAGES:
            contexts = [asdict(corpus[doc_id][i]) for doc_id, i in WRONG_ANCHOR_PASSAGES[case.id]]
        else:
            contexts = [{**chunk, "text": "Ice grains form Saturn's rings."} for chunk in contexts]
    if mode in {"wrong_answer", "wrong_answer_and_passages"} and not refused:
        answer = "Every notice period is 100 years."
    return {"answer": answer, "refused": refused, "contexts": contexts}


@pytest.fixture
def evaluate(frozen_cases, corpus):
    by_question = {case.input["question"]: case for case in frozen_cases}

    async def run(mode):
        def target(request):
            body = json.loads(request.content)
            case = by_question[body["question"]]
            return httpx.Response(200, json=response_for(case, corpus, mode))

        policy = load_policies(DEFAULT_POLICY_DIR)["rag-release"]
        registry = PluginRegistry()
        registry.register(RagPlugin(transport=httpx.MockTransport(target)))
        spec = RunSpec(
            run_id="local-release-control", plugin_id="rag", connector_id="http",
            connector_config={"url": "https://fixture.invalid/query", "top_k": 5},
            cases=frozen_cases, dataset_checksum=dataset_checksum(frozen_cases), seed=7,
        )
        result = await run_evaluation(spec, registry)
        manifest = result.manifest
        assert manifest.dataset_checksum == DATASET_CHECKSUM
        assert manifest.case_count == 45
        assert (policy.version, policy.checksum) == ("2", POLICY_CHECKSUM)
        assert manifest.core_version == CORE_VERSION
        assert manifest.plugin_version == manifest.connector_version == "1.1.0"
        assert manifest.check_versions == {
            PRECISION: "1.1.0",
            RECALL: "1.0.0",
            "mrr": "1.0.0",
            POOLED: "1.0.0",
            ANSWERABLE: "1.0.0",
            UNANSWERABLE: "1.0.0",
        }
        return result, certify(result.metrics, policy)

    return run


def assert_subgroups(run, *, unanswerable_passes):
    for metric_id, passes, n, excluded in [
        (POOLED, 34 + unanswerable_passes, 45, 0),
        (ANSWERABLE, 34, 34, 11),
        (UNANSWERABLE, unanswerable_passes, 11, 34),
    ]:
        metric = run.metrics[metric_id]
        assert metric.value == pytest.approx(passes / n)
        assert metric.n == n
        assert metric.counts[Verdict.NOT_APPLICABLE] == excluded
        assert metric.interval.method == "Wilson score interval"
        assert metric.interval.low < metric.value <= metric.interval.high


async def test_oracle_certifies_under_rag_release_v2(evaluate):
    run, decision = await evaluate("oracle")

    assert decision.status is CertificationStatus.CERTIFIED
    assert all(gate.status is GateStatus.PASS for gate in decision.gates)
    assert all(run.metrics[metric_id].value == 1.0 for metric_id in RETRIEVAL)
    assert_subgroups(run, unanswerable_passes=11)


@pytest.mark.parametrize(("mode", "gates"), [
    ("always_answering", (POOLED,)),  # All 11 unanswerable questions get answers.
    ("repeat", (PRECISION,)),  # A single credited slot out of five is below 0.40.
    ("wrong_documents", RETRIEVAL),  # A correct answer cannot make unlabelled documents relevant.
    ("rank_k", (PRECISION, "mrr")),  # First labelled document is at rank five.
])
async def test_defective_targets_fail_the_expected_release_gates(evaluate, mode, gates):
    run, decision = await evaluate(mode)

    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert tuple(gate.metric for gate in decision.gates if gate.status is GateStatus.FAIL) == gates
    assert not any(result.verdict is Verdict.ERROR for result in run.results)


@pytest.mark.parametrize(("mode", "n_errors", "reason"), [
    ("blank", 34, "non-refusal must contain a non-blank answer"),
    ("whitespace", 34, "non-refusal must contain a non-blank answer"),
    ("conflict", 1, "repeats a chunk_id with different text"),
])
async def test_invalid_responses_fail_the_zero_error_gate(evaluate, mode, n_errors, reason):
    run, decision = await evaluate(mode)

    assert decision.status is CertificationStatus.NOT_CERTIFIED
    assert [gate.metric for gate in decision.gates if gate.status is GateStatus.FAIL] == [
        *RETRIEVAL, POOLED,
    ]
    assert all("exceeds the allowed 0.0%" in message for message in decision.reasons)
    for check_id in run.manifest.check_versions:
        errors = [result for result in run.results
                  if result.check_id == check_id and result.verdict is Verdict.ERROR]
        assert len(errors) == n_errors
        assert run.metrics[check_id].counts[Verdict.ERROR] == n_errors
        for result in errors:
            assert result.score is None
            assert reason in result.reason
            assert result.observation_ref == f"observation:{result.case_id}"


async def test_two_missed_refusals_pass_pooled_gate_but_appear_in_subgroups(evaluate):
    run, decision = await evaluate("two_unanswerables_answered")

    assert decision.status is CertificationStatus.CERTIFIED
    assert {gate.metric for gate in decision.gates}.isdisjoint({ANSWERABLE, UNANSWERABLE})
    assert_subgroups(run, unanswerable_passes=9)


async def test_partial_document_coverage_fails_case_recall_and_can_pass_release(evaluate):
    run, decision = await evaluate("partial_coverage")

    assert decision.status is CertificationStatus.CERTIFIED
    q23 = {result.check_id: result for result in run.results if result.case_id == "q23"}
    assert q23[PRECISION].score == q23["mrr"].score == 1.0
    assert q23[RECALL].score == 0.5 and q23[RECALL].verdict is Verdict.FAIL
    assert q23[RECALL].evidence["missing_doc_ids"] == ["working-remotely"]
    assert run.metrics[RECALL].value == pytest.approx(33.5 / 34)


@pytest.mark.parametrize("mode", ["wrong_passages", "wrong_answer_and_passages", "wrong_answer"])
async def test_wrong_passages_or_answers_can_certify_known_limit_of_document_labels(evaluate, mode):
    run, decision = await evaluate(mode)

    assert decision.status is CertificationStatus.CERTIFIED
    assert all(run.metrics[metric_id].value == 1.0 for metric_id in (*RETRIEVAL, POOLED))
