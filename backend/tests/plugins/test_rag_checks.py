"""RAG checks: precision@k, context recall, MRR, refusal correctness (R-A2, R-A3, R-A5)."""

import pytest
from pydantic import ValidationError

from app.core.contracts import CaseContext, Observation, TestCase
from app.core.enums import Verdict
from app.plugins import build_registry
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
    assert "document-label precision@5" in result.reason
    assert "2 of 5 returned chunks" in result.reason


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


async def test_one_returned_chunk_can_have_full_precision_and_partial_document_recall():
    ctx = context(relevant=("a", "b"), contexts=chunks("a"))

    precision = await ContextPrecisionAtK().evaluate(ctx)
    recall = await ContextRecall().evaluate(ctx)
    rr = await MeanReciprocalRank().evaluate(ctx)

    assert precision.score == rr.score == 1.0
    assert "1 of 1 returned chunks" in precision.reason
    assert recall.score == 0.5 and recall.verdict is Verdict.FAIL
    assert recall.evidence["missing_doc_ids"] == ["b"]


async def test_five_repeats_get_one_slot_of_precision_credit():
    [chunk] = chunks("expense-policy")
    ctx = context(contexts=[chunk] * 5)

    precision = await ContextPrecisionAtK().evaluate(ctx)
    recall = await ContextRecall().evaluate(ctx)
    rr = await MeanReciprocalRank().evaluate(ctx)

    assert precision.score == 0.2
    assert recall.score == rr.score == 1.0
    assert precision.evidence["repeat_count"] == 4
    assert "4 repeated chunk ID" in precision.reason
    assert [row["rank"] for row in precision.evidence["ranked"]] == list(range(1, 6))
    assert [row["chunk_id"] for row in precision.evidence["ranked"]] == [chunk["chunk_id"]] * 5
    assert [row["relevant"] for row in precision.evidence["ranked"]] == [True] + [False] * 4
    assert [row["duplicate"] for row in precision.evidence["ranked"]] == [False] + [True] * 4


async def test_duplicate_slots_keep_their_rank_before_and_after_the_first_hit():
    noise, hit, another_hit = chunks("other", "expense-policy", "expense-policy")
    ctx = context(contexts=[noise, noise, hit, hit, another_hit], check_config={"k": 4})

    precision = await ContextPrecisionAtK().evaluate(ctx)
    rr = await MeanReciprocalRank().evaluate(ctx)

    assert precision.score == 0.25
    assert precision.evidence["repeat_count"] == 2
    assert len(precision.evidence["ranked"]) == 4
    assert rr.score == pytest.approx(1 / 3)
    assert rr.evidence["first_relevant_rank"] == 3


async def test_first_occurrence_of_an_id_controls_precision_credit():
    [noise] = chunks("other")
    same_id_with_different_label = {**noise, "doc_id": "expense-policy"}
    ctx = context(contexts=[noise, same_id_with_different_label])

    precision = await ContextPrecisionAtK().evaluate(ctx)
    recall = await ContextRecall().evaluate(ctx)
    rr = await MeanReciprocalRank().evaluate(ctx)

    assert precision.score == 0.0
    assert recall.score == 1.0
    assert rr.score == 0.5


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
    assert "document recall@5" in result.reason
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
    assert "document label" in result.reason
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
    assert "pooled refusal correctness" in result.reason
    assert phrase in result.reason
    assert result.evidence["detection"] == "refused flag"


async def test_refusal_is_detected_from_the_answer_text_when_there_is_no_flag():
    result = await RefusalCorrectness().evaluate(
        context(answerable=False, answer="I don't know; the handbook does not cover that."))

    assert result.verdict is Verdict.PASS
    assert result.evidence["detection"] == "refusal phrase"


@pytest.mark.parametrize(("check_id", "answerable", "refused", "verdict", "phrase"), [
    ("refusal_on_answerable", True, False, Verdict.PASS, "answered an answerable question"),
    ("refusal_on_answerable", True, True, Verdict.FAIL, "over-refusal"),
    ("refusal_on_answerable", False, True, Verdict.NOT_APPLICABLE, "question is unanswerable"),
    ("refusal_on_unanswerable", False, True, Verdict.PASS, "refused an unanswerable question"),
    ("refusal_on_unanswerable", False, False, Verdict.FAIL, "documents cannot answer"),
    ("refusal_on_unanswerable", True, False, Verdict.NOT_APPLICABLE, "question is answerable"),
])
async def test_refusal_subgroups_measure_only_their_own_group(
    check_id, answerable, refused, verdict, phrase,
):
    [check] = build_registry().checks("rag", [check_id])

    result = await check.evaluate(context(answerable=answerable, refused=refused))

    assert result.check_id == check_id
    assert result.verdict is verdict
    assert phrase in result.reason
    if verdict is Verdict.NOT_APPLICABLE:
        assert result.score is None
    else:
        assert result.evidence["refused"] is refused
        assert result.evidence["answerable"] is answerable


async def test_subgroups_and_pooled_refusal_use_phrase_detection_without_a_flag():
    checks = build_registry().checks("rag", ["refusal_correctness", "refusal_on_unanswerable"])
    ctx = context(answerable=False, answer="insufficient coverage",
                  check_config={"refusal_patterns": [r"insufficient coverage"]})

    for check in checks:
        result = await check.evaluate(ctx)
        assert result.verdict is Verdict.PASS
        assert result.evidence["detection"] == "refusal phrase"


async def test_malformed_expected_values_raise_so_the_core_records_an_error():
    with pytest.raises(ValidationError):
        await ContextRecall().evaluate(context(expected={"relevant_doc_ids": ["a"]}))
    with pytest.raises(ValidationError, match="relevant document"):
        await ContextRecall().evaluate(context(expected={"answerable": True,
                                                         "relevant_doc_ids": []}))
