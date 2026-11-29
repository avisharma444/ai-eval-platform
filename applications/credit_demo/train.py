"""Rebuild the credit model assets offline from the checksum-pinned UCI file."""

import argparse
import json
import platform
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from credit_demo.dataset import (
    SEED,
    SOURCE_SHA256,
    SourceRow,
    load_source,
    split_rows,
    test_draft_bytes,
)
from credit_demo.inference import ForestArtifact, LogisticArtifact, TreeNode
from credit_demo.schemas import ModelId
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, f1_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_info, threadpool_limits

PROJECT = Path(__file__).resolve().parent
RAW_URL = "https://archive.ics.uci.edu/ml/machine-learning-databases/statlog/german/german.data"
DATASET_URL = "https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data"
TRAINING_LIBRARIES = ("scikit-learn", "numpy", "scipy", "joblib", "threadpoolctl", "pydantic")


def fit_models(train: list[SourceRow]) -> dict[ModelId, Pipeline]:
    logistic = Pipeline([
        ("encode", DictVectorizer(sparse=False)),
        ("scale", StandardScaler()),
        ("classifier", LogisticRegression(C=1.0, solver="lbfgs", max_iter=1000, tol=1e-8)),
    ])
    forest = Pipeline([
        ("encode", DictVectorizer(sparse=False)),
        ("classifier", RandomForestClassifier(
            n_estimators=64, max_depth=6, min_samples_leaf=3, max_features="sqrt",
            random_state=SEED, n_jobs=1,
        )),
    ])
    features = [row.features.model_dump() for row in train]
    labels = [row.label for row in train]
    with threadpool_limits(limits=1):
        logistic.fit(features, labels)
        forest.fit(features, labels)
    return {"logistic": logistic, "forest": forest}


def columns(model: Pipeline) -> list[tuple[str, str | None]]:
    fields = model.named_steps["encode"].get_feature_names_out()
    return [
        (name, category if separator else None)
        for name, separator, category in (field.partition("=") for field in fields)
    ]


def export_logistic(model: Pipeline) -> LogisticArtifact:
    classifier = model.named_steps["classifier"]
    scaler = model.named_steps["scale"]
    # Fold standardization into the coefficients to serve one affine expression.
    weights = classifier.coef_[0] / scaler.scale_
    intercept = classifier.intercept_[0] - weights @ scaler.mean_
    return LogisticArtifact(
        format_version=1, model_id="logistic", columns=columns(model),
        weights=weights.tolist(), intercept=float(intercept),
    )


def export_forest(model: Pipeline) -> ForestArtifact:
    trees = []
    for estimator in model.named_steps["classifier"].estimators_:
        tree = estimator.tree_
        nodes: list[TreeNode] = []
        for node in range(tree.node_count):
            if tree.children_left[node] == -1:
                counts = tree.value[node, 0]
                nodes.append(float(counts[1] / counts.sum()))
            else:
                nodes.append((
                    int(tree.feature[node]), float(tree.threshold[node]),
                    int(tree.children_left[node]), int(tree.children_right[node]),
                ))
        trees.append(nodes)
    return ForestArtifact(format_version=1, model_id="forest", columns=columns(model), trees=trees)


def split_record(rows: list[SourceRow]) -> dict:
    ids = [row.source_row for row in rows]
    return {
        "source_rows": ids,
        "source_rows_sha256": sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest(),
        "positive_labels": sum(row.label for row in rows),
    }


def model_settings(model: Pipeline) -> dict:
    return {
        name: {
            "class": type(step).__name__,
            "params": {
                key: (
                    f"{value.__module__}.{value.__qualname__}" if isinstance(value, type) else value
                )
                for key, value in step.get_params(deep=False).items()
            },
        }
        for name, step in model.steps
    }


def rebuild(source: Path, output: Path) -> None:
    train, validation, test = split_rows(load_source(source))
    models = fit_models(train)
    model_dir = output / "credit_demo" / "models"
    artifacts_dir = output / "artifacts"
    model_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    artifact_checksums = {}
    for artifact in (export_logistic(models["logistic"]), export_forest(models["forest"])):
        path = model_dir / f"{artifact.model_id}.json"
        raw = artifact.model_dump_json().encode() + b"\n"
        path.write_bytes(raw)
        artifact_checksums[path.relative_to(output).as_posix()] = sha256(raw).hexdigest()

    validation_features = [row.features.model_dump() for row in validation]
    validation_labels = [row.label for row in validation]
    validation_scores = {}
    validation_metrics = {}
    with threadpool_limits(limits=1):
        for model_id, model in models.items():
            positive_column = model.classes_.tolist().index(1)
            scores = model.predict_proba(validation_features)[:, positive_column]
            predicted = scores >= 0.5
            validation_scores[model_id] = scores.tolist()
            validation_metrics[model_id] = {
                "accuracy": accuracy_score(validation_labels, predicted),
                "auc": roc_auc_score(validation_labels, scores),
                "brier_score": brier_score_loss(validation_labels, scores),
                "f1": f1_score(validation_labels, predicted),
            }
    scores_path = artifacts_dir / "validation_scores.json"
    scores_json = json.dumps(validation_scores, separators=(",", ":"), allow_nan=False)
    scores_bytes = (scores_json + "\n").encode()
    scores_path.write_bytes(scores_bytes)
    scores_relative_path = scores_path.relative_to(output).as_posix()
    artifact_checksums[scores_relative_path] = sha256(scores_bytes).hexdigest()

    provenance = {
        "source": {
            "citation": (
                "Hofmann, H. (1994). Statlog (German Credit Data). UCI Machine Learning Repository."
            ),
            "dataset_url": DATASET_URL,
            "doi": "10.24432/C5NC77",
            "license": "CC BY 4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "raw_url": RAW_URL,
            "raw_sha256": SOURCE_SHA256,
            "label_mapping": {"1": 1, "2": 0},
        },
        "split": {"seed": SEED, "fractions": [0.6, 0.2, 0.2], "stratified_by": "label"},
        "splits": {
            "train": split_record(train),
            "validation": split_record(validation),
            "test": split_record(test),
        },
        "environment": {
            "python": platform.python_version(),
            "system": platform.system(),
            "machine": platform.machine(),
            "packages": {package: version(package) for package in TRAINING_LIBRARIES},
            "numeric_backends": [
                {key: backend.get(key) for key in ("internal_api", "version", "architecture")}
                for backend in threadpool_info()
            ],
            "training_threads": 1,
        },
        "model_settings": {model_id: model_settings(model) for model_id, model in models.items()},
        "test_draft_sha256": sha256(test_draft_bytes(test)).hexdigest(),
        "validation_metrics_at_threshold_0_5": validation_metrics,
        "artifact_sha256": artifact_checksums,
    }
    manifest = json.dumps(provenance, sort_keys=True, indent=2, allow_nan=False) + "\n"
    (artifacts_dir / "provenance.json").write_text(manifest, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=PROJECT / "source" / "german.data")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rebuild(args.source, args.output)
