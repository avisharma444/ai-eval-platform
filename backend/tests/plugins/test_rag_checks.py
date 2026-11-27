"""RAG checks: precision@k, context recall, MRR, refusal correctness (R-A2, R-A3, R-A5)."""

import pytest
from pydantic import ValidationError

from app.core.contracts import CaseContext, Observation, TestCase
from app.core.enums import Verdict
from app.plugins.rag.checks import (
    ContextPrecisionAtK,
    ContextRecall,
    MeanReciprocalRank,
    RefusalCorrectness,
)

TITLES = {"travel-policy": "Travel Policy", "expense-policy": "Expense Policy",
          "other": "Other Doc", "a": "Doc A", "b": "Doc B"}


def chunks(*doc_ids):
    return [{"chunk_id": f"{d}#{i}", "doc_id": d, "title": TITLES.get(d, d), "text": "...",
             "score": 10.0 - i} for i, d in enumerate(doc_ids)]


def context(*, answerable=True, relevant=("expense-policy",), contexts=(), answer="An answer.",
            refused=None, check_config=None, expected=None):
    if expected is None:
        expected = {"answerable": answerable,
                    "relevant_doc_ids": list(relevant) if answerable else []}
    payload = {"answer": answer, "contexts": list(contexts)}
    if refused is not None:
        payload["refused"] = refused
    return CaseContext(
        case=TestCase(id="q17", input={"question": "What is the expense limit?"},
                      expected=expected),
        observation=Observation(case_id="q17", payload=payload, latency_ms=5.0),
        check_config=check_config or {},
    )


async def test_precision_is_the_share_of_top_k_chunks_from_relevant_documents():
    ctx = context(contexts=chunks("travel-policy", "expense-policy", "travel-policy",
                                  "expense-policy", "other"))

    result = await ContextPrecisionAtK().evaluate(ctx)

    assert result.score == pytest.approx(0.4)
    assert result.verdict is Verdict.PASS
    assert [r["relevant"] for r in result.evidence["ranked"]] == [False, True, False, True, False]


async def test_precision_only_looks_at_the_top_k():
    ctx = context(contexts=chunks("travel-policy", "travel-policy", "expense-policy"),
                  check_config={"k": 2})

    result = await ContextPrecisionAtK().evaluate(ctx)

    assert result.score == 0.0 and result.verdict is Verdict.FAIL
    assert result.evidence["k"] == 2


async def test_precision_with_nothing_retrieved_is_zero_and_fails():
    result = await ContextPrecisionAtK().evaluate(context(contexts=[]))

    assert result.score == 0.0 and result.verdict is Verdict.FAIL
    assert "retrieved no chunks" in result.reason


@pytest.mark.parametrize("check", [ContextPrecisionAtK(), ContextRecall(), MeanReciprocalRank()])
async def test_retrieval_checks_do_not_apply_to_unanswerable_questions(check):
    result = await check.evaluate(context(answerable=False, contexts=chunks("other")))

    assert result.verdict is Verdict.NOT_APPLICABLE
    assert result.score is None
    assert "unanswerable" in result.reason


async def test_recall_failure_names_what_was_retrieved_and_what_was_missed():
    ctx = context(contexts=chunks("travel-policy", "travel-policy", "travel-policy"))

    result = await ContextRecall().evaluate(ctx)

    assert result.score == 0.0 and result.verdict is Verdict.FAIL
    assert "retrieved 3 chunks from 'Travel Policy'" in result.reason
    assert "none from 'expense-policy', which holds the answer" in result.reason
    assert result.evidence["missing_doc_ids"] == ["expense-policy"]


async def test_recall_is_the_share_of_relevant_documents_retrieved():
    partial = await ContextRecall().evaluate(
        context(relevant=("a", "b"), contexts=chunks("a", "other")))
    full = await ContextRecall().evaluate(
        context(relevant=("a", "b"), contexts=chunks("b", "other", "a")))

    assert partial.score == pytest.approx(0.5) and partial.verdict is Verdict.FAIL
    assert full.score == 1.0 and full.verdict is Verdict.PASS


async def test_mrr_is_the_reciprocal_rank_of_the_first_relevant_chunk():
    result = await MeanReciprocalRank().evaluate(
        context(contexts=chunks("other", "travel-policy", "expense-policy")))

    assert result.score == pytest.approx(1 / 3)
    assert "rank 3" in result.reason
    assert result.verdict is Verdict.FAIL  # default per-case minimum is 0.5


async def test_mrr_is_zero_when_no_relevant_chunk_is_retrieved():
    result = await MeanReciprocalRank().evaluate(context(contexts=chunks("other")))

    assert result.score == 0.0 and result.verdict is Verdict.FAIL


@pytest.mark.parametrize(("answerable", "refused", "verdict", "phrase"), [
    (True, False, Verdict.PASS, "answered an answerable question"),
    (True, True, Verdict.FAIL, "over-refusal"),
    (False, True, Verdict.PASS, "refused an unanswerable question"),
    (False, False, Verdict.FAIL, "answered a question the documents cannot answer"),
])
async def test_refusal_correctness_covers_all_four_outcomes(answerable, refused, verdict, phrase):
    result = await RefusalCorrectness().evaluate(
        context(answerable=answerable, refused=refused, contexts=chunks("other")))

    assert result.verdict is verdict
    assert phrase in result.reason
    assert result.evidence["detection"] == "refused flag"


async def test_refusal_is_detected_from_the_answer_text_when_there_is_no_flag():
    result = await RefusalCorrectness().evaluate(
        context(answerable=False, answer="I don't know; the handbook does not cover that."))

    assert result.verdict is Verdict.PASS
    assert result.evidence["detection"] == "refusal phrase"


async def test_malformed_expected_values_raise_so_the_core_records_an_error():
    with pytest.raises(ValidationError):
        await ContextRecall().evaluate(context(expected={"relevant_doc_ids": ["a"]}))
    with pytest.raises(ValidationError, match="relevant document"):
        await ContextRecall().evaluate(context(expected={"answerable": True,
                                                         "relevant_doc_ids": []}))
