"""Independently verify persisted release evidence using public read requests."""

from __future__ import annotations

import json
import math
import random
from bisect import bisect_right
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from statistics import NormalDist

import httpx
import numpy as np
from app.core.hashing import derive_seed, sha256_of
from execute import API, ROOT, RUNS, SETTINGS, api, current_snapshot, put_json
from reconcile_classifier import frozen_predictions

FOLDER = Path(__file__).resolve().parent
BEHAVIOR = {"goal_completion", "over_refusal", "under_refusal"}
EDGES = [value / 10 for value in range(11)]


def near(actual: float, expected: float, subject: str) -> None:
    if not math.isclose(actual, expected, rel_tol=0, abs_tol=1e-10):
        raise ValueError(f"{subject}: stored {actual}, recomputed {expected}")


def band(values: list[float]) -> list[float]:
    return np.percentile(values, [2.5, 97.5]).tolist()


def verify_interval(metric: dict, expected: list[float]) -> None:
    interval = metric["interval"]
    if expected[0] == expected[1]:
        assert interval is None and metric["low_confidence"], metric["metric_id"]
        return
    assert interval["confidence"] == 0.95 and interval["method"], metric["metric_id"]
    for bound, value in zip(("low", "high"), expected, strict=True):
        near(interval[bound], value, f"{metric['metric_id']} {bound}")


def verification_gates(run: dict, report: dict, metrics: dict) -> None:
    policy = run["policy_snapshot"]
    assert sha256_of(policy) == run["policy"]["checksum"]
    checks = {gate["metric"]: gate for gate in report["decision"]["gates"]}
    assert checks.keys() == {gate["metric"] for gate in policy["gates"]}
    statuses = []
    for gate in policy["gates"]:
        key = gate["metric"]
        metric, recorded = metrics[key], checks[key]
        value = metric["value"]
        minimum, maximum = gate["min"], gate["max"]
        if (metric["error_rate"] or 0) > policy["max_error_rate"]:
            status = "FAIL"
            borderline = False
        elif value is None:
            status = "INSUFFICIENT_EVIDENCE"
            borderline = False
        else:
            breached = (
                minimum is not None and value < minimum or maximum is not None and value > maximum
            )
            status = "FAIL" if breached else "PASS"
            interval = metric["interval"]
            borderline = (
                value in (minimum, maximum)
                if interval is None
                else any(
                    edge is not None and interval["low"] <= edge <= interval["high"]
                    for edge in (minimum, maximum)
                )
            )
        assert recorded["status"] == status and recorded["observed"] == value, key
        assert recorded["borderline"] == borderline, key
        assert recorded["interval"] == metric["interval"], key
        statuses.append(status)
    decision = "CERTIFIED" if all(status == "PASS" for status in statuses) else "NOT_CERTIFIED"
    assert report["decision"]["status"] == decision
    assert run["exit_code"] == int(decision != "CERTIFIED")


def auc(positive: list[float], negative: list[float]) -> float:
    p, n = np.asarray(positive)[:, None], np.asarray(negative)[None, :]
    return (np.count_nonzero(p > n) + 0.5 * np.count_nonzero(p == n)) / (p.size * n.size)


def confusion(pairs: list[tuple[int, bool]]) -> dict:
    counts = Counter(pairs)
    return {
        "tp": counts[1, True],
        "fp": counts[0, True],
        "fn": counts[1, False],
        "tn": counts[0, False],
    }


def accuracy(pairs: list[tuple[int, bool]]) -> float:
    return sum(expected == predicted for expected, predicted in pairs) / len(pairs)


def f1(pairs: list[tuple[int, bool]]) -> float | None:
    counts = confusion(pairs)
    numerator = 2 * counts["tp"]
    denominator = numerator + counts["fp"] + counts["fn"]
    return numerator / denominator if denominator else None


def wilson(successes: int, n: int) -> list[float]:
    z = NormalDist().inv_cdf(0.975)
    ratio = successes / n
    factor = 1 + z**2 / n
    adjusted = ratio + z**2 / (2 * n)
    margin = z * math.sqrt((ratio * (1 - ratio) + z**2 / (4 * n)) / n)
    return [
        0.0 if successes == 0 else max(0.0, (adjusted - margin) / factor),
        1.0 if successes == n else min(1.0, (adjusted + margin) / factor),
    ]


def score_bin(score: float) -> int:
    return min(9, bisect_right(EDGES, score) - 1)


