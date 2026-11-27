"""A deterministic fixture application used to test the core.

The "lookup" target answers each input from a table in its config. Config knobs
make it crash, hang, return garbage or respond slowly for chosen inputs. It lives
in tests, not in app/plugins, because it exists only to prove the core can run an
arbitrary application without knowing anything about it.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.core.contracts import (
    ApplicationPlugin,
    CaseCheck,
    CaseContext,
    CheckResult,
    Connector,
    ConnectorOutput,
    RunCheck,
    RunContext,
    TestCase,
)
from app.core.enums import Aggregation, Verdict
from app.core.orchestrator import RunSpec
from app.core.registry import PluginRegistry


class LookupConnector(Connector):
    id = "lookup"
    version = "1.0.0"

    async def execute(self, case: TestCase, config: dict[str, Any]) -> ConnectorOutput:
        text = case.input["text"]
        if "calls" in config:
            config["calls"].append(case.id)
        if text in config.get("crash_on", []):
            raise ConnectionError("simulated target crash")
        if text in config.get("hang_on", []):
            await asyncio.sleep(3600)
        if text in config.get("garbage_on", []):
            return {"answer": "not wrapped"}  # type: ignore[return-value]
        delay_ms = config.get("delay_ms", {}).get(text)
        if delay_ms:
            await asyncio.sleep(delay_ms / 1000)
        return ConnectorOutput(payload={"answer": config.get("answers", {}).get(text, "")})


def _expected_answer(case: TestCase) -> str | None:
    return (case.expected or {}).get("answer")


class ExactMatch(CaseCheck):
    id = "exact_match"
    version = "1.0.0"
    aggregation = Aggregation.PASS_RATE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        expected = _expected_answer(context.case)
        if expected is None:
            return CheckResult(check_id=self.id, case_id=context.case.id,
                               verdict=Verdict.NOT_APPLICABLE,
                               reason="case declares no expected answer")
        observed = context.observation.payload["answer"]
        ok = observed.strip().lower() == expected.strip().lower()
        return CheckResult(
            check_id=self.id, case_id=context.case.id,
            verdict=Verdict.PASS if ok else Verdict.FAIL, score=1.0 if ok else 0.0,
            reason="answer matches" if ok else f"expected '{expected}', got '{observed}'",
            evidence={"expected": expected, "observed": observed},
        )


class TokenOverlap(CaseCheck):
    id = "token_overlap"
    version = "1.0.0"
    aggregation = Aggregation.MEAN_SCORE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        expected = _expected_answer(context.case)
        if expected is None:
            return CheckResult(check_id=self.id, case_id=context.case.id,
                               verdict=Verdict.NOT_APPLICABLE,
                               reason="case declares no expected answer")
        want = set(expected.lower().split())
        got = set(context.observation.payload["answer"].lower().split())
        score = len(want & got) / len(want | got) if want | got else 1.0
        minimum = context.check_config.get("min", 0.5)
        return CheckResult(
            check_id=self.id, case_id=context.case.id,
            verdict=Verdict.PASS if score >= minimum else Verdict.FAIL, score=score,
            reason=f"Jaccard overlap {score:.2f} vs minimum {minimum}",
            evidence={"missing": sorted(want - got), "extra": sorted(got - want)},
        )


class NonEmptyRate(RunCheck):
    id = "non_empty_rate"
    version = "1.0.0"

    async def evaluate(self, context: RunContext) -> CheckResult:
        answered = [o for o in context.observations if o.ok]
        if not answered:
            return CheckResult(check_id=self.id, verdict=Verdict.NOT_APPLICABLE,
                               reason="no successful observations to assess")
        empty = [o.case_id for o in answered if not o.payload["answer"].strip()]
        rate = 1 - len(empty) / len(answered)
        minimum = context.check_config.get("min", 0.5)
        return CheckResult(
            check_id=self.id, verdict=Verdict.PASS if rate >= minimum else Verdict.FAIL,
            score=rate, reason=f"{len(answered) - len(empty)}/{len(answered)} answers non-empty",
            evidence={"empty_cases": empty},
        )


# -- deliberately broken checks, selected explicitly by tests ------------------


class Exploding(CaseCheck):
    id = "exploding"
    version = "1.0.0"
    aggregation = Aggregation.PASS_RATE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        raise RuntimeError("boom")


class WrongCase(CaseCheck):
    id = "wrong_case"
    version = "1.0.0"
    aggregation = Aggregation.PASS_RATE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        return CheckResult(check_id=self.id, case_id="someone-else", verdict=Verdict.PASS,
                           reason="claims to be about another case")


class ScorelessMean(CaseCheck):
    id = "scoreless_mean"
    version = "1.0.0"
    aggregation = Aggregation.MEAN_SCORE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        return CheckResult(check_id=self.id, case_id=context.case.id, verdict=Verdict.PASS,
                           reason="forgot the score")


class LookupPlugin(ApplicationPlugin):
    id = "lookup"
    version = "1.0.0"
    name = "Lookup fixture"

    def connectors(self):
        return [LookupConnector()]

    def checks(self):
        return [ExactMatch(), TokenOverlap(), NonEmptyRate(), Exploding(), WrongCase(),
                ScorelessMean()]


WELL_BEHAVED = ["exact_match", "token_overlap", "non_empty_rate"]

QA = [(f"input {i}", f"answer number {i}") for i in range(12)]
ANSWERS = dict(QA)


def make_cases() -> list[TestCase]:
    cases = [TestCase(id=f"c{i:02d}", input={"text": q}, expected={"answer": a})
             for i, (q, a) in enumerate(QA)]
    # two cases without an expected answer: the case-level checks cannot apply
    cases += [TestCase(id="c90", input={"text": "open question 1"}),
              TestCase(id="c91", input={"text": "open question 2"})]
    return cases


def make_registry() -> PluginRegistry:
    registry = PluginRegistry()
    registry.register(LookupPlugin())
    return registry


def make_spec(**overrides: Any) -> RunSpec:
    fields: dict[str, Any] = {
        "run_id": "run-test",
        "plugin_id": "lookup",
        "connector_id": "lookup",
        "connector_config": {"answers": {**ANSWERS, "open question 1": "x",
                                         "open question 2": "y"}},
        "check_ids": WELL_BEHAVED,
        "cases": make_cases(),
        "seed": 42,
    }
    fields.update(overrides)
    return RunSpec(**fields)
