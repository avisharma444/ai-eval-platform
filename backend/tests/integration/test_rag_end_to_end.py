"""The unchanged core evaluates the demo RAG bot over HTTP with the RAG plugin.

The bot runs in-process (ASGI transport) but is reached only through the HTTP
connector, exactly as a deployed third-party bot would be.
"""

import json
from pathlib import Path

import httpx
import pytest
from rag_demo.app import create_app

from app.core.contracts import TestCase
from app.core.enums import Verdict
from app.core.orchestrator import RunSpec, run_evaluation
from app.core.registry import PluginRegistry
from app.plugins.rag import RagPlugin

REPO = Path(__file__).resolve().parents[3]
RETRIEVAL_CHECKS = {"context_precision_at_k", "context_recall", "mrr"}


@pytest.fixture(scope="module")
def registry():
    app = create_app(REPO / "data/corpus/clef-handbook")
    registry = PluginRegistry()
    registry.register(RagPlugin(transport=httpx.ASGITransport(app=app)))
    return registry


@pytest.fixture(scope="module")
def cases():
    rows = [json.loads(line) for line in
            (REPO / "data/testsets/rag-policy-v1.jsonl").read_text().splitlines()]
    return [TestCase(id=r["case_key"], input=r["input"], expected=r["expected"],
                     metadata=r["metadata"]) for r in rows]


def _spec(cases):
    return RunSpec(run_id="rag-e2e", plugin_id="rag", connector_id="http",
                   connector_config={"url": "http://rag-demo/query", "top_k": 5},
                   check_config={"context_precision_at_k": {"k": 5}}, cases=cases, seed=7)


async def test_core_scores_the_rag_bot_with_honest_verdicts(registry, cases):
    result = await run_evaluation(_spec(cases), registry)

    assert not [r for r in result.results if r.verdict is Verdict.ERROR]
    unanswerable = {c.id for c in cases if not c.expected["answerable"]}
    for r in result.results:
        if r.check_id in RETRIEVAL_CHECKS and r.case_id in unanswerable:
            assert r.verdict is Verdict.NOT_APPLICABLE and r.score is None
    answerable = len(cases) - len(unanswerable)
    for check_id in RETRIEVAL_CHECKS:
        assert result.metrics[check_id].n == answerable
        assert result.metrics[check_id].interval is not None
    assert result.metrics["refusal_correctness"].n == len(cases)
    assert result.metrics["refusal_on_answerable"].n == answerable
    assert result.metrics["refusal_on_unanswerable"].n == len(unanswerable)
    assert result.metrics["latency_p95_ms"].value is not None


async def test_two_runs_over_the_same_set_give_identical_verdicts(registry, cases):
    first = await run_evaluation(_spec(cases), registry)
    second = await run_evaluation(_spec(cases), registry)

    def verdicts(run):
        return [(r.check_id, r.case_id, r.verdict, r.score, r.reason) for r in run.results]

    assert verdicts(first) == verdicts(second)
