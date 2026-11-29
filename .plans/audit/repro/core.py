"""Reproduce mutation of evidence, a stalled check and late policy validation."""

import argparse
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from app.core.certification import certify
from app.core.contracts import (
    ApplicationPlugin,
    CaseCheck,
    CaseContext,
    CheckResult,
    Connector,
    ConnectorOutput,
    TestCase,
)
from app.core.enums import Aggregation, Verdict
from app.core.hashing import dataset_checksum
from app.core.orchestrator import RunSpec, run_evaluation
from app.core.registry import PluginRegistry
from app.services.policies import PolicyConfigError, load_policies


class FixtureConnector(Connector):
    id = "synthetic-connector"
    version = "1"

    async def execute(self, case: TestCase, config: dict[str, Any]) -> ConnectorOutput:
        return ConnectorOutput(payload={"content": {"n": 1}})


class Mutates(CaseCheck):
    id = "mutating_check"
    version = "1"
    aggregation = Aggregation.PASS_RATE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        context.case.expected["n"] = 2
        context.observation.payload["content"]["n"] = 2
        return CheckResult(
            check_id=self.id,
            case_id=context.case.id,
            verdict=Verdict.PASS,
            reason="Synthetic mutation",
        )


class Reads(CaseCheck):
    id = "downstream"
    version = "1"
    aggregation = Aggregation.PASS_RATE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        value = context.observation.payload["content"]["n"]
        return CheckResult(
            check_id=self.id,
            case_id=context.case.id,
            verdict=Verdict.PASS if value == 2 else Verdict.FAIL,
            reason="Synthetic comparison with two",
        )


class Waits(CaseCheck):
    id = "waits"
    version = "1"
    aggregation = Aggregation.PASS_RATE

    async def evaluate(self, context: CaseContext) -> CheckResult:
        await asyncio.sleep(5)
        return CheckResult(
            check_id=self.id,
            case_id=context.case.id,
            verdict=Verdict.PASS,
            reason="Synthetic delayed result",
        )


class ProbePlugin(ApplicationPlugin):
    id = "synthetic-core"
    version = "1"

    def connectors(self):
        return [FixtureConnector()]

    def checks(self):
        return [Mutates(), Reads(), Waits()]


async def run(check_ids):
    registry = PluginRegistry()
    registry.register(ProbePlugin())
    case = TestCase(id="synthetic-case", input={}, expected={"n": 1})
    spec = RunSpec(
        run_id="synthetic-run",
        plugin_id=ProbePlugin.id,
        connector_id=FixtureConnector.id,
        check_ids=check_ids,
        cases=[case],
        dataset_checksum=dataset_checksum([case]),
        timeout_s=0.05,
    )
    return await run_evaluation(spec, registry), case


async def mutation():
    result, case = await run(["mutating_check", "downstream"])
    control, _ = await run(["downstream"])
    checks = {row.check_id: row.verdict.value for row in result.results}
    return {
        "checksum_matches_case": result.manifest.dataset_checksum == dataset_checksum([case]),
        "stored_n": result.observations[0].payload["content"]["n"],
        "downstream": checks["downstream"],
        "control": control.results[0].verdict.value,
    }


async def waiting_check():
    try:
        result, _ = await asyncio.wait_for(run(["waits"]), timeout=0.3)
    except TimeoutError:
        return "outer-timeout"
    return result.results[0].verdict.value


async def invalid_policy():
    result, _ = await run(["downstream"])
    output = {}
    with TemporaryDirectory() as directory:
        policy_dir = Path(directory)
        for bound, raw in (("min", ".nan"), ("max", ".inf"), ("min", "-.inf")):
            (policy_dir / "audit.yaml").write_text(
                f"name: audit\ngates:\n  - metric: downstream\n    {bound}: {raw}\n",
            )
            try:
                policy = load_policies(policy_dir)["audit"]
            except PolicyConfigError:
                output[raw] = "rejected-at-load"
                continue
            try:
                certify(result.metrics, policy)
            except ValueError:
                output[raw] = "late-value-error"
            else:
                output[raw] = "accepted"
    return output


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", choices=("mutation", "timeout", "policy"), required=True)
    parser.add_argument("--expect", choices=("baseline", "fixed"), default="baseline")
    args = parser.parse_args()
    if args.probe == "mutation":
        observed = await mutation()
        expected = {
            "checksum_matches_case": args.expect == "fixed",
            "stored_n": 2 if args.expect == "baseline" else 1,
            "downstream": "PASS" if args.expect == "baseline" else "FAIL",
            "control": "FAIL",
        }
    elif args.probe == "timeout":
        observed = await waiting_check()
        expected = "outer-timeout" if args.expect == "baseline" else "ERROR"
    else:
        observed = await invalid_policy()
        verdict = "late-value-error" if args.expect == "baseline" else "rejected-at-load"
        expected = {raw: verdict for raw in (".nan", ".inf", "-.inf")}
    print(json.dumps({"probe": args.probe, "observed": observed}))
    assert observed == expected


if __name__ == "__main__":
    asyncio.run(main())
