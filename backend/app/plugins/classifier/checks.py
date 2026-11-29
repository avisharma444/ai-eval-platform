"""Binary-classifier checks. Release bounds live in the certification policy.

A failed call makes each applicable run-level check ERROR. AUC with one class
and fairness without a declared attribute remain inapplicable by definition.
Case accuracy retains its Wilson interval through the core's pass-rate aggregation.
"""

from __future__ import annotations

import math
import random
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Sequence
from fractions import Fraction
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, field_validator

from app.core.aggregation import bootstrap_mean_interval, percentile
from app.core.contracts import (
    CaseCheck,
    CaseContext,
    CheckResult,
    Interval,
    RunCheck,
    RunContext,
    TestCase,
)
from app.core.enums import Aggregation, Verdict
from app.core.hashing import derive_seed
from app.plugins.classifier.schemas import ClassifierExpected, PredictionResponse

DEFAULT_THRESHOLD = 0.5
DEFAULT_MIN_AUC = 0.7
DEFAULT_MIN_RATIO = 0.8  # the "four-fifths" rule of thumb
BOOTSTRAP_RESAMPLES = 2000
CONFIDENCE = 0.95
SCORE_BIN_EDGES = tuple(i / 10 for i in range(11))
PSI_SMOOTHING = 0.0001
Probability = Annotated[StrictFloat, Field(ge=0, le=1)]


