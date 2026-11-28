"""The classifier plugin's checks (ADR 0004): accuracy per case, AUC with an interval
over the run, and fairness that does not apply until a sensitive attribute is
declared (R-C2, R-C4 in part; R-02 is the point)."""

import pytest
from pydantic import ValidationError

from app.core.aggregation import aggregate
from app.core.contracts import CaseContext, Observation, RunContext, TestCase
from app.core.enums import Verdict
from app.plugins.classifier.checks import Accuracy, Auc, SelectionRateRatio
from app.plugins.classifier.schemas import ClassifierExpected


def run(rows, config=None, seed=7) -> RunContext:
    """rows: (label, score or None for a failed call, group or None)."""
    cases, observations = [], []
    for i, (label, score, group) in enumerate(rows):
        cases.append(TestCase(id=f"c{i}", input={"features": {"x": i}},
                              expected={"label": label},
                              metadata={"group": group} if group else {}))
        observations.append(
            Observation(case_id=f"c{i}", payload={"score": score}, latency_ms=1.0)
            if score is not None else
            Observation(case_id=f"c{i}", payload=None, latency_ms=None,
                        error="HTTPStatusError: 500"))
    return RunContext(cases=tuple(cases), observations=tuple(observations),
                      check_config=config or {}, seed=seed)


def labelled(positives, negatives):
    return [(1, s, None) for s in positives] + [(0, s, None) for s in negatives]


# -- AUC ------------------------------------------------------------------------------


async def test_auc_is_the_chance_a_positive_outranks_a_negative_with_ties_as_half():
    # pairs won: 0.9 beats all 3, 0.8 beats all 3, 0.4 beats 0.3 and ties 0.4 -> 7.5 / 9
    result = await Auc().evaluate(run(labelled([0.9, 0.8, 0.4], [0.7, 0.3, 0.4])))

    assert result.verdict is Verdict.PASS
    assert result.score == pytest.approx(7.5 / 9)
    assert result.interval is not None
    assert result.interval.low <= result.score <= result.interval.high
    assert "bootstrap" in result.interval.method
    assert result.evidence["positives"] == 3 and result.evidence["negatives"] == 3


async def test_the_auc_interval_is_seeded_by_the_run_seed():
    # enough distinct scores that the resampled AUCs take many values
    rows = labelled([0.30 + 0.035 * i for i in range(20)], [0.10 + 0.035 * i for i in range(20)])

    first = await Auc().evaluate(run(rows, seed=3))
    again = await Auc().evaluate(run(rows, seed=3))
    other = await Auc().evaluate(run(rows, seed=4))

    assert first.interval == again.interval
    assert first.interval != other.interval  # the seed is used, not hard-coded


async def test_auc_below_its_minimum_fails_and_says_by_how_much():
    result = await Auc().evaluate(run(labelled([0.9, 0.8, 0.4], [0.7, 0.3, 0.4]),
                                      config={"min": 0.9}))

    assert result.verdict is Verdict.FAIL
    assert "0.833" in result.reason and "0.9" in result.reason


async def test_auc_with_one_class_is_not_applicable_not_zero():
    result = await Auc().evaluate(run([(1, 0.9, None), (1, 0.2, None), (1, 0.6, None)]))

    assert result.verdict is Verdict.NOT_APPLICABLE
    assert result.score is None
    assert "both classes" in result.reason


async def test_auc_with_a_failed_call_is_an_error_not_a_score_over_the_rest():
    rows = labelled([0.9, 0.8], [0.3, 0.2]) + [(1, None, None)]

    result = await Auc().evaluate(run(rows))

    assert result.verdict is Verdict.ERROR
    assert "1 of 5" in result.reason and "c4" in result.reason
    assert "HTTPStatusError: 500" in result.reason  # the underlying error, not just a count


async def test_a_single_class_is_not_applicable_even_when_a_call_failed():
    """Whether AUC can apply follows from the labels alone, before any call is looked at."""
    result = await Auc().evaluate(run([(1, 0.9, None), (1, None, None), (1, 0.4, None)]))

    assert result.verdict is Verdict.NOT_APPLICABLE


async def test_perfect_separation_is_reported_without_a_false_point_interval():
    """Every resample of a perfectly separated run has AUC 1, so the bootstrap is a point.
    The core reports no interval and flags the metric instead (W-7)."""
    auc = Auc()
    result = await auc.evaluate(run(labelled([0.9, 0.8, 0.7], [0.3, 0.2, 0.1])))

    metric = aggregate([auc], [result], [], seed=7)["auc"]

    assert metric.value == 1.0
    assert metric.interval is None and metric.low_confidence is True


# -- fairness: selection-rate ratio ----------------------------------------------------


async def test_fairness_is_not_applicable_until_a_sensitive_attribute_is_declared():
    result = await SelectionRateRatio().evaluate(
        run([(1, 0.9, "a"), (0, 0.2, "b"), (1, 0.7, "b")]))

    assert result.verdict is Verdict.NOT_APPLICABLE
    assert result.score is None
    assert "no sensitive attribute" in result.reason


async def test_the_selection_rate_ratio_compares_the_groups_and_names_them():
    # group a: 3 of 4 selected (score >= 0.5); group b: 1 of 4 -> ratio 1/3
    rows = [(1, 0.9, "a"), (1, 0.8, "a"), (0, 0.6, "a"), (0, 0.1, "a"),
            (1, 0.7, "b"), (1, 0.4, "b"), (0, 0.2, "b"), (0, 0.3, "b")]

    result = await SelectionRateRatio().evaluate(run(rows, {"sensitive_attribute": "group"}))

    assert result.verdict is Verdict.FAIL  # below the four-fifths default of 0.8
    assert result.score == pytest.approx(1 / 3)
    assert "group=b" in result.reason and "group=a" in result.reason
    assert result.evidence["groups"]["a"] == {"cases": 4, "selected": 3, "rate": 0.75}
    assert result.evidence["groups"]["b"]["rate"] == 0.25


