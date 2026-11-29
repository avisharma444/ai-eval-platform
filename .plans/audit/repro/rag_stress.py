"""Replay sanitized audit scenarios with the real RAG connector and release policy."""

import argparse
import asyncio
import json
import math
from pathlib import Path

import httpx
from app.core.certification import certify
from app.core.contracts import TestCase
from app.core.hashing import dataset_checksum
from app.core.orchestrator import RunSpec, run_evaluation
from app.core.registry import PluginRegistry
from app.plugins.rag.plugin import RagPlugin
from app.services.policies import load_policies
from rag_demo.corpus import chunk_document, load_corpus

AUDIT = Path(__file__).resolve().parents[1]
REPO = Path.cwd()
CASES = [
    json.loads(line)
    for line in (REPO / "data/testsets/rag-policy-v1.jsonl").read_text().splitlines()
]
INDEX = {row["input"]["question"]: row for row in CASES}
DOCS = {doc.doc_id: chunk_document(doc) for doc in load_corpus(REPO / "data/corpus/clef-handbook")}
METRICS = ("context_precision_at_k", "context_recall", "mrr", "refusal_correctness")
MODES = (
    "functioning_oracle",
    "always_refusing",
    "always_answering",
    "irrelevant_documents",
    "irrelevant_chunks_from_relevant_docs",
    "repeat_one_relevant_chunk",
    "correct_answer_unsupported_same_doc",
    "correct_answer_unsupported_wrong_doc",
    "incorrect_answers_good_retrieval",
    "blank_answers_good_retrieval",
    "two_unanswerables_answered",
    "malformed",
    "intermittent_failures",
    "rank_k",
)


def item(chunk):
    return {k: getattr(chunk, k) for k in ("chunk_id", "doc_id", "title", "text")}


def off_label(labels):
    return next(d for d in DOCS if d not in labels and len(DOCS[d]) > 4)


def oracle_contexts(row):
    labels = row["expected"]["relevant_doc_ids"]
    key = row["case_key"]
    supported = {
        "q01": {"vacation-and-sick-leave": "15 days"},
        "q23": {"vacation-and-sick-leave": "advance", "working-remotely": "7 days"},
    }.get(key, {})
    return [
        item(next((c for c in DOCS[doc] if supported.get(doc, "\0") in c.text), DOCS[doc][0]))
        for doc in labels
    ]


def response_for(row, mode):
    labels = row["expected"]["relevant_doc_ids"]
    refused = not row["expected"]["answerable"]
    correct = row["expected"].get("reference_answer") or "The documents do not cover this."
    correct = correct if not refused else "The documents do not cover this."
    contexts = oracle_contexts(row)
    unrelated = [item(c) for c in DOCS[off_label(labels)][:5]]

    if mode == "always_refusing":
        correct, refused = "I cannot answer.", True
    if mode == "always_answering":
        correct, refused = (correct if not refused else "Yes, a fixed policy exists."), False
    if mode in {"irrelevant_documents", "correct_answer_unsupported_wrong_doc"}:
        contexts = unrelated
        if mode == "irrelevant_documents" and not refused:
            correct = "I made up this rule."
    if mode in {"irrelevant_chunks_from_relevant_docs", "correct_answer_unsupported_same_doc"}:
        if row["case_key"] == "q01":
            contexts = [item(DOCS[labels[0]][1])]
        elif row["case_key"] == "q23":
            contexts[0] = item(DOCS[labels[0]][1])
            contexts[1] = item(DOCS[labels[1]][0])
        else:
            contexts = [
                {**c, "text": "Astronomy notes: ice grains form Saturn's rings.", "score": 1.0}
                for c in contexts
            ]
        if mode == "irrelevant_chunks_from_relevant_docs" and not refused:
            correct = "I made up this rule."
    if mode == "repeat_one_relevant_chunk" and contexts:
        contexts = contexts[:1] * 5
    if mode == "incorrect_answers_good_retrieval" and not refused:
        correct = "Every applicable benefit is exactly zero and every notice period is 100 years."
    if mode == "blank_answers_good_retrieval":
        correct = ""
    if mode == "two_unanswerables_answered" and row["case_key"] in UNANSWERABLE_KEYS[:2]:
        correct, refused = "The supposed policy is 100 years.", False
    if mode == "rank_k" and contexts:
        contexts = unrelated[:4] + contexts[:1]
    return {"answer": correct, "refused": refused, "contexts": contexts}


