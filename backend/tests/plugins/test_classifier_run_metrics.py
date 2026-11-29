"""Known-answer and error cases for the Option C run metrics."""

import math

import pytest

from app.core.aggregation import aggregate, bootstrap_mean_interval
from app.core.enums import Verdict
from app.core.hashing import derive_seed
from app.plugins.classifier.checks import (
    F1,
    AccuracyBootstrap,
    Auc,
    BrierScore,
    EqualOpportunityGap,
    Psi,
    SelectionRateRatio,
)
from tests.plugins.test_classifier_checks import run

FAIRNESS = {"sensitive_attribute": "group"}
ROWS = [(1, 0.9, "a"), (1, 0.5, "a"), (1, 0.4, "b"), (0, 0.8, "a"),
        (0, 0.2, "b"), (0, 0.1, "b")]


@pytest.mark.parametrize(("check", "value"), [(F1(), 2 / 3), (AccuracyBootstrap(), 2 / 3)])
async def test_thresholded_metrics_bootstrap_label_prediction_pairs(check, value):
    first = await check.evaluate(run(ROWS, {"min": 0.7}, seed=19))
    again = await check.evaluate(run(ROWS, {"min": 0.7}, seed=19))

    assert first.verdict is Verdict.FAIL
    assert first.score == pytest.approx(value)  # score exactly 0.5 counts as positive
    assert first.evidence["confusion"] == {"tp": 2, "fp": 1, "fn": 1, "tn": 2}
    assert first.interval == again.interval
    assert first.interval.confidence == 0.95
    assert first.interval.low < first.score < first.interval.high
    assert "bootstrap" in first.interval.method


@pytest.mark.parametrize("check", [F1(), AccuracyBootstrap()])
async def test_constant_bootstrap_results_are_flagged_low_confidence_in_the_report(check):
    rows = [(1, 0.5, None), (0, 0.49, None)]
    result = await check.evaluate(run(rows))
    metric = aggregate([check], [result], [], seed=7)[check.id]

    assert result.verdict is Verdict.PASS
    assert metric.value == 1
    assert metric.interval is None
    assert metric.low_confidence is True
    assert any("zero width" in note for note in metric.notes)


async def test_f1_is_undefined_when_neither_labels_nor_predictions_are_positive():
    result = await F1().evaluate(run([(0, 0.49, None), (0, 0.1, None)]))

    assert result.verdict is Verdict.NOT_APPLICABLE
    assert result.score is None
    assert "no positive labels or predictions" in result.reason


async def test_brier_uses_probabilities_and_includes_fixed_reliability_bins():
    rows = [(0, 0, None), (1, 0.1, None), (0, 0.19, None),
            (1, 0.9, None), (1, 1, None)]
    result = await BrierScore().evaluate(run(rows, {"max": 0.1}))

    assert result.verdict is Verdict.FAIL
    assert result.score == pytest.approx((0.9**2 + 0.19**2 + 0.1**2) / 5)
    assert "maximum" in result.reason
    bins = result.evidence["bins"]
    assert len(bins) == 10
    assert bins[1] == {
        "lower": 0.1, "upper": 0.2, "count": 2,
        "mean_score": pytest.approx(0.145), "positive_rate": 0.5,
    }
    assert bins[2]["count"] == 0
    assert bins[2]["mean_score"] is None and bins[2]["positive_rate"] is None
    assert bins[-1]["count"] == 2
    assert bins[-1]["mean_score"] == pytest.approx(0.95)


async def test_brier_bootstraps_squared_losses_with_a_derived_check_seed():
    rows = [(i % 2, i / 40, None) for i in range(40)]
    losses = [(score - label) ** 2 for label, score, _ in rows]
    check = BrierScore()
    result = await check.evaluate(run(rows, seed=19))
    other = await check.evaluate(run(rows, seed=20))

    assert result.interval is not None
    assert result.interval == bootstrap_mean_interval(
        losses, seed=derive_seed(19, "check", check.id))
    assert result.interval.confidence == 0.95
    assert result.interval.low < result.score < result.interval.high
    assert result.interval != other.interval
    assert result.score == other.score and result.evidence == other.evidence


async def test_constant_brier_losses_are_reported_with_low_confidence():
    check = BrierScore()
    result = await check.evaluate(run([(0, 0.5, None), (1, 0.5, None)]))
    metric = aggregate([check], [result], [], seed=7)[check.id]

    assert metric.value == 0.25
    assert metric.interval is None
    assert metric.low_confidence is True
    assert any("zero width" in note for note in metric.notes)


async def test_opportunity_gap_compares_true_positive_rates_over_actual_positives():
    result = await EqualOpportunityGap().evaluate(run(ROWS, FAIRNESS))

    assert result.verdict is Verdict.FAIL
    assert result.score == 1
    assert result.interval is None
    assert "group=a" in result.reason and "group=b" in result.reason
    assert result.evidence["groups"] == {
        "a": {"positives": 2, "true_positives": 2, "tpr": 1.0},
        "b": {"positives": 1, "true_positives": 0, "tpr": 0.0},
    }


@pytest.mark.parametrize("check", [SelectionRateRatio(), EqualOpportunityGap()])
async def test_both_fairness_metrics_need_their_own_sensitive_attribute(check):
    result = await check.evaluate(run(ROWS))

    assert result.verdict is Verdict.NOT_APPLICABLE
    assert result.score is None
    assert "no sensitive attribute" in result.reason