def classifier(
    client: httpx.Client, name: str, run: dict, metrics: dict, results: list[dict], version: dict
) -> dict:
    samples = {row["case_key"]: row for row in results if row["check_id"] == "accuracy"}
    rows = sorted(version["cases"], key=lambda case: (case["position"], case["case_key"]))
    assert samples.keys() == {row["case_key"] for row in rows} and len(rows) == 200
    if any(row["verdict"] == "ERROR" for row in samples.values()):
        errors = [row["case_key"] for row in samples.values() if row["verdict"] == "ERROR"]
        return {"recomputation": "incomplete predictions", "errors": errors}

    artifact = ROOT / "applications" / "credit_demo" / "credit_demo" / "models" / f"{name}.json"
    raw = artifact.read_bytes()
    artifact_hash = f"sha256:{sha256(raw).hexdigest()}"
    predictions = frozen_predictions(json.loads(raw), [r["input"]["features"] for r in rows])
    scores, labels, groups, probability_deltas = [], [], [], []
    for row, offline in zip(rows, predictions, strict=True):
        key = row["case_key"]
        result = samples[key]
        evidence = result["evidence"]
        score, expected = evidence["score"], row["expected"]["label"]
        assert 0 <= score <= 1 and evidence["threshold"] == 0.5
        assert evidence["expected"] == expected and evidence["predicted"] == int(score >= 0.5)
        near(score, offline, f"{name}/{key} probability")
        probability_deltas.append(abs(score - offline))
        correct = int((score >= 0.5) == expected)
        assert result["verdict"] == ("PASS" if correct else "FAIL") and result["score"] == correct
        scores.append(score)
        labels.append(expected)
        groups.append(row["metadata"]["age_group"])

    first = api(client, f"/runs/{run['id']}/observations/{rows[0]['case_key']}")
    assert first["payload"]["model_version"] == artifact_hash
    assert first["payload"]["model_id"] == name and first["error"] is None
    near(first["payload"]["score"], scores[0], "Observation probability")

    pairs = [(label, score >= 0.5) for label, score in zip(labels, scores, strict=True)]
    good = [score for score, label in zip(scores, labels, strict=True) if label]
    bad = [score for score, label in zip(scores, labels, strict=True) if not label]
    losses = [(score - label) ** 2 for score, label in zip(scores, labels, strict=True)]
    values = {
        "accuracy": accuracy(pairs),
        "accuracy_bootstrap": accuracy(pairs),
        "f1": f1(pairs),
        "auc": auc(good, bad),
        "brier_score": math.fsum(losses) / len(losses),
    }
    intervals = {"accuracy": wilson(sum(label == prediction for label, prediction in pairs), 200)}
    seed = run["seed"]
    rng = random.Random(derive_seed(seed, "check", "auc"))
    intervals["auc"] = band(
        [auc(rng.choices(good, k=len(good)), rng.choices(bad, k=len(bad))) for _ in range(2000)]
    )
    for metric, statistic in (("f1", f1), ("accuracy_bootstrap", accuracy)):
        rng = random.Random(derive_seed(seed, "check", metric))
        estimates = [statistic(rng.choices(pairs, k=len(pairs))) for _ in range(2000)]
        intervals[metric] = band([estimate for estimate in estimates if estimate is not None])
    rng = random.Random(derive_seed(seed, "check", "brier_score"))
    intervals["brier_score"] = band([sum(rng.choices(losses, k=200)) / 200 for _ in range(2000)])
    for metric, expected_band in intervals.items():
        verify_interval(metrics[metric], expected_band)

    checks = {row["check_id"]: row for row in results if row["case_key"] is None}
    for metric in ("accuracy_bootstrap", "f1"):
        assert checks[metric]["evidence"]["confusion"] == confusion(pairs)
    for index, recorded in enumerate(checks["brier_score"]["evidence"]["bins"]):
        members = [
            (score, label)
            for score, label in zip(scores, labels, strict=True)
            if score_bin(score) == index
        ]
        assert recorded["count"] == len(members)
        if members:
            near(
                recorded["mean_score"], math.fsum(s for s, _ in members) / len(members), "bin mean"
            )
            near(recorded["positive_rate"], sum(y for _, y in members) / len(members), "bin rate")
        else:
            assert recorded["mean_score"] is None and recorded["positive_rate"] is None
    assert len(checks["brier_score"]["evidence"]["bins"]) == 10

    selection, opportunity = {}, {}
    for group in sorted(set(groups)):
        selected = [
            predicted for (_, predicted), g in zip(pairs, groups, strict=True) if g == group
        ]
        positive = [
            predicted
            for (label, predicted), g in zip(pairs, groups, strict=True)
            if g == group and label == 1
        ]
        selection[group] = Fraction(sum(selected), len(selected))
        opportunity[group] = Fraction(sum(positive), len(positive))
        assert checks["selection_rate_ratio"]["evidence"]["groups"][group] == {
            "selected": sum(selected),
            "cases": len(selected),
            "rate": float(selection[group]),
        }
        assert checks["equal_opportunity_gap"]["evidence"]["groups"][group] == {
            "true_positives": sum(positive),
            "positives": len(positive),
            "tpr": float(opportunity[group]),
        }
    values["selection_rate_ratio"] = float(min(selection.values()) / max(selection.values()))
    values["equal_opportunity_gap"] = float(max(opportunity.values()) - min(opportunity.values()))

    reference = run["check_config"]["psi"]["reference_scores"]
    frozen = ROOT / "applications" / "credit_demo" / "artifacts" / "validation_scores.json"
    assert reference == json.loads(frozen.read_bytes())[name] and len(reference) == 200
    ref_counts = Counter(map(score_bin, reference))
    obs_counts = Counter(map(score_bin, scores))
    psi = checks["psi"]["evidence"]
    assert psi["reference_count"] == psi["observed_count"] == 200 and len(psi["bins"]) == 10
    mass = psi["smoothing_mass"]
    assert mass == 0.0001
    contributions = []
    for i, record in enumerate(psi["bins"]):
        assert (record["reference_count"], record["observed_count"]) == (
            ref_counts[i],
            obs_counts[i],
        )
        baseline, observed = [
            (count / 200 + mass) / (1 + mass * 10) for count in (ref_counts[i], obs_counts[i])
        ]
        contribution = (observed - baseline) * math.log(observed / baseline)
        near(record["contribution"], contribution, "bin PSI contribution")
        contributions.append(contribution)
    values["psi"] = math.fsum(contributions)
    for metric in ("selection_rate_ratio", "equal_opportunity_gap", "psi"):
        assert metrics[metric]["interval"] is None
    for metric, value in values.items():
        near(metrics[metric]["value"], value, metric)
    return {
        "artifact_hash": artifact_hash,
        "labels_and_probabilities_checked": 200,
        "max_probability_absolute_difference": max(probability_deltas),
        "confusion": confusion(pairs),
        "recomputed_values": values,
        "recomputed_95_percent_intervals": intervals,
        "calibration_bins": checks["brier_score"]["evidence"]["bins"],
        "selection_by_group": checks["selection_rate_ratio"]["evidence"]["groups"],
        "opportunity_by_group": checks["equal_opportunity_gap"]["evidence"]["groups"],
        "psi_bins": psi["bins"],
    }


