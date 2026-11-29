"""R-02 end to end: a second, opposite-shaped application pattern (a classifier, with
run-level metrics and numeric payloads) is evaluated and certified through the same API,
storage and CLI as the RAG bot. Its plugin is the only new code; nothing under
`app/core` knows it exists (ADR 0004)."""

import json

import pytest
from fastapi.testclient import TestClient

from app import cli
from app.api.main import create_app
from app.core.certification import CertificationPolicy, Gate
from app.core.registry import PluginRegistry
from app.persistence.database import Base, make_engine
from app.plugins import build_registry
from app.plugins.classifier import ClassifierPlugin
from app.services.policies import DEFAULT_POLICY_DIR, load_policies
from tests.fixtures import classifier_target as target

KEY = "operator-key-0000-not-a-real-secret"
AUTH = {"Authorization": f"Bearer {KEY}"}
RELEASE = CertificationPolicy(name="classifier-release", version="1", gates=[
    Gate(metric="auc", min=0.7), Gate(metric="accuracy", min=0.6)])
FAIR_RELEASE = CertificationPolicy(name="classifier-fair-release", version="1", gates=[
    Gate(metric="auc", min=0.7), Gate(metric="selection_rate_ratio", min=0.8)])


TOLERANT = CertificationPolicy(name="classifier-tolerant", version="1", max_error_rate=0.05,
                               gates=[Gate(metric="auc", min=0.7),
                                      Gate(metric="accuracy", min=0.6)])
FIRST_CASE = target.cases()[0]["input"]["features"]


def serve(monkeypatch, transport, *, policies=None):
    monkeypatch.setenv("EVAL_API_KEY", KEY)
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = PluginRegistry()
    registry.register(ClassifierPlugin(transport=transport))
    app = create_app(engine=engine, registry=registry, api_key=KEY,
                     policies=policies or {p.name: p for p in (RELEASE, FAIR_RELEASE, TOLERANT)})
    return engine, app


@pytest.fixture
def client(monkeypatch):
    engine, app = serve(monkeypatch, target.transport())
    with TestClient(app) as client:
        yield client
    engine.dispose()


@pytest.fixture
def flaky_client(monkeypatch):
    """The model endpoint answers 500 for the first case only."""
    engine, app = serve(monkeypatch, target.transport(fail_when=lambda f: f == FIRST_CASE))
    with TestClient(app) as client:
        yield client
    engine.dispose()


def publish(client, cases, name="applicants") -> None:
    dataset = client.post("/datasets", headers=AUTH,
                          json={"name": name, "plugin_id": "classifier"}).json()
    version_id = dataset["versions"][0]["id"]
    added = client.post(f"/versions/{version_id}/cases", headers=AUTH,
                        json={"cases": cases}).json()
    for case in added:
        client.post(f"/cases/{case['id']}/review", headers=AUTH,
                    json={"reviewer": "Reviewer", "decision": "APPROVED",
                          "content_sha256": case["content_sha256"]}).raise_for_status()
    assert client.post(f"/versions/{version_id}/publish", headers=AUTH,
                       json={"publisher": "Reviewer"}).status_code == 200


def register(client, check_config=None) -> None:
    response = client.post("/applications", headers=AUTH, json={
        "name": "credit-model", "plugin_id": "classifier", "connector_id": "http-prediction",
        "connector_config": {"url": target.URL}, "check_config": check_config or {}})
    assert response.status_code == 201, response.text


def ai_eval(client, policy, capsys) -> tuple[int, dict]:
    code = cli.main(["run", "--app", "credit-model", "--dataset", "applicants",
                     "--policy", policy, "--json"], client=client)
    return code, json.loads(capsys.readouterr().out)


def test_a_classifier_is_certified_through_the_same_api_and_cli(client, capsys):
    publish(client, target.cases())
    register(client)

    code, report = ai_eval(client, "classifier-release", capsys)

    assert code == 0, report["decision"]
    metrics = {m["metric_id"]: m for m in report["metrics"]}
    assert metrics["auc"]["scope"] == "RUN" and metrics["auc"]["interval"] is not None
    assert metrics["accuracy"]["scope"] == "CASE" and metrics["accuracy"]["n"] == 40
    assert "Wilson" in metrics["accuracy"]["interval"]["method"]
    # fairness was never declared, so it is not applicable rather than a score
    assert metrics["selection_rate_ratio"]["value"] is None
    assert "no sensitive attribute" in " ".join(metrics["selection_rate_ratio"]["notes"])
    assert {"latency_p50_ms", "latency_p95_ms"} <= set(metrics)


def test_gating_fairness_that_was_never_declared_fails_for_lack_of_evidence(client, capsys):
    publish(client, target.cases())
    register(client)

    code, report = ai_eval(client, "classifier-fair-release", capsys)

    assert code == 1
    assert any("selection_rate_ratio: insufficient evidence" in r
               for r in report["decision"]["reasons"])