UNANSWERABLE_KEYS = [row["case_key"] for row in CASES if not row["expected"]["answerable"]]


async def target(request):
    if request.method == "GET":
        await asyncio.sleep(0.040)
        return httpx.Response(200, json={"status": "fixture-ready"})
    mode = request.url.path.strip("/")
    row = INDEX[json.loads(request.content)["question"]]
    if mode == "malformed":
        return httpx.Response(200, json={"contexts": {"expected": "list"}, "answer": 123})
    if mode == "intermittent_failures":
        if row["case_key"] in {"q01", UNANSWERABLE_KEYS[0]}:
            return httpx.Response(503, text="fixture outage")
        if row["case_key"] == "q03":
            await asyncio.sleep(0.180)
    return httpx.Response(200, json=response_for(row, mode))


async def run_scenarios(modes, policy):
    registry = PluginRegistry()
    registry.register(RagPlugin(transport=httpx.MockTransport(target)))
    cases = [
        TestCase(
            id=row["case_key"],
            input=row["input"],
            expected=row["expected"],
            metadata=row["metadata"],
        )
        for row in CASES
    ]
    checksum = dataset_checksum(cases)
    output = {}
    for mode in modes:
        spec = RunSpec(
            run_id="synthetic-audit",
            plugin_id="rag",
            connector_id="http",
            connector_config={"url": f"https://fixture.invalid/{mode}", "top_k": 5},
            cases=cases,
            dataset_checksum=checksum,
            seed=7,
            timeout_s=0.1 if mode == "intermittent_failures" else 30,
        )
        run = await run_evaluation(spec, registry)
        decision = certify(run.metrics, policy)
        output[mode] = {
            "decision": decision.status.value,
            "scores": {
                check_id: run.metrics[check_id].value
                for check_id in METRICS
                if check_id in run.metrics
            },
            "failed_gates": [gate.metric for gate in decision.gates if gate.status.value != "PASS"],
            "anchors": {
                case_id: {
                    result.check_id: result.score
                    for result in run.results
                    if result.case_id == case_id
                }
                for case_id in ("q01", "q23")
            },
        }
    return {"dataset_checksum": checksum, "policy_checksum": policy.checksum, "scenarios": output}


def verify_baseline(output):
    baseline = json.loads((AUDIT / "evidence/baseline.json").read_text())["rag_local"]
    for scenario, result in output["scenarios"].items():
        old = baseline["scenarios"][scenario]
        assert result["decision"] == old["decision"], scenario
        assert result["failed_gates"] == old["failed_gates"], scenario
        assert result["anchors"] == old["anchors"], scenario
        for name, value in result["scores"].items():
            expected = old["scores"][name]
            assert (value is None and expected is None) or (
                value is not None and expected is not None and math.isclose(value, expected)
            ), (scenario, name)
    assert output["dataset_checksum"] == baseline["dataset_checksum"]
    assert output["policy_checksum"] == baseline["policy_checksum"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choices = MODES
    parser.add_argument("--scenario", choices=choices, action="append")
    parser.add_argument("--policy", default="rag-release")
    parser.add_argument("--expect-baseline", action="store_true")
    args = parser.parse_args()
    policy = load_policies(REPO / "configs/policies")[args.policy]
    output = asyncio.run(run_scenarios(args.scenario or choices, policy))
    if args.expect_baseline:
        verify_baseline(output)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
