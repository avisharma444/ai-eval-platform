import json
from hashlib import sha256

import numpy as np
import pytest
from credit_demo.app import MODEL_VERSIONS, router
from credit_demo.dataset import load_source, split_rows
from credit_demo.inference import ArtifactParser
from credit_demo.schemas import CreditFeatures
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_dataset import DRAFT, PROJECT, SOURCE
from train import fit_models, rebuild

MODEL_IDS = ("logistic", "forest")
ARTIFACTS = PROJECT / "artifacts"
MODEL_DATA = PROJECT / "credit_demo" / "models"
SCORE_TOLERANCE = 1e-11


@pytest.fixture(scope="module")
def fitted():
    train, validation, test = split_rows(load_source(SOURCE))
    return fit_models(train), train, validation, test


@pytest.fixture(scope="module")
def rebuilt(tmp_path_factory):
    output = tmp_path_factory.mktemp("credit-rebuild")
    rebuild(SOURCE, output)
    saved = json.loads((ARTIFACTS / "provenance.json").read_text())
    generated = json.loads((output / "artifacts" / "provenance.json").read_text())
    return output, saved, generated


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


def test_rebuild_reproduces_artifacts_and_provenance(rebuilt):
    output, saved, generated = rebuilt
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
        for root, provenance in ((PROJECT, saved), (output, generated)):
            assert sha256((root / relative).read_bytes()).hexdigest() == (
                provenance["artifact_sha256"][relative]
            )
        if generated["environment"] == saved["environment"]:
            assert (output / relative).read_bytes() == (PROJECT / relative).read_bytes()
    if generated["environment"] == saved["environment"]:
        assert (output / "artifacts" / "provenance.json").read_bytes() == (
            ARTIFACTS / "provenance.json"
        ).read_bytes()


@pytest.mark.parametrize("model_id", MODEL_IDS)
def test_fresh_exports_and_validation_scores_match_local_estimators(model_id, fitted, rebuilt):
    models, train, validation, test = fitted
    output, _, _ = rebuilt
    model = models[model_id]
    assert list(model.classes_) == [0, 1]
    raw = (output / "credit_demo" / "models" / f"{model_id}.json").read_bytes()
    export = ArtifactParser.validate_json(raw)
    assert export.model_id == model_id

    assert all(row.features.purpose != "A47" for row in train)
    unseen = CreditFeatures.model_validate({**train[0].features.model_dump(), "purpose": "A47"})
    features = [row.features for row in validation + test] + [unseen]
    scores = model.predict_proba([row.model_dump() for row in features])[:, 1]
    np.testing.assert_allclose(
        [export.score(row) for row in features], scores, atol=SCORE_TOLERANCE, rtol=0,
    )
    baseline = json.loads((output / "artifacts" / "validation_scores.json").read_text())[model_id]
    assert len(baseline) == len(validation) == 200
    np.testing.assert_allclose(baseline, scores[:len(validation)], atol=SCORE_TOLERANCE, rtol=0)


@pytest.mark.parametrize("model_id", MODEL_IDS)
def test_bundled_endpoints_match_frozen_references(model_id, fitted, rebuilt, client):
    models, _, validation, test = fitted
    _, saved, generated = rebuilt
    raw = (MODEL_DATA / f"{model_id}.json").read_bytes()
    bundle = ArtifactParser.validate_json(raw)
    assert bundle.model_id == model_id
    model_hash = sha256(raw).hexdigest()
    assert MODEL_VERSIONS[model_id] == f"sha256:{model_hash}"

    baseline = json.loads((ARTIFACTS / "validation_scores.json").read_text())[model_id]
    assert len(baseline) == len(validation) == 200
    inputs = [{"features": row.features.model_dump()} for row in validation] + [
        json.loads(line)["input"] for line in DRAFT.read_text().splitlines()
    ]
    expected_scores = baseline + [bundle.score(row.features) for row in test]
    endpoint_scores = []
    for payload, expected in zip(inputs, expected_scores, strict=True):
        response = client.post(f"/predict/{model_id}", json=payload)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result == {
            "score": pytest.approx(expected, abs=SCORE_TOLERANCE, rel=0),
            "model_id": model_id,
            "model_version": MODEL_VERSIONS[model_id],
        }
        endpoint_scores.append(result["score"])

    if generated["environment"] == saved["environment"]:
        estimator_scores = models[model_id].predict_proba([
            row.features.model_dump() for row in validation + test
        ])[:, 1]
        np.testing.assert_allclose(endpoint_scores, estimator_scores, atol=SCORE_TOLERANCE, rtol=0)


@pytest.mark.parametrize("model_id", MODEL_IDS)
def test_bundled_endpoints_accept_unseen_category(model_id, fitted, rebuilt, client):
    models, train, _, _ = fitted
    _, saved, generated = rebuilt
    features = {**train[0].features.model_dump(), "purpose": "A47"}
    bundle = ArtifactParser.validate_json((MODEL_DATA / f"{model_id}.json").read_bytes())
    expected = bundle.score(CreditFeatures.model_validate(features))
    if generated["environment"] == saved["environment"]:
        estimator_score = models[model_id].predict_proba([features])[0, 1]
        assert expected == pytest.approx(estimator_score, abs=SCORE_TOLERANCE, rel=0)
    response = client.post(f"/predict/{model_id}", json={"features": features})
    assert response.status_code == 200
    assert response.json()["score"] == pytest.approx(expected, abs=SCORE_TOLERANCE, rel=0)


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