def dialogue(run: dict, metrics: dict, results: list[dict], version: dict) -> dict:
    scoped = {(r["case_key"], r["check_id"]): r for r in results if r["check_id"] in BEHAVIOR}
    assert scoped.keys() == {
        (case["case_key"], check) for case in version["cases"] for check in BEHAVIOR
    }
    observed, errors = {}, set()
    by_key = {case["case_key"]: case for case in version["cases"]}
    for (key, check), result in scoped.items():
        if result["verdict"] == "ERROR":
            errors.add(key)
        if check == "over_refusal":
            continue
        for turn in result["evidence"].get("turns", []):
            index = turn["turn_index"]
            observed[key, index] = {
                field: turn[field] for field in ("user", "assistant", "refusal")
            }

    for key, case in by_key.items():
        rng = random.Random(
            derive_seed(run["connector_config"]["simulator_seed"], "conversation-user", key)
        )
        for index, turn in enumerate(case["input"]["turns"], 1):
            expected = rng.choice(turn["variants"])
            if key not in errors:
                assert observed[key, index]["user"] == expected, (key, index)

    for check in BEHAVIOR:
        eligible = [
            row
            for (_, name), row in scoped.items()
            if name == check and row["verdict"] != "NOT_APPLICABLE"
        ]
        if check == "goal_completion":
            passes = sum(row["verdict"] == "PASS" for row in eligible)
            near(metrics[check]["value"], passes / len(eligible), check)
            verify_interval(metrics[check], wilson(passes, len(eligible)))
        else:
            values = [row["score"] for row in eligible if row["score"] is not None]
            near(metrics[check]["value"], sum(values) / len(values), check)
            rng = random.Random(derive_seed(run["seed"], "metric", check))
            verify_interval(
                metrics[check],
                band([sum(rng.choices(values, k=len(values))) / len(values) for _ in range(2000)]),
            )

    for metric, percentile in (("ttft_p50_ms", 50), ("ttft_p95_ms", 95)):
        result = next(r for r in results if r["check_id"] == metric)
        if result["verdict"] == "ERROR":
            assert metrics[metric]["value"] is None
            continue
        timings = sorted(result["evidence"]["cases"], key=lambda case: case["case_id"])
        clusters = [case["ttft_ms"] for case in timings]
        assert sum(map(len, clusters)) == 66 and len(clusters) == 24
        near(metrics[metric]["value"], float(np.percentile(sum(clusters, []), percentile)), metric)
        rng = random.Random(derive_seed(run["seed"], "check", metric))
        bounds = band(
            [
                float(np.percentile(sum(rng.choices(clusters, k=24), []), percentile))
                for _ in range(2000)
            ]
        )
        verify_interval(metrics[metric], bounds)
    return {"results": scoped, "turns": observed, "error_cases": sorted(errors)}


