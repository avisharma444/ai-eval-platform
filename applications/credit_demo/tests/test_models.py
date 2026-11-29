import json
from hashlib import sha256

import numpy as np
import pytest
from credit_demo.app import MODEL_VERSIONS, router
from credit_demo.dataset import load_source, split_rows
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_dataset import DRAFT, PROJECT, SOURCE
from train import fit_models, rebuild

MODEL_IDS = ("logistic", "forest")
ARTIFACTS = PROJECT / "artifacts"
MODEL_DATA = PROJECT / "credit_demo" / "models"


@pytest.fixture(scope="module")
def fitted():
    train, validation, test = split_rows(load_source(SOURCE))
    return fit_models(train), train, validation, test


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as test_client:
        yield test_client


def test_both_models_fit_independent_preprocessors_on_training_rows(fitted):
    models, train, _, _ = fitted
    logistic, forest = (models[name].named_steps["encode"] for name in MODEL_IDS)
    assert logistic is not forest
    scaler = models["logistic"].named_steps["scale"]
    assert scaler.n_samples_seen_ == len(train)
    matrix = logistic.transform([row.features.model_dump() for row in train])
    np.testing.assert_allclose(scaler.mean_, matrix.mean(axis=0))
    columns = set()
    for row in train:
        for field, value in row.features.model_dump().items():
            columns.add(f"{field}={value}" if isinstance(value, str) else field)
    for preprocessor in (logistic, forest):
        assert set(preprocessor.get_feature_names_out()) == columns
    for tree in models["forest"].named_steps["classifier"].estimators_:
        assert tree.tree_.weighted_n_node_samples[0] == len(train)


def test_rebuild_reproduces_artifacts_and_provenance(tmp_path):
    rebuild(SOURCE, tmp_path)
    saved = json.loads((ARTIFACTS / "provenance.json").read_text())
    generated = json.loads((tmp_path / "artifacts" / "provenance.json").read_text())
    assert generated["test_draft_sha256"] == saved["test_draft_sha256"] == (
        sha256(DRAFT.read_bytes()).hexdigest()
    )
    train, validation, test = split_rows(load_source(SOURCE))
    for split_name, rows in (("train", train), ("validation", validation), ("test", test)):
        ids = [row.source_row for row in rows]
        ids_json = json.dumps(ids, separators=(",", ":")).encode()
        assert saved["splits"][split_name] == {
            "source_rows": ids,
            "source_rows_sha256": sha256(ids_json).hexdigest(),
            "positive_labels": sum(row.label for row in rows),
        }
    assert generated["splits"] == saved["splits"]
    for relative in (
        "artifacts/validation_scores.json",
        "credit_demo/models/logistic.json",
        "credit_demo/models/forest.json",
    ):
        assert sha256((PROJECT / relative).read_bytes()).hexdigest() == (
            saved["artifact_sha256"][relative]
        )
        if generated["environment"] == saved["environment"]:
            assert (tmp_path / relative).read_bytes() == (PROJECT / relative).read_bytes()
    if generated["environment"] == saved["environment"]:
        assert (tmp_path / "artifacts" / "provenance.json").read_bytes() == (
            ARTIFACTS / "provenance.json"
        ).read_bytes()


@pytest.mark.parametrize("model_id", MODEL_IDS)
def test_endpoints_and_validation_baselines_match_estimators(model_id, fitted, client):
    models, _, validation, test = fitted
    model = models[model_id]
    assert list(model.classes_) == [0, 1]
    rows = validation + test
    scores = model.predict_proba([row.features.model_dump() for row in rows])[:, 1]
    baseline = json.loads((ARTIFACTS / "validation_scores.json").read_text())[model_id]
    assert len(baseline) == 200
    np.testing.assert_allclose(baseline, scores[:200], atol=1e-11, rtol=0)
    model_hash = sha256((MODEL_DATA / f"{model_id}.json").read_bytes()).hexdigest()
    assert MODEL_VERSIONS[model_id] == f"sha256:{model_hash}"
    inputs = [{"features": row.features.model_dump()} for row in validation] + [
        json.loads(line)["input"] for line in DRAFT.read_text().splitlines()
    ]
    for payload, expected in zip(inputs, scores, strict=True):
        response = client.post(f"/predict/{model_id}", json=payload)
        assert response.status_code == 200, response.text
        assert response.json() == {
            "score": pytest.approx(expected, abs=1e-11, rel=0),
            "model_id": model_id,
            "model_version": MODEL_VERSIONS[model_id],
        }


@pytest.mark.parametrize("model_id", MODEL_IDS)
def test_valid_unseen_category_uses_the_estimator_unknown_category_rules(model_id, fitted, client):
    models, train, _, _ = fitted
    features = {**train[0].features.model_dump(), "purpose": "A47"}
    assert all(row.features.purpose != "A47" for row in train)
    expected = models[model_id].predict_proba([features])[0, 1]
    response = client.post(f"/predict/{model_id}", json={"features": features})
    assert response.status_code == 200
    assert response.json()["score"] == pytest.approx(expected, abs=1e-11, rel=0)


@pytest.mark.parametrize("model_id", MODEL_IDS)
def test_endpoints_refuse_sensitive_fields_labels_and_malformed_features(model_id, fitted, client):
    _, train, _, _ = fitted
    features = train[0].features.model_dump()
    unknown = {**features, "credit_history": "A99"}
    missing = {name: value for name, value in features.items() if name != "credit_amount"}
    for invalid in (
        {"features": {**features, "age": 45}},
        {"features": {**features, "personal_status_sex": "A95"}},
        {"features": {**features, "age_group": "30_plus"}},
        {"features": features, "metadata": {"age_group": "30_plus"}},
        {"features": features, "expected": {"label": 1}},
        {"features": {**features, "label": 1}},
        {"features": {**features, "credit_amount": True}},
        {"features": {**features, "credit_amount": "1000"}},
        {"features": {**features, "credit_amount": -1}},
        {"features": unknown},
        {"features": missing},
        features,
    ):
        assert client.post(f"/predict/{model_id}", json=invalid).status_code == 422