class _Config(BaseModel):
    """Per-run settings of one check. Unknown keys are refused, so a misspelt
    `sensitive_attribute` raises (an ERROR) instead of silently switching fairness off."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, hide_input_in_errors=True)


class AccuracyConfig(_Config):
    threshold: float = Field(default=DEFAULT_THRESHOLD, ge=0, le=1)


class AucConfig(_Config):
    min: float = Field(default=DEFAULT_MIN_AUC, ge=0, le=1)


class F1Config(AccuracyConfig):
    min: float = Field(default=0.72, ge=0, le=1)


class AccuracyBootstrapConfig(AccuracyConfig):
    min: float = Field(default=0.64, ge=0, le=1)


class BrierConfig(_Config):
    max: float = Field(default=0.24, ge=0, le=1)


class _FairnessConfig(AccuracyConfig):
    sensitive_attribute: str | None = Field(default=None, min_length=1)

    @field_validator("sensitive_attribute")
    @classmethod
    def _nonblank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("sensitive_attribute must name a metadata key")
        return value


class FairnessConfig(_FairnessConfig):
    min: float = Field(default=DEFAULT_MIN_RATIO, ge=0, le=1)


class EqualOpportunityConfig(_FairnessConfig):
    max: float = Field(default=0.20, ge=0, le=1)


class PsiConfig(_Config):
    # Omitting the baseline is allowed. A supplied baseline must be a nonempty array.
    reference_scores: list[Probability] = Field(default_factory=list, min_length=1)
    max: float = Field(default=0.25, ge=0)


def _score(payload: dict[str, Any] | None) -> float:
    return float(PredictionResponse.model_validate(payload).score)


def _label(case: TestCase) -> int:
    return ClassifierExpected.model_validate(case.expected or {}).label


def _failed(check_id: str, context: RunContext) -> CheckResult | None:
    failed = [o for o in context.observations if not o.ok]
    if not failed:
        return None
    shown = ", ".join(o.case_id for o in failed[:5]) + (", ..." if len(failed) > 5 else "")
    return CheckResult(
        check_id=check_id, verdict=Verdict.ERROR,
        reason=f"{len(failed)} of {len(context.observations)} calls failed ({shown}; first "
               f"error: {failed[0].error}); a metric over the remaining cases would hide them",
        evidence={"failed_cases": [o.case_id for o in failed],
                  "errors": {o.case_id: o.error for o in failed}})


def _not_applicable(check_id: str, reason: str, **evidence: Any) -> CheckResult:
    return CheckResult(check_id=check_id, verdict=Verdict.NOT_APPLICABLE,
                       reason=reason, evidence=evidence)


def _bootstrap_interval(values: list[float], method: str) -> Interval:
    tail = (1 - CONFIDENCE) / 2 * 100
    return Interval(low=percentile(values, tail), high=percentile(values, 100 - tail),
                    confidence=CONFIDENCE, method=method)


def _score_bin(score: float) -> int:
    # Bins are left-closed and right-open, with 1.0 included in the final bin.
    return min(bisect_right(SCORE_BIN_EDGES, score) - 1, len(SCORE_BIN_EDGES) - 2)


def roc_auc(positives: Sequence[float], negatives: Sequence[float]) -> float:
    """P(a random positive scores above a random negative), ties counting half.
    Rank form of the Mann-Whitney statistic: O(n log n)."""
    pooled = sorted([(s, 1) for s in positives] + [(s, 0) for s in negatives])
    rank_sum, i = 0.0, 0
    while i < len(pooled):
        j = i
        while j < len(pooled) and pooled[j][0] == pooled[i][0]:
            j += 1
        mean_rank = (i + 1 + j) / 2  # ranks i+1 .. j share their average
        rank_sum += mean_rank * sum(label for _, label in pooled[i:j])
        i = j
    n_pos, n_neg = len(positives), len(negatives)
    return (rank_sum - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)


class Accuracy(CaseCheck):
    id = "accuracy"
    version = "1.0.0"
    aggregation = Aggregation.PASS_RATE
    description = "The score, thresholded (0.5 unless configured), matches the label."

    async def evaluate(self, context: CaseContext) -> CheckResult:
        threshold = AccuracyConfig.model_validate(context.check_config).threshold
        label = _label(context.case)
        score = _score(context.observation.payload)
        predicted = 1 if score >= threshold else 0
        ok = predicted == label
        relation = ">=" if predicted else "<"
        return CheckResult(
            check_id=self.id, case_id=context.case.id,
            verdict=Verdict.PASS if ok else Verdict.FAIL, score=1.0 if ok else 0.0,
            reason=f"predicted {predicted} (score {score:g} {relation} threshold "
                   f"{threshold:g}), expected {label}",
            evidence={"score": score, "threshold": threshold, "predicted": predicted,
                      "expected": label})


class Auc(RunCheck):
    id = "auc"
    version = "1.1.0"
    description = "ROC AUC over the run, with a seeded stratified bootstrap interval."

    async def evaluate(self, context: RunContext) -> CheckResult:
        minimum = AucConfig.model_validate(context.check_config).min
        labels = [_label(case) for case in context.cases]
        if not labels:
            return _not_applicable(self.id, "AUC needs both classes; there are no cases")
        if len(set(labels)) < 2:  # preserve applicability based on labels alone
            return _not_applicable(
                self.id, f"AUC needs both classes; every case in this run is labelled {labels[0]}")
        failed = _failed(self.id, context)
        if failed:
            return failed
        positives, negatives = [], []
        for label, observation in zip(labels, context.observations, strict=True):
            (positives if label == 1 else negatives).append(_score(observation.payload))

        value = roc_auc(positives, negatives)
        rng = random.Random(derive_seed(context.seed, "check", self.id))
        resampled = [roc_auc(rng.choices(positives, k=len(positives)),
                             rng.choices(negatives, k=len(negatives)))
                     for _ in range(BOOTSTRAP_RESAMPLES)]
        interval = _bootstrap_interval(
            resampled, f"stratified percentile bootstrap, {BOOTSTRAP_RESAMPLES} resamples")
        ok = value >= minimum
        return CheckResult(
            check_id=self.id, verdict=Verdict.PASS if ok else Verdict.FAIL, score=value,
            interval=interval,
            reason=f"AUC {value:.3f} over {len(positives)} positive and {len(negatives)} "
                   f"negative cases {'meets' if ok else 'is below'} the minimum {minimum:g}",
            evidence={"positives": len(positives), "negatives": len(negatives),
                      "minimum": minimum})


Confusion = Counter[tuple[int, bool]]


def _f1(counts: Confusion) -> float | None:
    twice_tp = 2 * counts[1, True]
    denominator = twice_tp + counts[0, True] + counts[1, False]
    return twice_tp / denominator if denominator else None


def _accuracy(counts: Confusion) -> float:
    return (counts[1, True] + counts[0, False]) / sum(counts.values())


def _threshold_result(
    check_id: str, context: RunContext, metric: Callable[[Confusion], float | None],
    threshold: float, minimum: float,
) -> CheckResult:
    failed = _failed(check_id, context)
    if failed:
        return failed
    if not context.cases:
        return _not_applicable(check_id, "no cases to compare with predictions")

    pairs = [(_label(case), _score(obs.payload) >= threshold)
             for case, obs in zip(context.cases, context.observations, strict=True)]
    counts = Counter(pairs)
    evidence = {
        "cases": len(pairs), "threshold": threshold, "minimum": minimum,
        "confusion": {"tp": counts[1, True], "fp": counts[0, True],
                      "fn": counts[1, False], "tn": counts[0, False]},
    }
    value = metric(counts)
    if value is None:
        return _not_applicable(check_id, "F1 has no positive labels or predictions", **evidence)

    # Resample whole prediction-label pairs. F1 resamples with a zero denominator
    # are excluded, so its percentile interval is conditional on F1 being defined.
    rng = random.Random(derive_seed(context.seed, "check", check_id))
    resampled = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        estimate = metric(Counter(rng.choices(pairs, k=len(pairs))))
        if estimate is not None:
            resampled.append(estimate)
    evidence["bootstrap_resamples"] = BOOTSTRAP_RESAMPLES
    evidence["defined_resamples"] = len(resampled)
    interval = None
    if resampled:
        interval = _bootstrap_interval(
            resampled, f"paired percentile bootstrap, {len(resampled)} of "
                       f"{BOOTSTRAP_RESAMPLES} resamples defined")
    ok = value >= minimum
    return CheckResult(
        check_id=check_id, verdict=Verdict.PASS if ok else Verdict.FAIL, score=value,
        interval=interval, evidence=evidence,
        reason=f"{check_id} {value:.3f} over {len(pairs)} cases "
               f"{'meets' if ok else 'is below'} the minimum {minimum:g}")


class F1(RunCheck):
    id = "f1"
    version = "1.0.0"
    description = "Positive-class F1 with a seeded paired bootstrap interval."

    async def evaluate(self, context: RunContext) -> CheckResult:
        config = F1Config.model_validate(context.check_config)
        return _threshold_result(self.id, context, _f1, config.threshold, config.min)


class AccuracyBootstrap(RunCheck):
    id = "accuracy_bootstrap"
    version = "1.0.0"
    description = "Fraction of correct predictions with a seeded paired bootstrap interval."

    async def evaluate(self, context: RunContext) -> CheckResult:
        config = AccuracyBootstrapConfig.model_validate(context.check_config)
        return _threshold_result(self.id, context, _accuracy, config.threshold, config.min)


class BrierScore(RunCheck):
    id = "brier_score"
    version = "1.1.0"
    description = "Mean squared probability error with a seeded bootstrap and reliability bins."

    async def evaluate(self, context: RunContext) -> CheckResult:
        maximum = BrierConfig.model_validate(context.check_config).max
        failed = _failed(self.id, context)
        if failed:
            return failed
        if not context.cases:
            return _not_applicable(self.id, "calibration needs at least one labelled prediction")

        buckets: list[list[tuple[float, int]]] = [[] for _ in SCORE_BIN_EDGES[:-1]]
        losses = []
        for case, obs in zip(context.cases, context.observations, strict=True):
            score, label = _score(obs.payload), _label(case)
            buckets[_score_bin(score)].append((score, label))
            losses.append((score - label) ** 2)
        bins = [
            {"lower": SCORE_BIN_EDGES[i], "upper": SCORE_BIN_EDGES[i + 1], "count": len(bucket),
             "mean_score": (
                 math.fsum(score for score, _ in bucket) / len(bucket) if bucket else None
             ),
             "positive_rate": sum(label for _, label in bucket) / len(bucket) if bucket else None}
            for i, bucket in enumerate(buckets)
        ]
        value = math.fsum(losses) / len(losses)
        interval = bootstrap_mean_interval(losses, seed=derive_seed(context.seed, "check", self.id))
        ok = value <= maximum
        return CheckResult(
            check_id=self.id, verdict=Verdict.PASS if ok else Verdict.FAIL, score=value,
            interval=interval,
            reason=f"Brier score {value:.3f} over {len(losses)} cases "
                   f"{'meets' if ok else 'exceeds'} the maximum {maximum:g}",
            evidence={"cases": len(losses), "maximum": maximum, "bins": bins})


def _fairness_groups(
    check_id: str, context: RunContext, config: _FairnessConfig,
) -> dict[str, list[tuple[TestCase, bool]]] | CheckResult:
    attribute = config.sensitive_attribute
    if attribute is None:
        return _not_applicable(
            check_id, "no sensitive attribute is declared for this run "
                      "(check_config.sensitive_attribute), so fairness is not applicable")
    failed = _failed(check_id, context)
    if failed:
        return failed
    missing = [case.id for case in context.cases if case.metadata.get(attribute) is None]
    if missing:
        shown = ", ".join(missing[:5]) + (", ..." if len(missing) > 5 else "")
        return CheckResult(
            check_id=check_id, verdict=Verdict.ERROR,
            reason=f"the declared sensitive attribute '{attribute}' is missing from "
                   f"{len(missing)} case(s): {shown}",
            evidence={"attribute": attribute, "missing_cases": missing})

    groups: dict[str, list[tuple[TestCase, bool]]] = {}
    group_types: dict[str, type] = {}
    for case, obs in zip(context.cases, context.observations, strict=True):
        value = case.metadata[attribute]
        error = None
        if not isinstance(value, (str, bool, int, float)):
            error = "must be a JSON scalar (string, boolean or number)"
        elif isinstance(value, float) and not math.isfinite(value):
            error = "must be finite"
        elif isinstance(value, str) and not value.strip():
            error = "must not be blank"
        if error:
            return CheckResult(
                check_id=check_id, verdict=Verdict.ERROR,
                reason=f"'{attribute}' in case {case.id} {error}",
                evidence={"attribute": attribute, "invalid_cases": [case.id]})
        group = str(value)
        if group_types.setdefault(group, type(value)) is not type(value):
            return CheckResult(
                check_id=check_id, verdict=Verdict.ERROR,
                reason=f"values of '{attribute}' of different types print alike ({group!r}), "
                       "so their groups cannot be told apart; use one type per group",
                evidence={"attribute": attribute, "conflicting_cases": [
                    groups[group][0][0].id, case.id]})
        groups.setdefault(group, []).append((case, _score(obs.payload) >= config.threshold))
    return dict(sorted(groups.items()))


class SelectionRateRatio(RunCheck):
    id = "selection_rate_ratio"
    version = "1.1.0"
    description = ("Lowest group selection rate / highest, over the sensitive attribute "
                   "declared in check_config; not applicable when none is declared.")

    async def evaluate(self, context: RunContext) -> CheckResult:
        config = FairnessConfig.model_validate(context.check_config)
        members = _fairness_groups(self.id, context, config)
        if isinstance(members, CheckResult):
            return members
        if not members:
            return _not_applicable(self.id, "selection-rate ratio needs at least two groups")
        attribute, threshold = config.sensitive_attribute, config.threshold
        groups = {}
        rates = {}
        for group, rows in members.items():
            n, selected = len(rows), sum(predicted for _, predicted in rows)
            rates[group] = Fraction(selected, n)
            groups[group] = {"cases": n, "selected": selected, "rate": float(rates[group])}
        if len(groups) < 2:
            return CheckResult(
                check_id=self.id, verdict=Verdict.NOT_APPLICABLE,
                reason=f"only one group of '{attribute}' ({next(iter(groups))}) is in this "
                       "run; a ratio needs two", evidence={"groups": groups})
        low = min(rates, key=rates.__getitem__)
        # on ties, the last group: equal rates still name two different groups
        high = max(reversed(rates), key=rates.__getitem__)
        if rates[high] == 0:
            return CheckResult(
                check_id=self.id, verdict=Verdict.NOT_APPLICABLE,
                reason=f"no case was selected in any group (threshold {threshold:g}), so the "
                       "ratio is undefined", evidence={"groups": groups})

        ratio = float(rates[low] / rates[high])
        minimum = config.min
        ok = ratio >= minimum
        return CheckResult(
            check_id=self.id, verdict=Verdict.PASS if ok else Verdict.FAIL, score=ratio,
            reason=f"selection rate {groups[low]['rate']:.2f} for {attribute}={low} vs "
                   f"{groups[high]['rate']:.2f} for {attribute}={high}: ratio {ratio:.2f} "
                   f"{'meets' if ok else 'is below'} the minimum {minimum:g}",
            evidence={"attribute": attribute, "threshold": threshold, "minimum": minimum,
                      "groups": groups})


class EqualOpportunityGap(RunCheck):
    id = "equal_opportunity_gap"
    version = "1.0.0"
    description = "Largest minus smallest true positive rate across declared sensitive groups."

    async def evaluate(self, context: RunContext) -> CheckResult:
        config = EqualOpportunityConfig.model_validate(context.check_config)
        members = _fairness_groups(self.id, context, config)
        if isinstance(members, CheckResult):
            return members

        groups = {}
        rates: dict[str, Fraction] = {}
        for group, rows in members.items():
            positives = [predicted for case, predicted in rows if _label(case) == 1]
            true_positives = sum(positives)
            rate = Fraction(true_positives, len(positives)) if positives else None
            if rate is not None:
                rates[group] = rate
            groups[group] = {"positives": len(positives), "true_positives": true_positives,
                             "tpr": float(rate) if rate is not None else None}
        evidence = {"attribute": config.sensitive_attribute, "threshold": config.threshold,
                    "maximum": config.max, "groups": groups}
        if len(groups) < 2:
            return _not_applicable(self.id, "equal-opportunity gap needs at least two groups",
                                   **evidence)
        undefined = sorted(groups.keys() - rates.keys())
        if undefined:
            return _not_applicable(
                self.id, f"no positive labels in group(s) {', '.join(undefined)}; "
                         "each group needs positive labels to estimate its TPR", **evidence)

        low = min(rates, key=rates.__getitem__)
        high = max(reversed(rates), key=rates.__getitem__)
        # Subtract the exact proportions before conversion to preserve equality at a gate.
        gap = float(rates[high] - rates[low])
        ok = gap <= config.max
        attribute = config.sensitive_attribute
        return CheckResult(
            check_id=self.id, verdict=Verdict.PASS if ok else Verdict.FAIL, score=gap,
            reason=f"TPR {float(rates[high]):.2f} for {attribute}={high} vs "
                   f"{float(rates[low]):.2f} for {attribute}={low}: gap {gap:.2f} "
                   f"{'meets' if ok else 'exceeds'} the maximum {config.max:g}",
            evidence=evidence)


class Psi(RunCheck):
    id = "psi"
    version = "1.0.0"
    description = "Population stability index against this model's configured reference scores."

    async def evaluate(self, context: RunContext) -> CheckResult:
        config = PsiConfig.model_validate(context.check_config)
        failed = _failed(self.id, context)
        if failed:
            return failed
        if not config.reference_scores:
            return _not_applicable(
                self.id, "PSI requires check_config.psi.reference_scores for this model")
        if not context.observations:
            return _not_applicable(self.id, "PSI needs at least one observed score")

        reference = Counter(_score_bin(score) for score in config.reference_scores)
        observed = Counter(_score_bin(_score(obs.payload)) for obs in context.observations)
        n_reference, n_observed = len(config.reference_scores), len(context.observations)
        # Add the same small mass to every bin proportion, then renormalize both
        # histograms independently. This keeps logarithms finite and preserves
        # PSI = 0 for equal proportions, even when sample counts differ.
        normalizer = 1 + PSI_SMOOTHING * (len(SCORE_BIN_EDGES) - 1)
        bins = []
        edges = zip(SCORE_BIN_EDGES[:-1], SCORE_BIN_EDGES[1:], strict=True)
        for i, (lower, upper) in enumerate(edges):
            ref_share = (reference[i] / n_reference + PSI_SMOOTHING) / normalizer
            obs_share = (observed[i] / n_observed + PSI_SMOOTHING) / normalizer
            bins.append({
                "lower": lower, "upper": upper, "reference_count": reference[i],
                "observed_count": observed[i], "reference_share": ref_share,
                "observed_share": obs_share,
                "contribution": (obs_share - ref_share) * math.log(obs_share / ref_share),
            })
        value = math.fsum(bin_["contribution"] for bin_ in bins)
        ok = value <= config.max
        return CheckResult(
            check_id=self.id, verdict=Verdict.PASS if ok else Verdict.FAIL, score=value,
            reason=f"PSI {value:.3f} from {n_observed} observed and {n_reference} reference scores "
                   f"{'meets' if ok else 'exceeds'} the maximum {config.max:g}",
            evidence={"maximum": config.max, "reference_count": n_reference,
                      "observed_count": n_observed, "smoothing_mass": PSI_SMOOTHING, "bins": bins})
