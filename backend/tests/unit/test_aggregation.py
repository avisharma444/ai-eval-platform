import pytest

from app.core.aggregation import aggregate, bootstrap_mean_interval, percentile
from app.core.contracts import CaseCheck, CheckResult, Observation, RunCheck
from app.core.enums import Aggregation, MetricStatus, Verdict


class MeanCheck(CaseCheck):
    id = "m"
    version = "1"
    aggregation = Aggregation.MEAN_SCORE

    async def evaluate(self, context):  # pragma: no cover - not called
        raise NotImplementedError


class RateCheck(CaseCheck):
    id = "r"
    version = "1"
    aggregation = Aggregation.PASS_RATE

    async def evaluate(self, context):  # pragma: no cover - not called
        raise NotImplementedError


class WholeRunCheck(RunCheck):
    id = "w"
    version = "1"

    async def evaluate(self, context):  # pragma: no cover - not called
        raise NotImplementedError


def res(check_id, case_id, verdict, score=None):
    return CheckResult(check_id=check_id, case_id=case_id, verdict=verdict, score=score,
                       reason="test")


def ok_obs(case_id, latency_ms=10.0):
    return Observation(case_id=case_id, payload={}, latency_ms=latency_ms)


def failed_obs(case_id):
    return Observation(case_id=case_id, payload=None, latency_ms=None, error="boom")


def test_percentile_linear_interpolation_known_values():
    values = list(range(1, 11))
    assert percentile(values, 50) == pytest.approx(5.5)
    assert percentile(values, 95) == pytest.approx(9.55)
    assert percentile([10, 0], 50) == 5  # input order does not matter
    assert percentile([7], 95) == 7


def test_not_applicable_is_excluded_from_mean_not_zero():
    results = [res("m", "a", Verdict.PASS, 1.0), res("m", "b", Verdict.FAIL, 0.5),
               res("m", "c", Verdict.NOT_APPLICABLE), res("m", "d", Verdict.NOT_APPLICABLE)]

    metric = aggregate([MeanCheck()], results, [], seed=0)["m"]

    assert metric.value == pytest.approx(0.75)  # treating N/A as 0 would give 0.375
    assert metric.n == 2
    assert metric.counts[Verdict.NOT_APPLICABLE] == 2
    assert any("not-applicable" in note for note in metric.notes)


def test_all_not_applicable_gives_no_value_and_insufficient_evidence():
    results = [res("m", c, Verdict.NOT_APPLICABLE) for c in "abc"]

    metric = aggregate([MeanCheck()], results, [], seed=0)["m"]

    assert metric.value is None
    assert metric.status is MetricStatus.INSUFFICIENT_EVIDENCE
    assert metric.pass_rate is None and metric.error_rate is None


def test_errors_are_not_scored_as_zero_but_count_as_failures():
    results = [res("m", "a", Verdict.PASS, 1.0), res("m", "b", Verdict.PASS, 1.0),
               res("m", "c", Verdict.ERROR)]

    metric = aggregate([MeanCheck()], results, [], seed=0)["m"]

    assert metric.value == pytest.approx(1.0)
    assert metric.error_rate == pytest.approx(1 / 3)
    assert metric.pass_rate == pytest.approx(2 / 3)


def test_pass_rate_counts_errors_as_failures():
    results = [res("r", "a", Verdict.PASS), res("r", "b", Verdict.PASS),
               res("r", "c", Verdict.FAIL), res("r", "d", Verdict.ERROR),
               res("r", "e", Verdict.NOT_APPLICABLE)]

    metric = aggregate([RateCheck()], results, [], seed=0)["r"]

    assert metric.value == pytest.approx(0.5)  # 2 passes out of 4 judged
    assert metric.pass_rate == pytest.approx(0.5)


def test_bootstrap_interval_is_seeded_and_brackets_the_mean():
    values = [0.2, 0.4, 0.5, 0.9, 1.0, 0.7, 0.3, 0.8, 0.6, 0.5, 0.4, 0.9]
    mean = sum(values) / len(values)

    a = bootstrap_mean_interval(values, seed=7)
    b = bootstrap_mean_interval(values, seed=7)

    assert a == b
    assert a.low <= mean <= a.high
    assert bootstrap_mean_interval([0.5], seed=7) is None


def test_metric_interval_is_identical_across_repeated_aggregation():
    results = [res("m", str(i), Verdict.PASS, i / 20) for i in range(20)]

    first = aggregate([MeanCheck()], results, [], seed=3)["m"]
    second = aggregate([MeanCheck()], results, [], seed=3)["m"]

    assert first.interval is not None and first == second


def test_small_sample_is_flagged_low_confidence():
    few = [res("m", c, Verdict.PASS, 1.0) for c in "abc"]
    many = [res("m", str(i), Verdict.PASS, 1.0) for i in range(12)]

    assert aggregate([MeanCheck()], few, [], seed=0)["m"].low_confidence is True
    assert aggregate([MeanCheck()], many, [], seed=0)["m"].low_confidence is False


def test_latency_reports_p50_and_p95_and_no_mean():
    observations = [ok_obs(str(i), latency_ms=float(10 * (i + 1))) for i in range(20)]
    observations.append(failed_obs("x"))

    metrics = aggregate([], [], observations, seed=0)

    samples = [10.0 * (i + 1) for i in range(20)]
    assert metrics["latency_p50_ms"].value == pytest.approx(percentile(samples, 50))
    assert metrics["latency_p95_ms"].value == pytest.approx(percentile(samples, 95))
    assert metrics["latency_p95_ms"].n == 20
    assert any("1 failed call" in note for note in metrics["latency_p50_ms"].notes)
    assert not any(word in key for key in metrics for word in ("mean", "avg", "average"))


def test_p95_from_few_samples_is_low_confidence():
    metrics = aggregate([], [], [ok_obs(str(i)) for i in range(12)], seed=0)

    assert metrics["latency_p50_ms"].low_confidence is False
    assert metrics["latency_p95_ms"].low_confidence is True


def test_latency_with_no_successful_calls_is_insufficient_evidence():
    metrics = aggregate([], [], [failed_obs("a")], seed=0)

    assert metrics["latency_p95_ms"].value is None
    assert metrics["latency_p95_ms"].status is MetricStatus.INSUFFICIENT_EVIDENCE


def test_run_check_not_applicable_is_insufficient_evidence():
    result = CheckResult(check_id="w", verdict=Verdict.NOT_APPLICABLE,
                         reason="no sensitive attribute declared")

    metric = aggregate([WholeRunCheck()], [result], [], seed=0)["w"]

    assert metric.value is None and metric.status is MetricStatus.INSUFFICIENT_EVIDENCE
    assert "no sensitive attribute declared" in metric.notes[0]


def test_run_check_error_counts_as_failure():
    result = CheckResult(check_id="w", verdict=Verdict.ERROR, reason="crashed")

    metric = aggregate([WholeRunCheck()], [result], [], seed=0)["w"]

    assert metric.value is None and metric.error_rate == 1.0 and metric.pass_rate == 0.0