def test_a_declared_attribute_turns_fairness_on_and_a_skewed_model_fails_it(client, capsys):
    publish(client, target.cases(skew=1.5))
    register(client, {"selection_rate_ratio": {"sensitive_attribute": "group"}})

    code, report = ai_eval(client, "classifier-fair-release", capsys)

    assert code == 1
    ratio = next(g for g in report["decision"]["gates"] if g["metric"] == "selection_rate_ratio")
    assert ratio["status"] == "FAIL" and ratio["observed"] < 0.8


def test_a_declared_attribute_on_balanced_data_passes_but_on_the_bound_is_borderline(
        client, capsys):
    """Group a is selected 10 of 20 times, group b 8 of 20: a ratio of exactly 0.8. It meets
    the 0.8 gate, but with no interval a value on its bound is borderline."""
    publish(client, target.cases())
    register(client, {"selection_rate_ratio": {"sensitive_attribute": "group"}})

    code, report = ai_eval(client, "classifier-fair-release", capsys)

    assert code == 0
    ratio = next(g for g in report["decision"]["gates"] if g["metric"] == "selection_rate_ratio")
    assert ratio["status"] == "PASS" and ratio["observed"] == pytest.approx(0.8)
    assert ratio["borderline"] is True


def test_one_failed_call_fails_the_run_checks_whatever_the_error_tolerance(flaky_client, capsys):
    """A run-level metric over the remaining cases would hide the failure, so AUC is ERROR.
    The policy's 5% tolerance then lets accuracy pass (1 error in 40) but not AUC: a run-level
    ERROR is the whole metric. Documented in the plugin and ADR 0004."""
    publish(flaky_client, target.cases())
    register(flaky_client)

    code, report = ai_eval(flaky_client, "classifier-tolerant", capsys)

    assert code == 1
    gates = {g["metric"]: g for g in report["decision"]["gates"]}
    assert gates["accuracy"]["status"] == "PASS"  # 2.5% errors, within the 5% allowed
    assert gates["auc"]["status"] == "FAIL"
    assert "errored" in gates["auc"]["reason"]


def test_the_service_registry_offers_the_classifier_once():
    assert [p["id"] for p in build_registry().describe()].count("classifier") == 1


def test_the_classifier_release_policy_keeps_the_frozen_bounds():
    policy = load_policies(DEFAULT_POLICY_DIR)["classifier-release"]

    assert policy.version == "1" and policy.max_error_rate == 0.0
    assert {g.metric: (g.min, g.max) for g in policy.gates} == {
        "auc": (0.65, None), "f1": (0.72, None), "accuracy_bootstrap": (0.64, None),
        "brier_score": (None, 0.24), "selection_rate_ratio": (0.70, None),
        "equal_opportunity_gap": (None, 0.20), "psi": (None, 0.25),
    }


@pytest.mark.parametrize(("reference_scores", "psi_status", "exit_code"), [
    ([0.2, 0.8], "PASS", 0), ([0.55, 0.65], "FAIL", 1),
    (None, "INSUFFICIENT_EVIDENCE", 1), (["0.2"], "FAIL", 1),
])
def test_the_same_release_policy_uses_each_application_configured_psi_baseline(
        monkeypatch, capsys, reference_scores, psi_status, exit_code):
    policy = load_policies(DEFAULT_POLICY_DIR)["classifier-release"]
    cases = [
        {"case_key": f"{group}-{label}", "input": {"features": {"probability": probability}},
         "expected": {"label": label}, "metadata": {"age_group": group}}
        for group in ("under_30", "30_plus")
        for label, probability in ((0, 0.2), (1, 0.8))
    ]
    engine, app = serve(monkeypatch, target.transport(lambda f: f["probability"]),
                        policies={policy.name: policy})
    fairness_config = {"sensitive_attribute": "age_group"}
    config = {"selection_rate_ratio": fairness_config, "equal_opportunity_gap": fairness_config}
    if reference_scores is not None:
        config["psi"] = {"reference_scores": reference_scores}
    try:
        with TestClient(app) as client:
            publish(client, cases)
            register(client, config)
            code, report = ai_eval(client, policy.name, capsys)
    finally:
        engine.dispose()

    assert code == exit_code
    gates = {gate["metric"]: gate for gate in report["decision"]["gates"]}
    assert gates["psi"]["status"] == psi_status
    assert {gate["status"] for metric, gate in gates.items() if metric != "psi"} == {"PASS"}
    metrics = {metric["metric_id"]: metric for metric in report["metrics"]}
    if reference_scores is None:
        assert "insufficient evidence" in gates["psi"]["reason"]
    elif reference_scores == ["0.2"]:
        assert "errored" in gates["psi"]["reason"]
        assert "reference_scores" in " ".join(metrics["psi"]["notes"])
        failure = next(f for f in report["failures"] if f["check_id"] == "psi")
        assert failure["verdict"] == "ERROR"
        assert failure["observation_ref"] == "observations:*"
    elif exit_code == 0:
        assert gates["psi"]["observed"] == pytest.approx(0)
    else:
        assert gates["psi"]["observed"] > 0.25
