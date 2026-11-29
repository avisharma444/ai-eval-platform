#!/usr/bin/env python3
"""Read-only audit of one live German Credit evaluator version against official UCI data.

Run from the repo root using the configured training/test Python:
    backend/.venv/bin/python /path/to/reconcile-classifier.py --output /path/to/audit.json
Dependencies: scikit-learn and its existing runtime dependencies. Uses only public GET
requests, never submits reviews or scores held-out cases.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import itertools
import json
from math import exp, fsum, isfinite
from pathlib import Path
import platform
import re
from urllib.request import urlopen

from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_info, threadpool_limits


UCI_PAGE = "https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data"
UCI_DICTIONARY = "https://archive.ics.uci.edu/ml/machine-learning-databases/statlog/german/german.doc"
UCI_SYMBOLIC = "https://archive.ics.uci.edu/ml/machine-learning-databases/statlog/german/german.data"
OFFICIAL_SHA256 = "b21f3d81db8071257d5ff1deaeba1fd4303b62712e6fcc9715c7a86202cb5871"
API = "https://ai-eval-api-y9jf.onrender.com"
TARGET = "https://ai-eval-pattern-targets.onrender.com"
VERSION_ID = "94d636fc0e5b4d26bb2d6aca761d7c42"
DATASET_ID = "7787ff8bac034443b67faf4e72f9ae72"
MODEL_NAMES = ("logistic", "forest")
ABSOLUTE_TOLERANCE = 1e-11
# Explicit 1-based mapping from the symbolic data dictionary, independent of the
# project's schema ordering. Raw 9 is personal status/sex, 13 is age, 21 is label.
FIELDS = {
    1: ("checking_status", {"A11", "A12", "A13", "A14"}),
    2: ("duration_months", None),
    3: ("credit_history", {"A30", "A31", "A32", "A33", "A34"}),
    4: ("purpose", {"A40", "A41", "A42", "A43", "A44", "A45", "A46", "A47", "A48", "A49", "A410"}),
    5: ("credit_amount", None),
    6: ("savings_status", {"A61", "A62", "A63", "A64", "A65"}),
    7: ("employment_since", {"A71", "A72", "A73", "A74", "A75"}),
    8: ("installment_rate", None),
    10: ("other_debtors", {"A101", "A102", "A103"}),
    11: ("residence_since", None),
    12: ("property", {"A121", "A122", "A123", "A124"}),
    14: ("other_installment_plans", {"A141", "A142", "A143"}),
    15: ("housing", {"A151", "A152", "A153"}),
    16: ("existing_credits", None),
    17: ("job", {"A171", "A172", "A173", "A174"}),
    18: ("dependents", None),
    19: ("telephone", {"A191", "A192"}),
    20: ("foreign_worker", {"A201", "A202"}),
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def hex_digest(raw: bytes) -> str:
    return sha256(raw).hexdigest()


def content_digest(value) -> str:
    return "sha256:" + hex_digest(canonical(value))


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key: " + key)
        result[key] = value
    return result


def strict_loads(raw):
    def invalid_constant(value):
        raise ValueError("Invalid JSON constant: " + value)

    return json.loads(raw, object_pairs_hook=unique_keys, parse_constant=invalid_constant)


def read_public(url: str) -> bytes:
    with urlopen(url, timeout=90) as response:
        require(response.status == 200, f"GET {url} returned {response.status}")
        return response.read()


def parse_source(raw: bytes) -> dict:
    records = {}
    for number, line in enumerate(raw.decode("ascii").splitlines(), 1):
        tokens = line.split()
        require(len(tokens) == 21, f"Malformed UCI row {number}")
        features = {}
        for column, (name, domain) in FIELDS.items():
            token = tokens[column - 1]
            if domain is None:
                require(re.fullmatch(r"[1-9][0-9]*", token) is not None,
                        f"Bad integer at UCI row {number}, column {column}")
                features[name] = int(token)
                require(features[name] <= 2 ** 24, f"Promoted integer at UCI row {number}")
            else:
                require(token in domain, f"Bad category at UCI row {number}, column {column}")
                features[name] = token
        require(tokens[8] in {"A91", "A92", "A93", "A94", "A95"},
                f"Invalid status/sex at row {number}")
        require(re.fullmatch(r"[1-9][0-9]*", tokens[12]) is not None,
                f"Invalid age at row {number}")
        require(tokens[20] in {"1", "2"}, f"Bad label at row {number}")
        age = int(tokens[12])
        records[number] = {
            "line_sha256": hex_digest(line.encode("ascii")),
            "features": features,
            "source_label": int(tokens[20]),
            "label": int(tokens[20] == "1"),
            "source_age_years": age,
            "age_group": "under_30" if age < 30 else "30_plus",
        }
    require(len(records) == 1000, "Expected 1,000 UCI rows")
    require(len({canonical(row["features"]) for row in records.values()}) == len(records),
            "Retained predictor rows contain duplicates")
    return records


def independent_splits(records: dict) -> dict:
    rows = list(records)
    labels = [records[row]["label"] for row in rows]
    train_idx, remainder_idx = next(StratifiedShuffleSplit(
        n_splits=1, test_size=400, random_state=42).split(rows, labels))
    remainder = [rows[index] for index in remainder_idx]
    val_idx, test_idx = next(StratifiedShuffleSplit(
        n_splits=1, test_size=200, random_state=42
    ).split(remainder, [records[row]["label"] for row in remainder]))
    return {
        "train": sorted(rows[index] for index in train_idx),
        "validation": sorted(remainder[index] for index in val_idx),
        "test": sorted(remainder[index] for index in test_idx),
    }


def verify_splits(records: dict, splits: dict, provenance: dict) -> dict:
    require(provenance["split"] == {
        "seed": 42, "fractions": [0.6, 0.2, 0.2], "stratified_by": "label",
    }, "Wrong split declaration")
    verified = {}
    for name, count in (("train", 600), ("validation", 200), ("test", 200)):
        rows = splits[name]
        n_positive = sum(records[row]["label"] for row in rows)
        digest = hex_digest(canonical(rows))
        require(len(rows) == len(set(rows)) == count, f"Wrong split size for {name}")
        require(n_positive == count * 7 // 10, f"Wrong class distribution for {name}")
        require(provenance["splits"][name] == {
            "source_rows": rows, "positive_labels": n_positive, "source_rows_sha256": digest,
        }, f"Independent split IDs/counts/digest differ for {name}")
        tallies = Counter(
            (records[row]["age_group"], records[row]["label"]) for row in rows
        )
        verified[name] = {
            "row_count": count,
            "source_rows_sha256": digest,
            "label_1_good": n_positive,
            "label_0_bad": count - n_positive,
            "age_group_label_counts": {
                group: {"label_0_bad": tallies[group, 0], "label_1_good": tallies[group, 1]}
                for group in ("under_30", "30_plus")
            },
        }
    require(set().union(*(set(rows) for rows in splits.values())) == set(records),
            "Partition union differs from source rows")
    for a, b in itertools.combinations(splits, 2):
        require(set(splits[a]).isdisjoint(splits[b]),
                f"Partitions share source rows: {a}, {b}")
        require(
            {canonical(records[row]["features"]) for row in splits[a]}.isdisjoint(
                {canonical(records[row]["features"]) for row in splits[b]}
            ), f"Partitions share retained predictor rows: {a}, {b}"
        )
    return verified


def case_object(row_id: int, record: dict) -> dict:
    return {
        "id": f"credit-{row_id}", "input": {"features": record["features"]},
        "expected": {"label": record["label"]}, "metadata": {"age_group": record["age_group"]},
    }


def file_case(case: dict) -> dict:
    require(set(case) == {"case_key", "input", "expected", "metadata"}, "Unexpected JSONL fields")
    return {"id": case["case_key"], "input": case["input"], "expected": case["expected"],
            "metadata": case["metadata"]}


def field_comparison(actual, expected) -> list:
    differences = []
    for part in ("input", "expected", "metadata"):
        if canonical(actual[part]) != canonical(expected[part]):
            differences.append(part)
    return differences


def audit_cases(draft: bytes, live: dict, test_ids: list, records: dict, provenance: dict):
    require(hex_digest(draft) == provenance["test_draft_sha256"], "JSONL byte digest differs")
    entries = [file_case(strict_loads(line)) for line in draft.decode("utf-8").splitlines()]
    live_cases = live["cases"]
    require(live["dataset_id"] == DATASET_ID and live["id"] == VERSION_ID and live["number"] == 1,
            "Targeted the wrong production version")
    require(len(entries) == len(live_cases) == live["case_count"] == 200, "Wrong case count")
    require([case["id"] for case in entries] == [f"credit-{row}" for row in test_ids],
            "Draft IDs/order differ from the independent test partition")
    require([case["case_key"] for case in live_cases] == [case["id"] for case in entries],
            "Live IDs/order differ from draft")
    require(len({case["id"] for case in live_cases}) == 200, "Duplicate production case IDs")
    require([case["position"] for case in live_cases] == list(range(200)), "Live positions differ")
    summaries = []
    observed_content = []
    for row_id, draft_case, live_case in zip(test_ids, entries, live_cases, strict=True):
        row = records[row_id]
        expected = case_object(row_id, row)
        observed = file_case({key: live_case[key] for key in ("case_key", "input", "expected", "metadata")})
        expected_digest = content_digest(expected)
        recomputed_live_digest = content_digest(observed)
        require(live_case["origin"] == "IMPORTED" and live_case["generator"] is None,
                f"Unexpected origin or generator for {draft_case['id']}")
        local_mismatch = field_comparison(draft_case, expected)
        live_mismatch = field_comparison(observed, expected)
        digest_match = live_case["content_sha256"] == recomputed_live_digest == expected_digest
        recommendation = "APPROVE" if not (local_mismatch or live_mismatch or not digest_match) else "CORRECT"
        summaries.append({
            "case_key": expected["id"],
            "case_id": live_case["id"],
            "source_row": row_id,
            "source_line_sha256": row["line_sha256"],
            "source_class": row["source_label"],
            "expected_label": row["label"],
            "source_age_years": row["source_age_years"],
            "age_group": row["age_group"],
            "reconciled_features": row["features"],
            "local_source_mismatches": local_mismatch,
            "live_source_mismatches": live_mismatch,
            "live_content_matches_local": canonical(observed) == canonical(draft_case),
            "expected_content_sha256": expected_digest,
            "content_sha256": live_case["content_sha256"],
            "recomputed_live_content_sha256": recomputed_live_digest,
            "content_sha256_matches": digest_match,
            "live_position": live_case["position"],
            "live_review_status": live_case["review"]["status"],
            "review_record_present": any(live_case["review"][slot] is not None for slot in ("by", "at", "note")),
            "recommendation": recommendation,
            "reason": (
                "All 18 predictors, label, age group and review digest match the official source projection."
                if recommendation == "APPROVE" else "Source fields or exact content digest differ."
            ),
        })
        observed_content.append(observed)
    core_checksum = lambda rows: content_digest(sorted(rows, key=lambda case: case["id"]))
    live_checksum = core_checksum(observed_content)
    local_checksum = core_checksum(entries)
    require(live["status"] in {"DRAFT", "PUBLISHED"},
            "Unexpected production version status")
    require(live["checksum"] == (None if live["status"] == "DRAFT" else live_checksum),
            "Production checksum is inconsistent with its version state")
    require(sum(case["live_review_status"] == "UNREVIEWED" for case in summaries) == live["unreviewed"],
            "Unreviewed count differs from per-case statuses")
    return summaries, {
        "name": "german-credit-test-v1",
        "dataset_id": DATASET_ID,
        "version_id": VERSION_ID,
        "number": live["number"],
        "status": live["status"],
        "review_snapshot_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "case_count": live["case_count"],
        "unreviewed": live["unreviewed"],
        "published_checksum": live["checksum"],
        "canonical_local_content_sha256": local_checksum,
        "canonical_live_content_sha256": live_checksum,
        "expected_checksum_at_publication": local_checksum,
        "local_jsonl_sha256": hex_digest(draft),
        "api_version_url": API + "/versions/" + VERSION_ID,
        "live_review_states": dict(Counter(case["live_review_status"] for case in summaries)),
    }


def frozen_predictions(model: dict, predictors: list[dict]) -> list[float]:
    scores = []
    for row in predictors:
        values = [
            int(row[field] == category) if category is not None else row[field]
            for field, category in model["columns"]
        ]
        if model["model_id"] == "logistic":
            logit = fsum([model["intercept"], *(
                weight * value for weight, value in zip(model["weights"], values, strict=True)
            )])
            odds = exp(-abs(logit))
            scores.append((1.0 if logit >= 0.0 else odds) / (1.0 + odds))
            continue
        probabilities = []
        for tree in model["trees"]:
            index = 0
            seen = set()
            while isinstance(tree[index], list):
                require(index not in seen, "Forest artifact contains a cycle")
                seen.add(index)
                field, cutoff, left, right = tree[index]
                index = right if values[field] > cutoff else left
                require(0 <= index < len(tree), "Forest artifact contains an invalid child")
            probabilities.append(tree[index])
        scores.append(fsum(probabilities) / len(probabilities))
    return scores


def numeric_values(scores: list, name: str) -> None:
    require(len(scores) == 200 and all(type(s) in (float, int) and isfinite(s) and 0 <= s <= 1
                                       for s in scores), f"Invalid probabilities for {name}")


def compute_validation_metrics(labels: list, scores: list) -> dict:
    assigned = [int(score >= 0.5) for score in scores]
    positive = [score for label, score in zip(labels, scores, strict=True) if label == 1]
    negative = [score for label, score in zip(labels, scores, strict=True) if label == 0]
    tp = sum(label == assigned[index] == 1 for index, label in enumerate(labels))
    return {
        "accuracy": sum(a == b for a, b in zip(labels, assigned, strict=True)) / len(labels),
        "auc": fsum(1.0 if a > b else 0.5 if a == b else 0.0 for a in positive for b in negative)
        / (len(positive) * len(negative)),
        "brier_score": fsum((score - label) ** 2 for label, score in zip(labels, scores, strict=True))
        / len(labels),
        "f1": 2 * tp / (sum(labels) + sum(assigned)),
    }


def compare_fitted_parameters(name: str, pipeline: Pipeline, artifact: dict) -> dict:
    source_columns = []
    for encoded_name in pipeline.named_steps["encode"].get_feature_names_out():
        field, separator, category = encoded_name.partition("=")
        source_columns.append([field, category if separator else None])
    same_columns = source_columns == artifact["columns"]
    classifier = pipeline.named_steps["classifier"]
    if name == "logistic":
        scaler = pipeline.named_steps["scale"]
        weights = classifier.coef_[0] / scaler.scale_
        intercept = classifier.intercept_[0] - weights @ scaler.mean_
        return {
            "columns_match": same_columns,
            "coefficient_count": len(weights),
            "coefficients_match_exactly": weights.tolist() == artifact["weights"],
            "intercept_matches_exactly": float(intercept) == artifact["intercept"],
        }
    trees = []
    for estimator in classifier.estimators_:
        fitted = estimator.tree_
        nodes = []
        for index, child in enumerate(fitted.children_left):
            if child == -1:
                counts = fitted.value[index, 0]
                nodes.append(float(counts[1] / counts.sum()))
            else:
                nodes.append([
                    int(fitted.feature[index]), float(fitted.threshold[index]), int(child),
                    int(fitted.children_right[index]),
                ])
        trees.append(nodes)
    return {
        "columns_match": same_columns,
        "tree_count": len(trees),
        "forest_node_count": sum(len(tree) for tree in trees),
        "all_fitted_tree_nodes_match_exactly": trees == artifact["trees"],
    }


def independent_refit(records: dict, splits: dict, provenance: dict, frozen_scores: dict,
                      frozen_artifacts: dict) -> dict:
    train_x = [records[row]["features"] for row in splits["train"]]
    train_y = [records[row]["label"] for row in splits["train"]]
    val_x = [records[row]["features"] for row in splits["validation"]]
    models = {
        "logistic": Pipeline([
            ("encode", DictVectorizer(sparse=False)),
            ("scale", StandardScaler()),
            ("classifier", LogisticRegression(C=1.0, solver="lbfgs", max_iter=1000, tol=1e-8)),
        ]),
        "forest": Pipeline([
            ("encode", DictVectorizer(sparse=False)),
            ("classifier", RandomForestClassifier(
                n_estimators=64, max_depth=6, min_samples_leaf=3, max_features="sqrt",
                random_state=42, n_jobs=1,
            )),
        ]),
    }
    packages = {name: version(name) for name in provenance["environment"]["packages"]}
    environment = {
        "python": platform.python_version(), "system": platform.system(), "machine": platform.machine(),
        "packages": packages,
        "numeric_backends": [
            {key: item.get(key) for key in ("internal_api", "version", "architecture")}
            for item in threadpool_info()
        ],
        "training_threads": 1,
    }
    environment_matches = environment == provenance["environment"]
    max_diffs = {}
    mismatch_counts = {}
    parameter_comparisons = {}
    with threadpool_limits(limits=1):
        for name, model in models.items():
            model.fit(train_x, train_y)
            require(list(model.classes_) == [0, 1], f"Wrong class orientation for {name}")
            for step_name, step in model.steps:
                declared = provenance["model_settings"][name][step_name]
                observed_params = {
                    key: f"{value.__module__}.{value.__qualname__}" if isinstance(value, type) else value
                    for key, value in step.get_params(deep=False).items()
                }
                require(type(step).__name__ == declared["class"] and observed_params == declared["params"],
                        f"Model settings differ for {name}.{step_name}")
            calculated = model.predict_proba(val_x)[:, 1]
            deviations = [abs(a - b) for a, b in zip(calculated, frozen_scores[name], strict=True)]
            max_diffs[name] = float(max(deviations))
            mismatch_counts[name] = int(sum(delta > ABSOLUTE_TOLERANCE for delta in deviations))
            comparison = compare_fitted_parameters(name, model, frozen_artifacts[name])
            parameter_comparisons[name] = comparison
            if environment_matches:
                require(mismatch_counts[name] == 0, f"Validation refit differs for {name} in recorded environment")
                require(all(value for value in comparison.values() if type(value) is bool),
                        f"Frozen fitted parameters differ for {name} in the recorded environment")
    return {
        "model_settings_match_frozen_provenance": True,
        "training_rows_used": len(train_x),
        "validation_rows_scored": len(val_x),
        "held_out_test_rows_scored": 0,
        "environment": environment,
        "recorded_environment_matches": environment_matches,
        "validation_refit_max_absolute_deviation": max_diffs,
        "validation_refit_count_over_tolerance": mismatch_counts,
        "exact_frozen_parameter_comparisons": parameter_comparisons,
        "absolute_tolerance": ABSOLUTE_TOLERANCE,
    }


def audit_models(project: Path, provenance: dict, records: dict, splits: dict,
                 apps: list, health: dict) -> dict:
    raw_baselines = (project / "artifacts/validation_scores.json").read_bytes()
    references = strict_loads(raw_baselines)
    require(set(references) == set(MODEL_NAMES), "Unexpected PSI array keys")
    require(hex_digest(raw_baselines) == provenance["artifact_sha256"]["artifacts/validation_scores.json"],
            "Validation score artifact digest differs")
    require(references["logistic"] != references["forest"], "PSI arrays were duplicated")
    model_index = {
        app["name"]: app for app in apps if app["name"] in {f"german-credit-{name}" for name in MODEL_NAMES}
    }
    val_x = [records[row]["features"] for row in splits["validation"]]
    val_y = [records[row]["label"] for row in splits["validation"]]
    expected_vocabulary = {
        (field, value if isinstance(value, str) else None)
        for row in splits["train"] for field, value in records[row]["features"].items()
    }
    result = {}
    frozen_artifacts = {}
    for name in MODEL_NAMES:
        path = f"credit_demo/models/{name}.json"
        raw = (project / path).read_bytes()
        model = strict_loads(raw)
        frozen_artifacts[name] = model
        artifact_sha256 = hex_digest(raw)
        require(artifact_sha256 == provenance["artifact_sha256"][path], f"Digest mismatch for {name}")
        require(health["classifier_models"][name] == f"sha256:{artifact_sha256}",
                f"Production health serves a different model for {name}")
        require(model["model_id"] == name and model["format_version"] == 1, f"Wrong model format for {name}")
        columns = [tuple(col) for col in model["columns"]]
        require(len(columns) == len(set(columns)) and set(columns) == expected_vocabulary,
                f"Encoded columns differ from training-only predictor vocabulary for {name}")
        app = model_index[f"german-credit-{name}"]
        require(app["plugin_id"] == "classifier" and app["connector_id"] == "http-prediction"
                and app["connector_config"] == {"url": TARGET + "/predict/" + name},
                f"Unexpected deployed application config for {name}")
        reference = app["check_config"]["psi"]["reference_scores"]
        require(canonical(reference) == canonical(references[name]), f"Live PSI baseline differs for {name}")
        attributes = {metric: app["check_config"][metric]["sensitive_attribute"]
                      for metric in ("selection_rate_ratio", "equal_opportunity_gap")}
        require(set(attributes.values()) == {"age_group"}, "Fairness attribute mismatch")
        numeric_values(reference, name)
        predicted_reference = frozen_predictions(model, val_x)
        numeric_values(predicted_reference, name)
        max_difference = max(abs(a - b) for a, b in zip(predicted_reference, reference, strict=True))
        require(max_difference <= ABSOLUTE_TOLERANCE, f"Frozen scores do not match PSI reference for {name}")
        metrics = compute_validation_metrics(val_y, reference)
        old_metrics = provenance["validation_metrics_at_threshold_0_5"][name]
        require(all(abs(value - old_metrics[key]) <= ABSOLUTE_TOLERANCE for key, value in metrics.items()),
                f"Recomputed validation metrics differ for {name}")
        result[name] = {
            "production_application_id": app["id"],
            "inference_endpoint": app["connector_config"]["url"],
            "production_artifact_sha256": f"sha256:{artifact_sha256}",
            "exact_live_psi_reference_matches_frozen_file": True,
            "canonical_psi_reference_sha256": content_digest(reference),
            "reference_scores": len(reference),
            "reference_population": "validation",
            "validation_row_ids_sha256": provenance["splits"]["validation"]["source_rows_sha256"],
            "independent_artifact_rescore_max_absolute_deviation": max_difference,
            "encoded_vocabulary_matches_training_rows": True,
            "declared_fairness_attributes": attributes,
            "recomputed_validation_metrics_only": metrics,
        }
    return {
        "target_health_url": TARGET + "/health",
        "target_build_revision": health["build"]["revision"],
        "validation_scores_artifact_sha256": hex_digest(raw_baselines),
        "models": result,
        "independent_training_only_refit": independent_refit(
            records, splits, provenance, references, frozen_artifacts,
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    repo = args.repo.resolve()
    project = repo / "applications/credit_demo"
    source_file = project / "source/german.data"
    paths = {
        "official": UCI_SYMBOLIC,
        "live": API + "/versions/" + VERSION_ID,
        "dataset": API + "/datasets/" + DATASET_ID,
        "apps": API + "/applications",
        "health": TARGET + "/health",
    }
    with ThreadPoolExecutor(max_workers=len(paths)) as pool:
        responses = dict(zip(paths, pool.map(read_public, paths.values()), strict=True))
    raw = responses["official"]
    require(raw == source_file.read_bytes() and hex_digest(raw) == OFFICIAL_SHA256,
            "Fresh official file differs from the vendored pinned source")
    provenance_raw = (project / "artifacts/provenance.json").read_bytes()
    provenance = strict_loads(provenance_raw)
    declared = provenance["source"]
    require(declared["raw_url"] == UCI_SYMBOLIC and declared["raw_sha256"] == OFFICIAL_SHA256
            and declared["doi"] == "10.24432/C5NC77" and declared["license"] == "CC BY 4.0"
            and declared["label_mapping"] == {"1": 1, "2": 0}, "Source provenance mismatch")
    records = parse_source(raw)
    require(len({tuple(line.split()) for line in raw.decode("ascii").splitlines()}) == len(records),
            "Official symbolic source contains duplicate rows")
    splits = independent_splits(records)
    split_summary = verify_splits(records, splits, provenance)
    summaries, dataset = audit_cases(
        (repo / "data/testsets/german-credit-test-v1.jsonl").read_bytes(),
        strict_loads(responses["live"]), splits["test"], records, provenance,
    )
    dataset_record = strict_loads(responses["dataset"])
    require(dataset_record["name"] == dataset["name"] and dataset_record["plugin_id"] == "classifier"
            and "10.24432/C5NC77" in dataset_record["description"], "Live dataset attribution mismatch")
    counts = Counter(row["recommendation"] for row in summaries)
    report = {
        "schema_version": 1,
        "automated_audit_only": True,
        "human_approval_recorded": False,
        "dataset": dataset,
        "summary": {
            "cases_reviewed_by_automation": len(summaries),
            "recommended_approve": counts["APPROVE"],
            "requiring_correction": counts["CORRECT"],
            "rejected": counts["REJECT"],
            "local_content_matches_production": all(row["live_content_matches_local"] for row in summaries),
            "all_live_per_case_digests_verified": all(row["content_sha256_matches"] for row in summaries),
            "publication_recommendation": (
                "Recommend publication after explicit human approval through the review API"
                if counts["APPROVE"] == len(summaries) else "Resolve discrepancies before human approval"
            ),
        },
        "source": {
            "dataset_url": UCI_PAGE, "column_dictionary_url": UCI_DICTIONARY,
            "official_download_url": UCI_SYMBOLIC, "doi": declared["doi"],
            "license": declared["license"], "raw_sha256": OFFICIAL_SHA256,
            "official_bytes_match_vendored_source": True,
            "number_of_source_rows": len(records),
            "rows_with_missing_or_malformed_fields": 0,
            "duplicate_full_rows": 0,
            "duplicate_retained_predictor_rows": 0,
            "label_mapping": declared["label_mapping"],
            "retained_columns": {str(column): features[0] for column, features in FIELDS.items()},
            "excluded_columns": {"9": "personal status and sex", "13": "age in years",
                                 "21": "expected label only"},
            "age_group_definition": "under_30 if age < 30, otherwise 30_plus",
        },
        "partition_verification": {
            "declared_stratification_reproduced_independently": True, "split_seed": 42, "splits": split_summary,
            "partition_overlap_source_ids": 0, "partition_overlap_retained_predictors": 0,
        },
        "target_input_boundary_source_inspected": {
            "connector_source": "backend/app/plugins/classifier/connector.py",
            "target_schema_source": "applications/credit_demo/credit_demo/schemas.py",
            "observation": (
                "The connector extracts case.input.features and sends only a features wrapper. "
                "The target's strict request schema lists the 18 retained predictors. "
                "Source label and age group are used by evaluation checks."
            ),
        },
        "model_provenance_file_sha256": hex_digest(provenance_raw),
        "model_and_psi_verification": audit_models(
            project, provenance, records, splits, strict_loads(responses["apps"]), strict_loads(responses["health"]),
        ),
        "limitations": [
            "The fixture is historical German Credit. It does not establish external validity for lending populations.",
            "The isolated validation and test partitions are random draws from the same historical source. Their PSI is a distribution comparison within this benchmark, not evidence of time-based or live portfolio drift.",
            "Age bands are a two-group proxy. Remaining predictors including the foreign-worker indicator can correlate with sensitive attributes. Dataset parity does not prove absence of proxy effects, contemporaneous availability of predictors, or fairness.",
            "Training hash parity is qualified by the recorded numerical environment. Deployment is bound to the exact frozen artifacts. Validation score verification did not score held-out cases or tune thresholds.",
        ],
        "cases": summaries,
    }
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"dataset": dataset, "summary": report["summary"],
                      "model_verification": report["model_and_psi_verification"]}, indent=2))
    require(counts["APPROVE"] == len(summaries), "Audit found discrepancies")


if __name__ == "__main__":
    main()
