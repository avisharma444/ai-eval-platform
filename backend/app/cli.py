"""`ai-eval`: the certification verdict as a command-line exit code (R-11).

    ai-eval run --app clef-rag-bot --dataset rag-policy-v1 --policy rag-release
    ai-eval result <run-id>

Exit codes:
    0  certified
    1  not certified, including a run that failed or was interrupted (no decision is
       not a certification)
    2  no verdict could be obtained: bad arguments, refused key, unreachable API,
       unknown names, or the run did not finish in time
In a release pipeline anything but 0 blocks the release.

It is a client of the HTTP API, so it works against the deployed service (default) or a
local one (--api). Starting a run is a write and needs the operator key in EVAL_API_KEY;
reading a result needs nothing. The key is sent only as a bearer header, never printed.

Before starting a run, `run` wakes the application from here: it GETs the application's
warm-up URL until the target answers. On Render, requests from the evaluator (inside
Render) did not wake a sleeping free service, while one request from outside did
(AI_LOG W-16). The wake-up uses a separate HTTP client, so the operator key is never
sent to the target.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any

import httpx

DEFAULT_API = "https://ai-eval-api-y9jf.onrender.com"
DEFAULT_DASHBOARD = "https://ai-eval-dashboard.onrender.com"
CERTIFIED, NOT_CERTIFIED, NO_VERDICT = 0, 1, 2
WAKE_RETRY_S = 5.0
UNFINISHED = ("QUEUED", "RUNNING")


class NoVerdict(Exception):
    """Something prevented a verdict; the message says what."""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-eval", description=__doc__.split("\n\n")[0],
        epilog="exit codes: 0 certified, 1 not certified, 2 no verdict")
    parser.add_argument("--api", default=os.environ.get("EVAL_API_URL", DEFAULT_API),
                        help="evaluation API (env EVAL_API_URL; default: the deployed service)")
    parser.add_argument("--dashboard",
                        default=os.environ.get("EVAL_DASHBOARD_URL", DEFAULT_DASHBOARD),
                        help="dashboard used for the report link (env EVAL_DASHBOARD_URL)")
    sub = parser.add_subparsers(dest="command", required=True)

    def waiting(p: argparse.ArgumentParser) -> None:
        p.add_argument("--timeout", type=float, default=900.0,
                       help="seconds to wait for the run to finish (default 900)")
        p.add_argument("--poll", type=float, default=3.0, help="seconds between checks")
        p.add_argument("--json", action="store_true", help="print the full report as JSON")

    run = sub.add_parser("run", help="start a run, wait for it, exit with its verdict")
    run.add_argument("--app", required=True, help="application name or id")
    run.add_argument("--dataset", required=True, help="dataset name or id")
    run.add_argument("--version", type=int,
                     help="dataset version number (default: the latest published version)")
    run.add_argument("--policy", required=True, help="certification policy name")
    run.add_argument("--seed", type=int, default=7)
    run.add_argument("--wake-timeout", type=float, default=120.0,
                     help="seconds to wait for a sleeping application to wake (default 120)")
    run.add_argument("--no-wake", action="store_true",
                     help="do not request the application's warm-up URL first")
    waiting(run)

    result = sub.add_parser("result", help="exit with the verdict of an existing run")
    result.add_argument("run_id")
    waiting(result)
    return parser


def _get(client: httpx.Client, path: str) -> Any:
    response = client.get(path)
    if response.status_code == 404:
        raise NoVerdict(response.json().get("detail", f"not found: {path}"))
    response.raise_for_status()
    return response.json()


def _pick(items: list[dict], wanted: str, kind: str) -> dict:
    for item in items:
        if wanted in (item["id"], item["name"]):
            return item
    names = ", ".join(sorted(i["name"] for i in items)) or "none"
    raise NoVerdict(f"no {kind} named '{wanted}'; available: {names}")


def _wake(app: dict, wake_client: httpx.Client, timeout: float) -> None:
    """Request the application's warm-up URL from here until it answers below 500."""
    url = app.get("warmup_url")
    if not url:
        return
    print(f"waking {app['name']} ({url})", file=sys.stderr)
    deadline = time.monotonic() + timeout
    while True:
        try:
            status = wake_client.get(url).status_code
            if status < 500:
                print(f"{app['name']} answered HTTP {status}", file=sys.stderr)
                return
        except httpx.HTTPError:
            pass
        if time.monotonic() >= deadline:
            print(f"warning: {app['name']} did not answer within {timeout:g} s; starting the run "
                  "anyway (its results will show what the application did)", file=sys.stderr)
            return
        time.sleep(WAKE_RETRY_S)


