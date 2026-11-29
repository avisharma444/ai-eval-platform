import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.persistence.database import Base, make_engine
from tests.api.test_api import AUTH, KEY, POLICY, published_version, start_run
from tests.fixtures.lookup_plugin import ANSWERS, WELL_BEHAVED, make_registry


@pytest.fixture
def client():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    transport = httpx.MockTransport(lambda _: httpx.Response(
        200, json={"build": {"revision": "target-12abc34"}}))
    app = create_app(engine=engine, registry=make_registry(), api_key=KEY,
                     policies={POLICY.name: POLICY}, http_transport=transport)
    with TestClient(app) as client:
        yield client
    engine.dispose()


@pytest.mark.parametrize(("setting", "expected"), [
    (None, "unknown"), ("  ", "unknown"), ("  evaluator-12abc34  ", "evaluator-12abc34"),
])
def test_health_exposes_only_the_configured_build_revision(client, monkeypatch, setting, expected):
    if setting is None:
        monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    else:
        monkeypatch.setenv("RENDER_GIT_COMMIT", setting)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["build"] == {"revision": expected}


def test_run_report_includes_both_build_revisions(client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "evaluator-12abc34")
    version_id = published_version(client)
    target = client.post("/applications", headers=AUTH, json={
        "name": "lookup-target", "plugin_id": "lookup", "connector_id": "lookup",
        "connector_config": {"answers": ANSWERS}, "check_ids": WELL_BEHAVED,
        "warmup_url": "https://bot.test/health",
    })
    assert target.status_code == 201, target.text
    started = start_run(client, version_id, target.json()["id"])
    assert started.status_code == 202, started.text

    report = client.get(f"/runs/{started.json()['id']}/report")

    assert report.status_code == 200
    manifest = report.json()["manifest"]
    assert manifest["evaluator_revision"] == "evaluator-12abc34"
    assert manifest["target_revision"] == "target-12abc34"