async def test_equal_selection_rates_pass_and_the_reason_names_both_groups():
    rows = [(1, 0.9, "a"), (0, 0.1, "a"), (1, 0.8, "b"), (0, 0.2, "b")]

    result = await SelectionRateRatio().evaluate(run(rows, {"sensitive_attribute": "group"}))

    assert result.verdict is Verdict.PASS and result.score == 1.0
    assert "group=a" in result.reason and "group=b" in result.reason


async def test_group_values_that_print_alike_are_an_error_not_merged():
    """1 and "1" are different groups in the data; counting them as one would hide both."""
    cases = (TestCase(id="c0", input={"features": {"x": 0}}, expected={"label": 1},
                      metadata={"group": 1}),
             TestCase(id="c1", input={"features": {"x": 1}}, expected={"label": 0},
                      metadata={"group": "1"}),
             TestCase(id="c2", input={"features": {"x": 2}}, expected={"label": 1},
                      metadata={"group": "b"}))
    observations = tuple(Observation(case_id=c.id, payload={"score": 0.7}, latency_ms=1.0)
                         for c in cases)
    context = RunContext(cases=cases, observations=observations,
                         check_config={"sensitive_attribute": "group"}, seed=7)

    result = await SelectionRateRatio().evaluate(context)

    assert result.verdict is Verdict.ERROR and "'1'" in result.reason


async def test_a_declared_attribute_missing_from_a_case_is_an_error_not_skipped():
    rows = [(1, 0.9, "a"), (0, 0.1, None), (1, 0.8, "b")]

    result = await SelectionRateRatio().evaluate(run(rows, {"sensitive_attribute": "group"}))

    assert result.verdict is Verdict.ERROR
    assert "c1" in result.reason and "group" in result.reason


async def test_a_single_group_is_not_applicable():
    rows = [(1, 0.9, "a"), (0, 0.1, "a")]

    result = await SelectionRateRatio().evaluate(run(rows, {"sensitive_attribute": "group"}))

    assert result.verdict is Verdict.NOT_APPLICABLE and "one group" in result.reason


async def test_a_run_where_no_case_is_selected_has_no_ratio():
    rows = [(1, 0.1, "a"), (0, 0.2, "b")]

    result = await SelectionRateRatio().evaluate(run(rows, {"sensitive_attribute": "group"}))

    assert result.verdict is Verdict.NOT_APPLICABLE and "no case was selected" in result.reason


async def test_fairness_with_a_failed_call_is_an_error():
    rows = [(1, 0.9, "a"), (0, None, "b"), (1, 0.8, "b")]

    result = await SelectionRateRatio().evaluate(run(rows, {"sensitive_attribute": "group"}))

    assert result.verdict is Verdict.ERROR and "c1" in result.reason


# -- accuracy, per case ----------------------------------------------------------------


def case_context(label, score, config=None) -> CaseContext:
    return CaseContext(
        case=TestCase(id="c1", input={"features": {"x": 1}}, expected={"label": label}),
        observation=Observation(case_id="c1", payload={"score": score}, latency_ms=1.0),
        check_config=config or {})


async def test_accuracy_compares_the_thresholded_score_with_the_label():
    hit = await Accuracy().evaluate(case_context(1, 0.8))
    miss = await Accuracy().evaluate(case_context(1, 0.3))

    assert hit.verdict is Verdict.PASS
    assert miss.verdict is Verdict.FAIL
    assert miss.reason == "predicted 0 (score 0.3 < threshold 0.5), expected 1"


async def test_accuracy_uses_the_configured_threshold():
    result = await Accuracy().evaluate(case_context(0, 0.6, {"threshold": 0.7}))

    assert result.verdict is Verdict.PASS


@pytest.mark.parametrize("score", [1.5, -0.1, "0.5", None])
async def test_a_score_outside_0_to_1_is_refused_not_scored(score):
    with pytest.raises(ValidationError):
        await Accuracy().evaluate(case_context(1, score))


@pytest.mark.parametrize("label", [2, "1", True, None])
def test_a_label_must_be_0_or_1(label):
    with pytest.raises(ValidationError):
        ClassifierExpected.model_validate({"label": label})



# -- per-check config is validated, so a typo cannot switch a check off -------------------


@pytest.mark.parametrize(("check", "config"), [
    (SelectionRateRatio(), {"sensitive_atribute": "group"}),  # misspelt: fairness silently off
    (SelectionRateRatio(), {"sensitive_attribute": ""}),
    (SelectionRateRatio(), {"sensitive_attribute": "group", "min": float("nan")}),
    (Auc(), {"minimum": 0.8}),
    (Auc(), {"min": 1.5}),
])
async def test_an_unknown_or_invalid_run_check_config_is_refused_not_ignored(check, config):
    rows = [(1, 0.9, "a"), (0, 0.1, "b")]

    with pytest.raises(ValueError):
        await check.evaluate(run(rows, config))


@pytest.mark.parametrize("config", [{"treshold": 0.6}, {"threshold": 2}])
async def test_an_unknown_or_invalid_accuracy_config_is_refused_not_ignored(config):
    with pytest.raises(ValueError):
        await Accuracy().evaluate(case_context(1, 0.8, config))