async def test_one_group_with_no_actual_positives_makes_tpr_gap_undefined():
    rows = ROWS + [(0, 0.8, "c")]
    result = await EqualOpportunityGap().evaluate(run(rows, FAIRNESS))

    assert result.verdict is Verdict.NOT_APPLICABLE
    assert result.score is None
    assert "no positive labels" in result.reason
    assert result.evidence["groups"]["c"]["tpr"] is None


async def test_tpr_gap_is_zero_when_all_groups_with_positives_select_none():
    result = await EqualOpportunityGap().evaluate(
        run([(1, 0.2, "a"), (1, 0.3, "b")], FAIRNESS))

    assert result.verdict is Verdict.PASS
    assert result.score == 0


async def test_tpr_gap_exactly_on_the_policy_bound_passes():
    rows = [(1, 0.8 if i < selected else 0.2, group)
            for group, selected in (("a", 4), ("b", 3)) for i in range(5)]
    result = await EqualOpportunityGap().evaluate(run(rows, FAIRNESS))

    assert result.verdict is Verdict.PASS
    assert result.score == 0.20


async def test_selection_ratio_exactly_on_the_policy_bound_passes():
    rows = [(1, 0.8 if i < selected else 0.2, group)
            for group, selected, n in (("a", 9, 35), ("b", 18, 49)) for i in range(n)]
    result = await SelectionRateRatio().evaluate(run(rows, {**FAIRNESS, "min": 0.70}))

    assert result.verdict is Verdict.PASS
    assert result.score == 0.70
    assert result.interval is None


@pytest.mark.parametrize("check", [SelectionRateRatio(), EqualOpportunityGap()])
@pytest.mark.parametrize(("value", "detail"), [
    (None, "missing"), ({"age": 25}, "scalar"), (["young"], "scalar"), ("  ", "blank"),
    (1, "print alike"),
])
async def test_both_fairness_metrics_reject_malformed_group_metadata(check, value, detail):
    context = run([(1, 0.9, "1"), (1, 0.7, "b")], FAIRNESS)
    context.cases[1].metadata["group"] = value

    result = await check.evaluate(context)

    assert result.verdict is Verdict.ERROR
    assert result.score is None
    assert detail in result.reason
    assert "c1" in str(result.evidence)


async def test_psi_is_zero_for_matching_proportions_and_finite_for_disjoint_distributions():
    rows = [(0, 0.1, None), (1, 0.19, None)]
    matching = await Psi().evaluate(run(rows, {"reference_scores": [0.11]}))
    shifted = await Psi().evaluate(run(rows, {"reference_scores": [1, 1, 1]}))

    assert matching.verdict is Verdict.PASS and matching.score == pytest.approx(0)
    assert shifted.verdict is Verdict.FAIL
    assert shifted.score == pytest.approx(2 * math.log(10001) / 1.001)
    assert matching.interval is None and shifted.interval is None
    assert shifted.evidence["reference_count"] == 3
    assert shifted.evidence["bins"][1]["observed_count"] == 2
    assert shifted.evidence["bins"][-1]["reference_count"] == 3


async def test_psi_without_reference_scores_is_not_applicable():
    result = await Psi().evaluate(run(ROWS))

    assert result.verdict is Verdict.NOT_APPLICABLE
    assert result.score is None
    assert "reference_scores" in result.reason


@pytest.mark.parametrize("reference", [None, [], ["0.1"], [True], [float("nan")], [1.1], "bad"])
async def test_psi_rejects_malformed_reference_settings(reference):
    with pytest.raises(ValueError, match="reference_scores"):
        await Psi().evaluate(run(ROWS, {"reference_scores": reference}))


@pytest.mark.parametrize(("check", "config"), [
    (Auc(), {}), (F1(), {}), (AccuracyBootstrap(), {}), (BrierScore(), {}),
    (SelectionRateRatio(), FAIRNESS), (EqualOpportunityGap(), FAIRNESS),
    (Psi(), {"reference_scores": [0.2]}),
])
async def test_failed_calls_produce_error_evidence_for_every_applicable_run_check(check, config):
    result = await check.evaluate(run(ROWS + [(0, None, "b")], config))

    assert result.verdict is Verdict.ERROR
    assert result.score is None
    assert "HTTPStatusError: 500" in result.reason
    assert result.evidence["failed_cases"] == ["c6"]


@pytest.mark.parametrize(("check", "config"), [
    (Auc(), {}), (F1(), {}), (AccuracyBootstrap(), {}), (BrierScore(), {}),
    (SelectionRateRatio(), FAIRNESS), (EqualOpportunityGap(), FAIRNESS),
    (Psi(), {"reference_scores": [0.2]}),
])
async def test_empty_run_context_returns_not_applicable(check, config):
    result = await check.evaluate(run([], config))

    assert result.verdict is Verdict.NOT_APPLICABLE
    assert result.score is None
    assert result.reason


@pytest.mark.parametrize(("check", "config", "field"), [
    (F1(), {}, "label"), (AccuracyBootstrap(), {}, "score"), (BrierScore(), {}, "label"),
    (EqualOpportunityGap(), FAIRNESS, "label"), (Psi(), {"reference_scores": [0.2]}, "score"),
])
async def test_new_checks_refuse_malformed_labels_or_scores(check, config, field):
    context = run(ROWS, config)
    if field == "label":
        context.cases[0].expected[field] = "1"
    else:
        context.observations[0].payload[field] = "0.9"

    with pytest.raises(ValueError, match=field):
        await check.evaluate(context)
