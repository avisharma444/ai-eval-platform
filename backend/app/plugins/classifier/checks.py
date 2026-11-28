"""Checks for binary classifiers (ADR 0004: the minimal second plugin).

- `accuracy` (per case): the score, thresholded, matches the label.
- `auc` (per run): ROC AUC with a seeded, stratified bootstrap interval. It needs every
  case, so it is a run-level check.
- `selection_rate_ratio` (per run): the lowest group selection rate divided by the
  highest, over a sensitive attribute the run declares. With none declared, fairness is
  NOT_APPLICABLE, never a score.

A failed call makes the run-level checks ERROR. A metric over the remaining cases would
hide the failure, and ERROR counts as a failure everywhere. A policy's `max_error_rate`
cannot soften this: a run check has one result, so one failed call is an error rate of
100% for that metric. Accuracy, a per-case check, is tolerated case by case.

The selection-rate ratio carries no interval (not built), so its gate is flagged
borderline only when the ratio sits exactly on its bound.

Per-run settings live in `check_config` and are validated, so an unknown key is an
ERROR: `threshold` (default 0.5) for accuracy and selection, `min` for the run checks'
own pass mark, and `sensitive_attribute` for fairness. Release thresholds live in the
certification policy.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.aggregation import percentile
from app.core.contracts import CaseCheck, CaseContext, CheckResult, Interval, RunCheck, RunContext
from app.core.enums import Aggregation, Verdict
from app.core.hashing import derive_seed
from app.plugins.classifier.schemas import ClassifierExpected, PredictionResponse

DEFAULT_THRESHOLD = 0.5
DEFAULT_MIN_AUC = 0.7
DEFAULT_MIN_RATIO = 0.8  # the "four-fifths" rule of thumb
BOOTSTRAP_RESAMPLES = 2000
CONFIDENCE = 0.95


class _Config(BaseModel):
    """Per-run settings of one check. Unknown keys are refused, so a misspelt
    `sensitive_attribute` raises (an ERROR) instead of silently switching fairness off."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class AccuracyConfig(_Config):
    threshold: float = Field(default=DEFAULT_THRESHOLD, ge=0, le=1)


class AucConfig(_Config):
    min: float = Field(default=DEFAULT_MIN_AUC, ge=0, le=1)


class FairnessConfig(_Config):
    sensitive_attribute: str | None = Field(default=None, min_length=1)
    threshold: float = Field(default=DEFAULT_THRESHOLD, ge=0, le=1)
    min: float = Field(default=DEFAULT_MIN_RATIO, ge=0, le=1)


def _score(payload: dict[str, Any] | None) -> float:
    return float(PredictionResponse.model_validate(payload).score)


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
        label = ClassifierExpected.model_validate(context.case.expected or {}).label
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
    version = "1.0.0"
    description = "ROC AUC over the run, with a seeded stratified bootstrap interval."

    async def evaluate(self, context: RunContext) -> CheckResult:
        minimum = AucConfig.model_validate(context.check_config).min
        labels = [ClassifierExpected.model_validate(c.expected or {}).label
                  for c in context.cases]
        if len(set(labels)) < 2:  # decided by the labels alone, before any call is looked at
            return CheckResult(
                check_id=self.id, verdict=Verdict.NOT_APPLICABLE,
                reason=f"AUC needs both classes; every case in this run is labelled {labels[0]}")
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
        tail = (1 - CONFIDENCE) / 2 * 100
        interval = Interval(low=percentile(resampled, tail), high=percentile(resampled, 100 - tail),
                            confidence=CONFIDENCE,
                            method=f"stratified percentile bootstrap, {BOOTSTRAP_RESAMPLES} "
                                   "resamples")
        ok = value >= minimum
        return CheckResult(
            check_id=self.id, verdict=Verdict.PASS if ok else Verdict.FAIL, score=value,
            interval=interval,
            reason=f"AUC {value:.3f} over {len(positives)} positive and {len(negatives)} "
                   f"negative cases {'meets' if ok else 'is below'} the minimum {minimum:g}",
            evidence={"positives": len(positives), "negatives": len(negatives),
                      "minimum": minimum})


class SelectionRateRatio(RunCheck):
    id = "selection_rate_ratio"
    version = "1.0.0"
    description = ("Lowest group selection rate / highest, over the sensitive attribute "
                   "declared in check_config; not applicable when none is declared.")

    async def evaluate(self, context: RunContext) -> CheckResult:
        config = FairnessConfig.model_validate(context.check_config)
        attribute = config.sensitive_attribute
        if attribute is None:
            return CheckResult(
                check_id=self.id, verdict=Verdict.NOT_APPLICABLE,
                reason="no sensitive attribute is declared for this run "
                       "(check_config.sensitive_attribute), so fairness is not applicable")
        failed = _failed(self.id, context)
        if failed:
            return failed
        missing = [c.id for c in context.cases if c.metadata.get(attribute) is None]
        if missing:
            shown = ", ".join(missing[:5]) + (", ..." if len(missing) > 5 else "")
            return CheckResult(
                check_id=self.id, verdict=Verdict.ERROR,
                reason=f"the declared sensitive attribute '{attribute}' is missing from "
                       f"{len(missing)} case(s): {shown}",
                evidence={"missing_cases": missing})

        threshold = config.threshold
        counts: dict[str, list[int]] = {}
        raw_values: dict[str, set[tuple[str, Any]]] = {}
        for case, observation in zip(context.cases, context.observations, strict=True):
            value = case.metadata[attribute]
            key = str(value)
            raw_values.setdefault(key, set()).add((type(value).__name__, value))
            group = counts.setdefault(key, [0, 0])
            group[0] += 1
            group[1] += _score(observation.payload) >= threshold
        merged = sorted(k for k, values in raw_values.items() if len(values) > 1)
        if merged:
            return CheckResult(
                check_id=self.id, verdict=Verdict.ERROR,
                reason=f"values of '{attribute}' of different types print alike "
                       f"({', '.join(repr(k) for k in merged)}), so their groups cannot be "
                       "told apart; use one type per group")
        groups = {g: {"cases": n, "selected": s, "rate": s / n}
                  for g, (n, s) in sorted(counts.items())}
        if len(groups) < 2:
            return CheckResult(
                check_id=self.id, verdict=Verdict.NOT_APPLICABLE,
                reason=f"only one group of '{attribute}' ({next(iter(groups))}) is in this "
                       "run; a ratio needs two", evidence={"groups": groups})
        low = min(groups, key=lambda g: groups[g]["rate"])
        # on ties, the last group: equal rates still name two different groups
        high = max(reversed(list(groups)), key=lambda g: groups[g]["rate"])
        if groups[high]["rate"] == 0:
            return CheckResult(
                check_id=self.id, verdict=Verdict.NOT_APPLICABLE,
                reason=f"no case was selected in any group (threshold {threshold:g}), so the "
                       "ratio is undefined", evidence={"groups": groups})

        ratio = groups[low]["rate"] / groups[high]["rate"]
        minimum = config.min
        ok = ratio >= minimum
        return CheckResult(
            check_id=self.id, verdict=Verdict.PASS if ok else Verdict.FAIL, score=ratio,
            reason=f"selection rate {groups[low]['rate']:.2f} for {attribute}={low} vs "
                   f"{groups[high]['rate']:.2f} for {attribute}={high}: ratio {ratio:.2f} "
                   f"{'meets' if ok else 'is below'} the minimum {minimum:g}",
            evidence={"attribute": attribute, "threshold": threshold, "minimum": minimum,
                      "groups": groups})
