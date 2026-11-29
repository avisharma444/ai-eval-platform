"""Verify an audited snapshot or execute its explicitly approved release."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import httpx
from app.core.contracts import TestCase
from app.core.hashing import dataset_checksum, sha256_of

ROOT = Path(__file__).resolve().parents[2]
API = "https://ai-eval-api-y9jf.onrender.com"
TARGET = "https://ai-eval-pattern-targets.onrender.com"
DATA = (
    ("conversation-faq-v1", "conversation", "c7a3fa0825f74ceead4693868378613b", 24),
    ("german-credit-test-v1", "classifier", "94d636fc0e5b4d26bb2d6aca761d7c42", 200),
)
RUNS = (
    ("conversation-1", "scope-faq-v1", "conversation", "conversation-release"),
    ("conversation-2", "scope-faq-v1", "conversation", "conversation-release"),
    ("logistic", "german-credit-logistic", "classifier", "classifier-release"),
    ("forest", "german-credit-forest", "classifier", "classifier-release"),
)
POLICY_HASHES = {
    "conversation-release":
        "sha256:697f05bfec1f954a2713914679b750657f385221b8105401915f9ebf6031101d",
    "classifier-release":
        "sha256:ebd8f263d685860a8ec3ffb0d79a06232f10e8479fd9c7bfea1659c01de401a9",
}
SETTINGS = {"seed": 7, "concurrency": 4, "timeout_s": 30.0}


def put_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def api(client: httpx.Client, path: str, data: dict | None = None) -> dict | list:
    response = client.get(path) if data is None else client.post(path, json=data)
    response.raise_for_status()
    return response.json()


def canonical_case(row: dict) -> TestCase:
    return TestCase(id=row["case_key"], input=row["input"], expected=row["expected"],
                    metadata=row["metadata"])


def current_snapshot(client: httpx.Client) -> tuple[dict, dict]:
    datasets = {d["name"]: d for d in api(client, "/datasets")}
    versions, entries = {}, {}
    for name, plugin, version_id, count in DATA:
        source = (ROOT / "data" / "testsets" / f"{name}.jsonl").read_bytes()
        local = {row["case_key"]: canonical_case(row) for row in
                 map(json.loads, source.splitlines())}
        live = api(client, f"/versions/{version_id}")
        catalog = datasets[name]
        if (catalog["plugin_id"] != plugin or live["dataset_id"] != catalog["id"]
                or live["number"] != 1 or live["case_count"] != count
                or len(local) != count or len(live["cases"]) != count):
            raise ValueError(f"{name} has an unexpected version or case count")
        records = []
        for case in sorted(live["cases"], key=lambda row: row["case_key"]):
            key = case["case_key"]
            current = canonical_case(case)
            digest = sha256_of(current.model_dump(mode="json"))
            source_digest = sha256_of(local.pop(key).model_dump(mode="json"))
            if digest != source_digest or digest != case["content_sha256"]:
                raise ValueError(f"{name}/{key} differs from the source or its content digest")
            origin = "GENERATED" if plugin == "conversation" else "IMPORTED"
            generator = ({"model": "gpt-6.2-sol", "source": f"{name}.jsonl"}
                         if origin == "GENERATED" else None)
            if (case["origin"], case["generator"]) != (origin, generator):
                raise ValueError(f"{name}/{key} has unexpected origin or generator")
            records.append({"id": case["id"], "key": key, "position": case["position"],
                            "content_sha256": digest})
        if local:
            raise ValueError(f"{name} is missing one or more source cases")
        checksum = dataset_checksum(canonical_case(case) for case in live["cases"])
        if live["status"] == "PUBLISHED" and live["checksum"] != checksum:
            raise ValueError(f"{name} has an unexpected published checksum")
        versions[plugin] = live
        entries[plugin] = {
            "name": name, "dataset_id": catalog["id"], "version_id": version_id, "version": 1,
            "case_count": count, "expected_published_checksum": checksum,
            "source_file_sha256": f"sha256:{hashlib.sha256(source).hexdigest()}",
            "cases": records,
        }
    applications = {a["name"]: a for a in api(client, "/applications")}
    policies = {p["name"]: p["checksum"] for p in api(client, "/policies")}
    for name, checksum in POLICY_HASHES.items():
        if policies.get(name) != checksum:
            raise ValueError(f"Unexpected active checksum for {name}")
    configs = {}
    for _, name, plugin, _ in RUNS:
        app = applications[name]
        if app["plugin_id"] != plugin or app["warmup_url"] != f"{TARGET}/health":
            raise ValueError(f"Unexpected target registration for {name}")
        configs[name] = {field: app[field] for field in
                         ("id", "plugin_id", "connector_id", "connector_config",
                          "check_ids", "check_config", "warmup_url")}
    snapshot = {"evaluator": API, "target": TARGET, "datasets": entries,
                "applications": configs, "policy_checksums": POLICY_HASHES,
                "run_settings": SETTINGS}
    return snapshot, versions


def approve_and_publish(
    client: httpx.Client, snapshot: dict, versions: dict, reviewer: str, fingerprint: str,
) -> None:
    for version in versions.values():
        for case in version["cases"]:
            review = case["review"]
            if review["status"] == "APPROVED" and review["by"] == reviewer:
                continue
            if version["status"] != "DRAFT" or review["status"] != "UNREVIEWED":
                raise ValueError(f"Conflicting review for {case['case_key']}")
            reply = api(client, f"/cases/{case['id']}/review", {
                "reviewer": reviewer, "decision": "APPROVED",
                "note": f"Explicit human approval of audited manifest {fingerprint}",
                "content_sha256": case["content_sha256"],
            })
            if (reply["content_sha256"], reply["review"]["status"], reply["review"]["by"]) != (
                case["content_sha256"], "APPROVED", reviewer,
            ):
                raise ValueError(f"Unexpected review response for {case['case_key']}")

    current, versions = current_snapshot(client)
    if current != snapshot or any(
        case["review"]["status"] != "APPROVED" or case["review"]["by"] != reviewer
        for version in versions.values() for case in version["cases"]
    ):
        raise ValueError("Approval snapshot changed before publication")
    for plugin, version in versions.items():
        if version["status"] == "DRAFT":
            version = api(client, f"/versions/{version['id']}/publish", {"publisher": reviewer})
        expected_checksum = snapshot["datasets"][plugin]["expected_published_checksum"]
        if version["status"] != "PUBLISHED" or version["checksum"] != expected_checksum:
            raise ValueError("A published version differs from approved content")
    current, versions = current_snapshot(client)
    if current != snapshot or any(v["status"] != "PUBLISHED" for v in versions.values()):
        raise ValueError("Approved content changed after publication")


def execute_runs(client: httpx.Client, snapshot: dict, fingerprint: str, path: Path) -> None:
    ledger = (json.loads(path.read_text()) if path.exists()
              else {"fingerprint": fingerprint, "runs": {}})
    if ledger["fingerprint"] != fingerprint:
        raise ValueError("Existing run ledger refers to a different approval")
    for label, name, plugin, policy in RUNS:
        app_id = snapshot["applications"][name]["id"]
        version = snapshot["datasets"][plugin]
        payload = {"application_id": app_id, "dataset_version_id": version["version_id"],
                   "policy": policy, **SETTINGS}
        entry = ledger["runs"].get(label)
        list_url = f"/runs?application_id={app_id}&limit=200"
        if entry is None:
            # Wake Render from outside before timing. Never send the operator key here.
            ready = httpx.get(f"{TARGET}/health", timeout=80, trust_env=False)
            ready.raise_for_status()
            entry = {"before": [row["id"] for row in api(client, list_url)]}
            ledger["runs"][label] = entry
            put_json(path, ledger)
            entry["id"] = api(client, "/runs", payload)["id"]
            put_json(path, ledger)
        elif "id" not in entry:
            # A lost POST response does not justify submitting a second paid run.
            matches = [r for r in api(client, list_url) if r["id"] not in entry["before"]
                       and r["dataset"]["version_id"] == version["version_id"]
                       and r["policy"]["checksum"] == POLICY_HASHES[policy]]
            if len(matches) != 1:
                raise ValueError(f"Uncertain submission for {label}. Reconcile the run ledger.")
            entry["id"] = matches[0]["id"]
            put_json(path, ledger)

        for _ in range(240):
            run = api(client, f"/runs/{entry['id']}")
            if run["status"] not in ("QUEUED", "RUNNING"):
                break
            time.sleep(3)
        else:
            raise ValueError(f"{label} is still running. Resume with its existing ledger entry.")
        if (run["dataset"]["checksum"] != version["expected_published_checksum"]
                or run["application"]["id"] != app_id
                or run["policy"]["checksum"] != POLICY_HASHES[policy]
                or any(run[k] != v for k, v in SETTINGS.items())
                or any(run[k] != snapshot["applications"][name][k]
                       for k in ("connector_config", "check_ids", "check_config"))):
            raise ValueError(f"Run configuration drift for {label}")
        entry["status"], entry["exit_code"] = run["status"], run["exit_code"]
        put_json(path, ledger)
        print(f"{label} {entry['id']} {run['status']} exit {run['exit_code']}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--capture", action="store_true")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--approval", metavar="EXPLICITLY_APPROVED_FINGERPRINT")
    parser.add_argument("--reviewer")
    args = parser.parse_args()
    headers = {}
    if args.approval:
        key = os.environ.get("EVAL_API_KEY", "").strip()
        if not key or not args.reviewer or not args.reviewer.strip():
            parser.error("an explicit human reviewer and EVAL_API_KEY are required for writes")
        headers = {"Authorization": f"Bearer {key}"}
    with httpx.Client(base_url=API, headers=headers, timeout=40, trust_env=False) as client:
        snapshot, versions = current_snapshot(client)
        fingerprint = sha256_of(snapshot)
        expected = {"fingerprint": fingerprint, "snapshot": snapshot}
        if args.capture:
            if any(v["status"] != "DRAFT" or v["unreviewed"] != v["case_count"]
                   for v in versions.values()):
                raise ValueError("Capture requires both complete, unreviewed drafts")
            put_json(args.manifest, expected)
        elif json.loads(args.manifest.read_text()) != expected:
            raise ValueError("The manifest differs from the live dataset contents or run settings")
        if args.approval:
            if args.approval != fingerprint:
                raise ValueError("The explicit approval does not match this manifest fingerprint")
            approve_and_publish(client, snapshot, versions, args.reviewer.strip(), fingerprint)
            execute_runs(client, snapshot, fingerprint, args.manifest.with_name("run-ledger.json"))
        else:
            total = sum(v["case_count"] for v in versions.values())
            print(f"{fingerprint} | {total} exact case digests")


if __name__ == "__main__":
    main()
