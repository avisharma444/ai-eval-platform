"""Generic roll-up of check results and observations into metrics.

Nothing here knows what a metric means. The rules are the same for every plugin:

- NOT_APPLICABLE is excluded from every numerator and denominator.
- ERROR is excluded from score means (never scored as 0) but counts as a failure
  in the pass rate and the error rate.
- Latency is reported as p50 / p95, never as a mean.
- Score aggregates carry an interval and a low-confidence flag. Pass rates use the
  Wilson score interval, which stays honest at 0% and 100%. Mean scores use a seeded
  percentile bootstrap.
- An interval of zero width (identical values, or a run check's own degenerate
  interval) states a certainty the sample cannot give. It is not reported, and the
  metric is flagged low-confidence instead.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from statistics import NormalDist

from pydantic import BaseModel, Field

from app.core.contracts import CaseCheck, Check, CheckResult, Interval, Observation
from app.core.enums import Aggregation, CheckScope, MetricStatus, Verdict
from app.core.hashing import derive_seed

MIN_SAMPLES = 10  # below this a score aggregate is flagged low-confidence
MIN_SAMPLES_P95 = 20  # below this p95 is essentially the maximum
BOOTSTRAP_RESAMPLES = 2000
CONFIDENCE = 0.95


class MetricResult(BaseModel):
    metric_id: str
    source: str  # "check" or "core"
    scope: CheckScope
    aggregation: Aggregation | None = None
    status: MetricStatus
    value: float | None
    interval: Interval | None = None
    n: int = Field(description="number of values the value was computed from")
    counts: dict[Verdict, int] = Field(default_factory=dict)
    pass_rate: float | None = None
    error_rate: float | None = None
    low_confidence: bool = False
    notes: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Statistics helpers (pure, deterministic)
# ---------------------------------------------------------------------------


def percentile(values: Sequence[float], q: float) -> float:
    """Percentile with linear interpolation between order statistics (numpy's default)."""
    if not values:
        raise ValueError("percentile of an empty sequence")
    if not 0 <= q <= 100:
        raise ValueError("q must be within [0, 100]")
    xs = sorted(values)
    pos = (len(xs) - 1) * q / 100
    lo, hi = math.floor(pos), math.ceil(pos)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def bootstrap_mean_interval(
    values: Sequence[float],
    *,
    seed: int,
    resamples: int = BOOTSTRAP_RESAMPLES,
    confidence: float = CONFIDENCE,
) -> Interval | None:
    """Percentile-bootstrap interval for the mean. None when fewer than 2 values."""
    if len(values) < 2:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = [sum(rng.choices(values, k=n)) / n for _ in range(resamples)]
    tail = (1 - confidence) / 2 * 100
    return Interval(
        low=percentile(means, tail),
        high=percentile(means, 100 - tail),
        confidence=confidence,
        method=f"percentile bootstrap, {resamples} resamples",
    )


def wilson_interval(
    successes: int, n: int, *, confidence: float = CONFIDENCE
) -> Interval | None:
    """Wilson score interval for a proportion. None when there are no trials.

    Unlike a bootstrap or a normal approximation, it does not collapse to a point when
    every trial succeeds or every trial fails: 45 of 45 gives about [0.921, 1.0].
    """
    if not 0 < confidence < 1:
        raise ValueError("confidence must be strictly between 0 and 1")
    if n <= 0:
        return None
    if not 0 <= successes <= n:
        raise ValueError("successes must be between 0 and n")
    z = NormalDist().inv_cdf(1 - (1 - confidence) / 2)
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z / denominator * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return Interval(
        low=0.0 if successes == 0 else max(0.0, centre - half),
        high=1.0 if successes == n else min(1.0, centre + half),
        confidence=confidence,
        method="Wilson score interval",
    )


def _zero_width(interval: Interval | None) -> bool:
    return interval is not None and interval.low == interval.high


def _counts(results: Sequence[CheckResult]) -> dict[Verdict, int]:
    counts = dict.fromkeys(Verdict, 0)
    for r in results:
        counts[r.verdict] += 1
    return counts


# ---------------------------------------------------------------------------
# Metric construction
# ---------------------------------------------------------------------------


def _case_metric(check: CaseCheck, results: Sequence[CheckResult], seed: int) -> MetricResult:
    counts = _counts(results)
    passes, fails, errors = counts[Verdict.PASS], counts[Verdict.FAIL], counts[Verdict.ERROR]
    judged = passes + fails + errors
    pass_rate = passes / judged if judged else None
    error_rate = errors / judged if judged else None
    notes: list[str] = []

    if check.aggregation is Aggregation.MEAN_SCORE:
        values = [r.score for r in results
                  if r.verdict in (Verdict.PASS, Verdict.FAIL) and r.score is not None]
    else:  # PASS_RATE: errors count as failures
        values = [1.0 if r.verdict is Verdict.PASS else 0.0
                  for r in results if r.verdict is not Verdict.NOT_APPLICABLE]

    if counts[Verdict.NOT_APPLICABLE]:
        notes.append(f"{counts[Verdict.NOT_APPLICABLE]} not-applicable result(s) excluded")
    if errors:
        notes.append(f"{errors} errored result(s) count as failures")

    if not values:
        notes.append("no applicable results to aggregate")
        return MetricResult(
            metric_id=check.id, source="check", scope=CheckScope.CASE,
            aggregation=check.aggregation, status=MetricStatus.INSUFFICIENT_EVIDENCE,
            value=None, n=0, counts=counts, pass_rate=pass_rate, error_rate=error_rate,
            low_confidence=True, notes=notes,
        )

    low_confidence = len(values) < MIN_SAMPLES
    if low_confidence:
        notes.append(f"only {len(values)} value(s); below {MIN_SAMPLES} the estimate is unstable")
    if check.aggregation is Aggregation.PASS_RATE:
        interval = wilson_interval(int(sum(values)), len(values))
    else:
        interval = bootstrap_mean_interval(values, seed=derive_seed(seed, "metric", check.id))
        if _zero_width(interval):
            interval, low_confidence = None, True
            notes.append(f"all {len(values)} values are identical ({values[0]:g}): a bootstrap "
                         "interval would have zero width, which does not measure uncertainty, "
                         "so none is reported")
    return MetricResult(
        metric_id=check.id, source="check", scope=CheckScope.CASE,
        aggregation=check.aggregation, status=MetricStatus.OK,
        value=sum(values) / len(values), interval=interval,
        n=len(values), counts=counts, pass_rate=pass_rate, error_rate=error_rate,
        low_confidence=low_confidence, notes=notes,
    )


def _run_metric(check: Check, result: CheckResult) -> MetricResult:
    counts = _counts([result])
    judged = result.verdict is not Verdict.NOT_APPLICABLE
    has_value = result.verdict in (Verdict.PASS, Verdict.FAIL) and result.score is not None
    notes = [] if has_value else [f"{result.verdict.value}: {result.reason}"]
    interval = result.interval if has_value else None
    low_confidence = not has_value
    if _zero_width(interval):
        notes.append(f"the check's interval has zero width ({interval.low:g}); that does not "
                     "measure uncertainty, so none is reported")
        interval, low_confidence = None, True
    return MetricResult(
        metric_id=check.id, source="check", scope=CheckScope.RUN,
        status=MetricStatus.OK if has_value else MetricStatus.INSUFFICIENT_EVIDENCE,
        value=result.score if has_value else None, interval=interval,
        n=1 if has_value else 0, counts=counts,
        pass_rate=(1.0 if result.verdict is Verdict.PASS else 0.0) if judged else None,
        error_rate=(1.0 if result.verdict is Verdict.ERROR else 0.0) if judged else None,
        low_confidence=low_confidence, notes=notes,
    )


def _latency_metrics(observations: Sequence[Observation]) -> list[MetricResult]:
    samples = [o.latency_ms for o in observations if o.ok and o.latency_ms is not None]
    failed = sum(1 for o in observations if not o.ok)
    base_notes = [f"{failed} failed call(s) excluded from latency"] if failed else []
    out = []
    for metric_id, q, min_n in (("latency_p50_ms", 50, MIN_SAMPLES),
                                ("latency_p95_ms", 95, MIN_SAMPLES_P95)):
        notes = list(base_notes)
        if not samples:
            notes.append("no successful calls")
            out.append(MetricResult(
                metric_id=metric_id, source="core", scope=CheckScope.RUN,
                status=MetricStatus.INSUFFICIENT_EVIDENCE, value=None, n=0,
                low_confidence=True, notes=notes,
            ))
            continue
        low = len(samples) < min_n
        if low:
            notes.append(f"only {len(samples)} sample(s); below {min_n} p{q} is unreliable")
        out.append(MetricResult(
            metric_id=metric_id, source="core", scope=CheckScope.RUN, status=MetricStatus.OK,
            value=percentile(samples, q), n=len(samples), low_confidence=low, notes=notes,
        ))
    return out


def aggregate(
    checks: Sequence[Check],
    results: Sequence[CheckResult],
    observations: Sequence[Observation],
    *,
    seed: int,
) -> dict[str, MetricResult]:
    """One metric per check (in check order), followed by the core latency metrics."""
    by_check: dict[str, list[CheckResult]] = {c.id: [] for c in checks}
    for r in results:
        by_check[r.check_id].append(r)

    metrics: dict[str, MetricResult] = {}
    for check in checks:
        check_results = by_check[check.id]
        if isinstance(check, CaseCheck):
            metrics[check.id] = _case_metric(check, check_results, seed)
        else:
            if len(check_results) != 1:
                raise ValueError(f"run check '{check.id}' must have exactly one result")
            metrics[check.id] = _run_metric(check, check_results[0])
    for metric in _latency_metrics(observations):
        metrics[metric.metric_id] = metric
    return metrics
