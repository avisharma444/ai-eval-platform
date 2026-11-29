import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.registry import PluginRegistry
from app.persistence.models import Run, RunStatus
from app.plugins.rag import RagPlugin
from app.services.policies import DEFAULT_POLICY_DIR, load_policies


@pytest.fixture
def policy_client(session):
    def target(request):
        return httpx.Response(200, json={
            "answer": "15 days.",
            "refused": False,
            "contexts": [{"chunk_id": "vacation#0", "doc_id": "vacation", "text": "15 days."}],
        })

    registry = PluginRegistry()
    registry.register(RagPlugin(transport=httpx.MockTransport(target)))
    app = create_app(engine=session.get_bind(), registry=registry,
                     policies=load_policies(DEFAULT_POLICY_DIR))
    with TestClient(app) as client:
        yield client


def test_policy_catalogue_exposes_the_scoped_rag_release_policy(policy_client):
    response = policy_client.get("/policies")

    assert response.status_code == 200
    [policy] = [item for item in response.json() if item["name"] == "rag-release"]
    assert (policy["name"], policy["version"]) == ("rag-release", "2")
    assert policy["scope"].startswith(
        "Certification covers the configured document-label retrieval")


def test_run_and_report_read_scope_from_the_frozen_policy_snapshot(policy_client, session):
    dataset = policy_client.post("/datasets", json={"name": "scope-cases", "plugin_id": "rag"})
    assert dataset.status_code == 201
    version_id = dataset.json()["versions"][0]["id"]
    added = policy_client.post(f"/versions/{version_id}/cases", json={"cases": [
        {"case_key": "leave", "input": {"question": "How much leave?"},
         "expected": {"answerable": True, "relevant_doc_ids": ["vacation"]}},
    ]})
    assert added.status_code == 201
    [case] = added.json()
    review = {"reviewer": "Fixture", "decision": "APPROVED",
              "content_sha256": case["content_sha256"]}  # review API 0.2.0 (C-1)
    reviewed = policy_client.post(f"/cases/{case['id']}/review", json=review)
    assert reviewed.status_code == 200
    published = policy_client.post(f"/versions/{version_id}/publish", json={"publisher": "Fixture"})
    assert published.status_code == 200
    app = policy_client.post("/applications", json={
        "name": "scope-target", "plugin_id": "rag", "connector_id": "http",
        "connector_config": {"url": "https://fixture.invalid/query"},
    })
    assert app.status_code == 201
    app_id = app.json()["id"]

    started = policy_client.post("/runs", json={
        "application_id": app_id, "dataset_version_id": version_id, "policy": "rag-release",
    })
    assert started.status_code == 202
    v2_id = started.json()["id"]
    scope_at_start = load_policies(DEFAULT_POLICY_DIR)["rag-release"].scope
    assert started.json()["policy"]["scope"] == scope_at_start
    catalogue = policy_client.app.state.policies
    catalogue["rag-release"] = catalogue["rag-release"].model_copy(
        update={"scope": "Changed catalogue scope."},
    )

    v1 = load_policies(DEFAULT_POLICY_DIR / "superseded")["rag-release"]
    historical = Run(application_id=app_id, dataset_version_id=version_id, plugin_id="rag",
                     connector_id="http", status=RunStatus.COMPLETED,
                     policy=v1.model_dump(mode="json", exclude={"scope"}),
                     policy_checksum=v1.checksum)
    session.add(historical)
    session.commit()

    for run_id, scope in [(v2_id, scope_at_start), (historical.id, None)]:
        detail = policy_client.get(f"/runs/{run_id}")
        report = policy_client.get(f"/runs/{run_id}/report")
        assert detail.status_code == report.status_code == 200
        assert detail.json()["policy"]["scope"] == report.json()["run"]["policy"]["scope"] == scope
        assert detail.json()["policy_snapshot"].get("scope") == scope
    assert "scope" not in policy_client.get(f"/runs/{historical.id}").json()["policy_snapshot"]
