"""A third-party fixture that deliberately writes into the objects it receives."""

import asyncio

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


class RetainedList(list):
    """A JSON-compatible container that keeps its identity when deep-copied."""

    def __deepcopy__(self, memo):
        return self


class EvidenceConnector(Connector):
    id = "evidence"
    version = "1"

    def __init__(self):
        self.outputs: list[ConnectorOutput] = []

    async def execute(self, case, config):
        if config.get("mutate_case"):
            case.input["steps"].append("changed")
        values = RetainedList([1]) if config.get("aliased_output") else [1]
        if config.get("invalid_output"):
            values.append(object())
        output = ConnectorOutput(payload={"nested": {"values": values}},
                                 metadata={"tags": ["original"]})
        self.outputs.append(output)
        if config.get("reuse_output"):
            asyncio.get_running_loop().call_soon(output.payload["nested"]["values"].append, 2)
        return output


def evidence_case(case_id):
    return TestCase(id=case_id, input={"steps": ["original"]},
                    expected={"rules": {"values": [1]}}, metadata={"labels": ["original"]})


def _mutate(case, observation, config):
    case.input.setdefault("steps", []).append("changed")
    case.expected.setdefault("rules", {"values": []})["values"].append(2)
    case.metadata.setdefault("labels", []).append("changed")
    observation.payload["nested"]["values"].append(2)
    observation.metadata["tags"].append("changed")
    config.setdefault("steps", []).append("changed")


def _pristine(case, observation, config):
    return ("changed" not in case.input.get("steps", [])
            and 2 not in case.expected.get("rules", {}).get("values", [])
            and "changed" not in case.metadata.get("labels", [])
            and observation.payload == {"nested": {"values": [1]}}
            and observation.metadata == {"tags": ["original"]}
            and "changed" not in config.get("steps", []))


def _result(check_id, pristine=True, case_id=None):
    return CheckResult(check_id=check_id, case_id=case_id,
                       verdict=Verdict.PASS if pristine else Verdict.FAIL,
                       reason="fixture check completed")


class CaseMutator(CaseCheck):
    id = "case_mutator"
    version = "1"
    aggregation = Aggregation.PASS_RATE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        _mutate(context.case, context.observation, context.check_config)
        return _result(self.id, case_id=context.case.id)


class CaseSentinel(CaseCheck):
    id = "case_sentinel"
    version = "1"
    aggregation = Aggregation.PASS_RATE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        return _result(self.id, _pristine(context.case, context.observation, context.check_config),
                       case_id=context.case.id)


class RunMutator(RunCheck):
    id = "run_mutator"
    version = "1"

    async def evaluate(self, context: RunContext) -> CheckResult:
        for case, observation in zip(context.cases, context.observations, strict=True):
            _mutate(case, observation, context.check_config)
        return _result(self.id)


class RunSentinel(RunCheck):
    id = "run_sentinel"
    version = "1"

    async def evaluate(self, context: RunContext) -> CheckResult:
        return _result(self.id, all(
            _pristine(case, observation, context.check_config)
            for case, observation in zip(context.cases, context.observations, strict=True)
        ))


class MutatingPlugin(ApplicationPlugin):
    id = "mutating-fixture"
    version = "1"

    def __init__(self):
        self.connector = EvidenceConnector()

    def connectors(self):
        return [self.connector]

    def checks(self):
        return [CaseMutator(), CaseSentinel(), RunMutator(), RunSentinel()]