def _start(client: httpx.Client, args: argparse.Namespace, wake_client: httpx.Client) -> str:
    key = os.environ.get("EVAL_API_KEY", "").strip()
    if not key:
        raise NoVerdict("EVAL_API_KEY is not set: starting a run needs the operator key")
    app = _pick(_get(client, "/applications"), args.app, "application")
    dataset = _pick(_get(client, "/datasets"), args.dataset, "dataset")
    if args.version is not None:
        version = next((v for v in dataset["versions"] if v["number"] == args.version), None)
        if version is None:
            raise NoVerdict(f"dataset '{dataset['name']}' has no version {args.version}")
        if version["status"] != "PUBLISHED":
            raise NoVerdict(f"version {args.version} of '{dataset['name']}' is not published; "
                            "only reviewed, published versions can be run")
    else:
        published = [v for v in dataset["versions"] if v["status"] == "PUBLISHED"]
        if not published:
            raise NoVerdict(f"dataset '{dataset['name']}' has no published version")
        version = max(published, key=lambda v: v["number"])
    policies = [p["name"] for p in _get(client, "/policies")]
    if args.policy not in policies:
        raise NoVerdict(f"unknown policy '{args.policy}'; "
                        f"available: {', '.join(policies) or 'none'}")
    if not args.no_wake:
        _wake(app, wake_client, args.wake_timeout)

    response = client.post("/runs", headers={"Authorization": f"Bearer {key}"}, json={
        "application_id": app["id"], "dataset_version_id": version["id"],
        "policy": args.policy, "seed": args.seed})
    if response.status_code == 401:
        raise NoVerdict("the operator key was refused (check EVAL_API_KEY)")
    if response.status_code >= 400:
        raise NoVerdict(f"the API refused the run: {response.json().get('detail', response.text)}")
    run = response.json()
    print(f"started run {run['id']} ({app['name']} · {dataset['name']} v{version['number']} · "
          f"{args.policy})", file=sys.stderr)
    return run["id"]


def _wait(client: httpx.Client, run_id: str, timeout: float, poll: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        status = _get(client, f"/runs/{run_id}")["status"]
        if status not in UNFINISHED:
            return
        if time.monotonic() >= deadline:
            raise NoVerdict(f"run {run_id} is still {status} after {timeout:g} s; check it later "
                            f"with: ai-eval result {run_id}")
        time.sleep(poll)


def _fmt(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.0f}" if abs(value) >= 100 else f"{value:.3f}"


def _print_report(report: dict, dashboard: str) -> None:
    run, decision = report["run"], report["decision"]
    verdict = (("CERTIFIED" if decision["status"] == "CERTIFIED" else "NOT CERTIFIED")
               if decision else "no decision")
    print(f"run {run['id'][:8]} {run['status']}: {verdict} (exit code {run['exit_code']})")
    print(f"  application {run['application']['name']} · dataset {run['dataset']['name']} "
          f"v{run['dataset']['number']} ({run['dataset']['checksum']}) · policy "
          f"{run['policy']['name']} v{run['policy']['version']}")
    if scope := run["policy"].get("scope"):
        print(f"  scope: {scope}")
    if run["failure_reason"]:
        print(f"  reason: {run['failure_reason']}")
    if decision:
        print("gates:")
        for g in decision["gates"]:
            interval = (f"[{_fmt(g['interval']['low'])}, {_fmt(g['interval']['high'])}]"
                        if g["interval"] else "")
            flags = " ".join(f for f, on in (("borderline", g["borderline"]),
                                             ("low-confidence", g["low_confidence"])) if on)
            print(f"  {g['status']:<21} {g['metric']:<24} {_fmt(g['observed']):>8} "
                  f"{interval:<16} {g['threshold']:<10} {flags}".rstrip())
        if report["failures"]:
            print(f"failing results ({len(report['failures'])}):")
            for f in report["failures"]:
                print(f"  {f['case_key'] or '(run)':<8} {f['check_id']:<24} {f['verdict']:<6} "
                      f"{f['reason']}")
    print(f"report: {dashboard.rstrip('/')}/#/runs/{run['id']}")


def main(argv: list[str] | None = None, *, client: httpx.Client | None = None,
         wake_client: httpx.Client | None = None) -> int:
    args = _parser().parse_args(argv)
    own = client is None
    client = client or httpx.Client(base_url=args.api.rstrip("/"), timeout=120.0)
    wake_client = wake_client or httpx.Client(timeout=60.0)  # no base URL, no credentials
    try:
        run_id = _start(client, args, wake_client) if args.command == "run" else args.run_id
        _wait(client, run_id, args.timeout, args.poll)
        report = _get(client, f"/runs/{run_id}/report")
    except NoVerdict as exc:
        print(f"ai-eval: no verdict: {exc}", file=sys.stderr)
        return NO_VERDICT
    except httpx.HTTPStatusError as exc:
        print(f"ai-eval: no verdict: the evaluation API answered HTTP "
              f"{exc.response.status_code} for {exc.request.url.path}", file=sys.stderr)
        return NO_VERDICT
    except httpx.HTTPError as exc:
        print(f"ai-eval: no verdict: could not reach the evaluation API at {args.api} "
              f"({type(exc).__name__}); a sleeping free instance can take a minute to wake",
              file=sys.stderr)
        return NO_VERDICT
    finally:
        if own:
            client.close()
        wake_client.close()

    exit_code = report["run"]["exit_code"]
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_report(report, args.dashboard)
    return exit_code if exit_code in (CERTIFIED, NOT_CERTIFIED) else NO_VERDICT


if __name__ == "__main__":
    sys.exit(main())