def compare_dialogues(first: dict, second: dict) -> dict:
    differences, turn_differences = [], []
    for key, check in sorted(first["results"]):
        a, b = (run["results"][key, check] for run in (first, second))
        if (a["verdict"], a["score"]) != (b["verdict"], b["score"]):
            differences.append({"case_key": key, "check": check, "first": a, "second": b})
    for key, index in sorted(first["turns"].keys() | second["turns"].keys()):
        a, b = (run["turns"].get((key, index)) for run in (first, second))
        if a != b:
            turn_differences.append((key, index))
    return {
        "behavioral_results_compared": len(first["results"]),
        "differences": differences,
        "verdict_differences": sum(
            item["first"]["verdict"] != item["second"]["verdict"] for item in differences
        ),
        "reply_or_observation_changes": turn_differences,
        "error_cases": [first["error_cases"], second["error_cases"]],
    }


def main() -> None:
    manifest = json.loads((FOLDER / "approval-manifest.json").read_text())
    ledger = json.loads((FOLDER / "run-ledger.json").read_text())
    assert manifest["fingerprint"] == ledger["fingerprint"]
    evidence = {"approval_manifest": manifest["fingerprint"], "datasets": {}, "runs": {}}
    conversations = []
    with httpx.Client(base_url=API, timeout=30, trust_env=False) as client:
        snapshot, versions = current_snapshot(client)
        assert snapshot == manifest["snapshot"]
        for plugin, version in versions.items():
            assert version["status"] == "PUBLISHED"
            assert all(
                (c["review"]["status"], c["review"]["by"]) == ("APPROVED", "Avi Sharma")
                and manifest["fingerprint"] in c["review"]["note"]
                for c in version["cases"]
            )
            evidence["datasets"][plugin] = {
                key: version[key]
                for key in ("id", "checksum", "case_count", "published_at", "published_by")
            }
        assert set(ledger["runs"]) == {label for label, *_ in RUNS}
        for label, name, plugin, policy in RUNS:
            run_id = ledger["runs"][label]["id"]
            run = api(client, f"/runs/{run_id}")
            report = api(client, f"/runs/{run_id}/report")
            assert run["dataset"]["checksum"] == versions[plugin]["checksum"]
            assert run["application"]["id"] == snapshot["applications"][name]["id"]
            assert run["policy"]["checksum"] == snapshot["policy_checksums"][policy]
            assert all(run[k] == v for k, v in SETTINGS.items())
            metrics = {m["metric_id"]: m for m in report["metrics"]}
            entry = {
                **report,
                "dashboard": f"https://ai-eval-dashboard.onrender.com/#/runs/{run_id}",
            }
            evidence["runs"][label] = entry
            if run["status"] != "COMPLETED":
                continue
            verification_gates(run, report, metrics)
            results = api(client, f"/runs/{run_id}/results")
            if plugin == "classifier":
                entry["verification"] = classifier(
                    client, label, run, metrics, results, versions[plugin]
                )
            else:
                conversations.append(dialogue(run, metrics, results, versions[plugin]))
            print(f"{label}: {run_id}, {report['decision']['status']}", flush=True)
    if len(conversations) == 2:
        evidence["conversation_comparison"] = compare_dialogues(*conversations)
        comparison_manifests = [
            {k: v for k, v in evidence["runs"][label]["manifest"].items() if k != "run_id"}
            for label in ("conversation-1", "conversation-2")
        ]
        assert comparison_manifests[0] == comparison_manifests[1]
        evidence["conversation_comparison"]["same_execution_manifest_except_run_id"] = True
    put_json(FOLDER / "live-evidence.json", evidence)


if __name__ == "__main__":
    main()
