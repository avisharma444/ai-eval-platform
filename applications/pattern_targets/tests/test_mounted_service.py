from pathlib import Path

from credit_demo.dataset import load_source
from fastapi.testclient import TestClient

from applications.pattern_targets.app import create_app

SOURCE = Path(__file__).resolve().parents[2] / "credit_demo/source/german.data"


def test_chat_and_predictions_share_one_service(monkeypatch):
    monkeypatch.setenv("CONVERSATION_API_TOKEN", "test-token")
    monkeypatch.setenv("OPENROUTER_API_KEY", "mock-key")
    monkeypatch.setenv("RENDER_GIT_COMMIT", "example-revision")
    with TestClient(create_app()) as client:
        health = client.get("/health").json()
        assert health["status"] == "ok"
        assert health["build"]["revision"] == "example-revision"
        assert health["conversation_auth"] and health["conversation_provider_configured"]
        assert health["conversation_prompt"]["version"] == "scope-faq-v1"
        assert client.post("/v1/chat/completions", json={}).status_code == 401

        features = load_source(SOURCE)[0].features.model_dump()
        for model in ("logistic", "forest"):
            response = client.post(f"/predict/{model}", json={"features": features})
            assert response.status_code == 200
            result = response.json()
            assert result["model_id"] == model
            assert result["model_version"] == health["classifier_models"][model]
            assert 0 <= result["score"] <= 1
        assert len(set(health["classifier_models"].values())) == 2
