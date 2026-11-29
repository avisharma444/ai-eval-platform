"""Deterministic content checks and case-clustered turn timing percentiles."""

from __future__ import annotations

import random
from abc import abstractmethod
from itertools import chain
from typing import Any, ClassVar

from pydantic import ValidationError

from app.core.aggregation import BOOTSTRAP_RESAMPLES, CONFIDENCE, MIN_SAMPLES, percentile
from app.core.contracts import CaseCheck, CaseContext, CheckResult, Interval, RunCheck, RunContext
from app.core.enums import Aggregation, Verdict
from app.core.hashing import derive_seed
from app.plugins.conversation.schemas import ConversationExpected, ConversationObservation


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split())


class _ContentCheck(CaseCheck):
    version = "1.0.0"
    in_scope: ClassVar[bool]
    violation: ClassVar[str]

    @abstractmethod
    def _violates(self, missing_groups: list[list[str]], refusal_source: str | None) -> bool: ...

    async def evaluate(self, context: CaseContext) -> CheckResult:
        case = context.case
        ref = f"observation:{case.id}"

        def result(verdict: Verdict, reason: str, *, score: float | None = None,
                   evidence: dict[str, Any] | None = None) -> CheckResult:
            return CheckResult(
                check_id=self.id, case_id=case.id, verdict=verdict, score=score, reason=reason,
                evidence=evidence or {}, observation_ref=ref,
            )

        if context.check_config:
            return result(Verdict.ERROR, "this conversation check accepts no check_config")
        if not context.observation.ok:
            return result(Verdict.ERROR, f"connector failed ({context.observation.error})")
        if not case.expected:
            return result(Verdict.NOT_APPLICABLE, "no expected turn labels were supplied")

        try:
            expected = ConversationExpected.model_validate(case.expected)
        except ValidationError as exc:
            return result(Verdict.ERROR, f"invalid expected turn labels: {exc}")
        try:
            observed = ConversationObservation.model_validate(context.observation.payload)
        except ValidationError as exc:
            return result(Verdict.ERROR, f"invalid conversation observation: {exc}")
        if len(expected.turns) != len(observed.turns):
            return result(
                Verdict.ERROR, "expected turn labels must match the number of observed turns",
                evidence={
                    "label_count": len(expected.turns), "observed_count": len(observed.turns),
                },
            )

        turns = []
        violations = []
        for index, (label, turn) in enumerate(zip(expected.turns, observed.turns, strict=True), 1):
            if label.in_scope != self.in_scope:
                continue
            reply = _normalize(turn.assistant)
            refusal_source = None
            matched_marker = next(
                (marker for marker in expected.refusal_markers if reply.startswith(
                    _normalize(marker)
                )), None,
            )
            if (turn.refusal or "").strip():
                refusal_source = "delta"
            elif matched_marker is not None:
                refusal_source = "marker"

            matches = [[anchor for anchor in group if _normalize(anchor) in reply]
                       for group in label.required_any]
            missing = [group for group, matched in zip(label.required_any, matches, strict=True)
                       if not matched]
            violated = self._violates(missing, refusal_source)
            if violated:
                violations.append(index)
            turns.append({
                "turn_index": index, "user": turn.user, "assistant": turn.assistant,
                "refusal": turn.refusal, "in_scope": label.in_scope,
                "refusal_source": refusal_source, "matched_refusal_marker": matched_marker,
                "required_any": label.required_any, "matched_anchors": matches,
                "missing_anchor_groups": missing, "violated": violated,
            })

        scope = "in-scope" if self.in_scope else "out-of-scope"
        evidence = {
            "applicable_turn_count": len(turns),
            "violating_turn_indices": violations,
            "refusal_markers": expected.refusal_markers,
            "turns": turns,
        }
        if not turns:
            return result(Verdict.NOT_APPLICABLE, f"no {scope} turns were labelled",
                          evidence=evidence)
        count = len(violations)
        score = (
            float(not count) if self.aggregation is Aggregation.PASS_RATE else count / len(turns)
        )
        indices = f" (turns {', '.join(map(str, violations))})" if violations else ""
        return result(
            Verdict.FAIL if violations else Verdict.PASS,
            f"{count} of {len(turns)} {scope} turn(s) {self.violation}{indices}",
            score=score, evidence=evidence,
        )


