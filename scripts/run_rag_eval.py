"""Run the RAG question set against a live /query endpoint; print metrics and a decision.

A stopgap until the CLI (Phase 5). It uses the unchanged core and the RAG plugin,
exactly as the service will.

Two things make its output illustrative rather than a certification:
- the questions are read straight from the JSONL draft, which has not been reviewed
  or published (R-04 forbids certifying on it);
- the policy below is illustrative. It is the same one the extractive baseline was
  judged against, so the two runs are comparable. Release thresholds are the owner's
  decision.

Usage (from the repo root):
    backend/.venv/bin/python scripts/run_rag_eval.py --url http://127.0.0.1:8002/query \
        [--out report.json] [--k 5] [--seed 7] [--concurrency 4] \
        [--auth-token-env EVAL_TARGET_RAG_BOT_TOKEN]
A protected bot (the deployed one) needs --auth-token-env: the *name* of the environment
variable holding its bearer token. The token itself never appears in the report.
Exit code: 0 if the illustrative policy passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.core.certification import CertificationPolicy, Gate, certify, validate_policy  # noqa: E402
from app.core.contracts import TestCase  # noqa: E402
from app.core.enums import Verdict  # noqa: E402
from app.core.hashing import dataset_checksum  # noqa: E402
from app.core.orchestrator import RunSpec, available_metric_ids, run_evaluation  # noqa: E402
from app.plugins import build_registry  # noqa: E402

ILLUSTRATIVE_POLICY = CertificationPolicy(
    name="rag-illustrative", version="0",
    gates=[Gate(metric="context_precision_at_k", min=0.3),
           Gate(metric="context_recall", min=0.8),
           Gate(metric="mrr", min=0.7),
           Gate(metric="refusal_correctness", min=0.85),
           Gate(metric="latency_p95_ms", max=2000)],
)


def load_cases(path: Path) -> list[TestCase]:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [TestCase(id=r["case_key"], input=r["input"], expected=r["expected"],
                     metadata=r["metadata"]) for r in rows]


def fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8002/query")
    parser.add_argument("--testset", type=Path, default=ROOT / "data/testsets/rag-policy-v1.jsonl")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--run-id", default="rag-live")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--auth-token-env", metavar="NAME",
                        help="environment variable (EVAL_TARGET_*) holding the bot's bearer token")
    args = parser.parse_args()

    cases = load_cases(args.testset)
    registry = build_registry()
    checks = registry.checks("rag", None)
    validate_policy(ILLUSTRATIVE_POLICY, available_metric_ids(checks))
    k_config = {"k": args.k}
    connector_config = {"url": args.url, "top_k": args.k}
    if args.auth_token_env:
        connector_config["auth_token_env"] = args.auth_token_env
    spec = RunSpec(run_id=args.run_id, plugin_id="rag", connector_id="http",
                   connector_config=connector_config,
                   check_config={"context_precision_at_k": k_config, "context_recall": k_config,
                                 "mrr": k_config},
                   cases=cases, dataset_checksum=dataset_checksum(cases), seed=args.seed,
                   concurrency=args.concurrency)
    result = await run_evaluation(spec, registry)
    decision = certify(result.metrics, ILLUSTRATIVE_POLICY)

    print(f"run {spec.run_id}: {len(cases)} cases from {args.testset.name} "
          f"(DRAFT, unreviewed) against {args.url}")
    print(f"dataset sha256 {spec.dataset_checksum[:16]}…  seed {spec.seed}  k {args.k}\n")
    print(f"{'metric':24s} {'value':>7s}  {'95% interval':>15s}  {'n':>3s}  counts / flags")
    for metric_id, m in result.metrics.items():
        interval = f"[{fmt(m.interval.low)}, {fmt(m.interval.high)}]" if m.interval else ""
        counts = " ".join(f"{v.value}={c}" for v, c in m.counts.items() if c)
        flags = " LOW-CONFIDENCE" if m.low_confidence else ""
        print(f"{metric_id:24s} {fmt(m.value):>7s}  {interval:>15s}  {m.n:>3d}  {counts}{flags}")

    failures = [r for r in result.results if r.verdict in (Verdict.FAIL, Verdict.ERROR)]
    print(f"\n{len(failures)} failing results:")
    for r in failures:
        print(f"  {r.case_id:4s} {r.check_id:24s} {r.verdict.value:5s} {r.reason[:150]}")

    generations = [o.payload.get("generation") or {} for o in result.observations if o.payload]
    cost = sum((g.get("usage") or {}).get("cost") or 0.0 for g in generations)
    served = Counter(f"{g.get('model')} via {g.get('provider')}" for g in generations
                     if g.get("model"))
    skipped = sum(1 for g in generations if g.get("skipped"))
    print(f"\ngeneration: {dict(served) or 'no LLM calls'}; {skipped} answered without "
          f"calling the generator; reported cost ${cost:.4f}")
    errors = [o for o in result.observations if o.error]
    if errors:
        print(f"{len(errors)} observations failed, first: {errors[0].error[:200]}")

    print(f"\nillustrative decision: {decision.status.value}")
    for g in decision.gates:
        flag = " (borderline)" if g.borderline else ""
        print(f"  {g.status.value:22s} {g.metric:24s} {fmt(g.observed):>9s} {g.threshold}{flag}")

    if args.out:
        args.out.write_text(json.dumps({
            "note": "draft test set and illustrative policy: not a certification",
            "run": result.model_dump(mode="json"),
            "policy": ILLUSTRATIVE_POLICY.model_dump(mode="json"),
            "decision": decision.model_dump(mode="json"),
            "generation_cost_usd": cost,
        }, indent=2))
        print(f"\nfull report: {args.out}")
    return decision.exit_code


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