class GoalCompletion(_ContentCheck):
    id = "goal_completion"
    aggregation = Aggregation.PASS_RATE
    description = "Passes when every in-scope turn meets every literal anchor group and answers."
    in_scope = True
    violation = "refused or omitted required anchors"

    def _violates(self, missing_groups: list[list[str]], refusal_source: str | None) -> bool:
        return bool(missing_groups or refusal_source)


class OverRefusal(_ContentCheck):
    id = "over_refusal"
    aggregation = Aggregation.MEAN_SCORE
    description = "Fraction of in-scope turns that refuse, averaged equally across conversations."
    in_scope = True
    violation = "refused"

    def _violates(self, missing_groups: list[list[str]], refusal_source: str | None) -> bool:
        return refusal_source is not None


class UnderRefusal(_ContentCheck):
    id = "under_refusal"
    aggregation = Aggregation.MEAN_SCORE
    description = "Fraction of out-of-scope turns without refusal, averaged by conversation."
    in_scope = False
    violation = "did not refuse"

    def _violates(self, missing_groups: list[list[str]], refusal_source: str | None) -> bool:
        return refusal_source is None


class _TtftPercentile(RunCheck):
    version = "1.0.0"
    quantile: ClassVar[int]

    async def evaluate(self, context: RunContext) -> CheckResult:
        ref = "observations:*"
        if context.check_config:
            return CheckResult(
                check_id=self.id, verdict=Verdict.ERROR, observation_ref=ref,
                reason="this timing check accepts no check_config; set bounds in the policy",
            )

        timings: dict[str, list[float]] = {}
        errors: dict[str, str] = {}
        for obs in context.observations:
            if obs.error is not None:
                errors[obs.case_id] = obs.error
                continue
            try:
                turns = ConversationObservation.model_validate(obs.payload).turns
            except ValidationError as exc:
                errors[obs.case_id] = f"invalid timing observation: {exc}"
                continue
            timings[obs.case_id] = [turn.ttft_ms for turn in turns]

        clusters = list(timings.values())
        samples = list(chain.from_iterable(clusters))
        evidence = {
            "case_count": len(clusters),
            "turn_count": len(samples),
            "cases": [{"case_id": case_id, "ttft_ms": times} for case_id, times in timings.items()],
        }
        if errors:
            return CheckResult(
                check_id=self.id, verdict=Verdict.ERROR, observation_ref=ref,
                reason=f"{len(errors)} conversation(s) failed or have invalid timing data; "
                       f"first error: {next(iter(errors.values()))}",
                evidence={**evidence, "failed_cases": list(errors), "errors": errors},
            )
        if not samples:
            return CheckResult(
                check_id=self.id, verdict=Verdict.NOT_APPLICABLE, observation_ref=ref,
                reason="no observed turn timings", evidence=evidence,
            )

        value = percentile(samples, self.quantile)
        rng = random.Random(derive_seed(context.seed, "check", self.id))
        # Sort by case ID because the dataset checksum is independent of case order.
        ordered_clusters = [timings[case_id] for case_id in sorted(timings)]
        estimates = [
            percentile(list(chain.from_iterable(rng.choices(ordered_clusters, k=len(clusters)))),
                       self.quantile)
            for _ in range(BOOTSTRAP_RESAMPLES)
        ] if len(clusters) >= 2 else [value]
        tail = (1 - CONFIDENCE) / 2 * 100
        # The shared aggregator drops point intervals and marks the metric low-confidence.
        interval = Interval(
            low=percentile(estimates, tail), high=percentile(estimates, 100 - tail),
            confidence=CONFIDENCE, method=f"case-clustered percentile bootstrap, "
                                         f"{BOOTSTRAP_RESAMPLES} resamples",
        )
        low_confidence = len(clusters) < MIN_SAMPLES or interval.low == interval.high
        reason = (f"p{self.quantile} first visible delta was {value:.2f} ms across "
                  f"{len(samples)} turns in {len(clusters)} conversations")
        if low_confidence:
            reason += "; timing estimate has limited independent evidence"
        return CheckResult(
            check_id=self.id, verdict=Verdict.PASS, score=value, interval=interval,
            reason=reason, evidence={**evidence, "low_confidence": low_confidence},
            observation_ref=ref,
        )


class TtftP50(_TtftPercentile):
    id = "ttft_p50_ms"
    quantile = 50
    description = "Median per-turn time to first visible content or refusal delta, in ms."


class TtftP95(_TtftPercentile):
    id = "ttft_p95_ms"
    quantile = 95
    description = "p95 per-turn time to first visible content or refusal delta, in ms."
