"""Bearer-token protection of /query: a public deployment must not let strangers spend
the OpenRouter key. /health stays open for the host's health check."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from rag_demo.app import create_app
from rag_demo.generator import Generation

CORPUS = Path(__file__).resolve().parents[3] / "data/corpus/clef-handbook"
TOKEN = "test-token-0000-not-a-real-secret"
QUESTION = {"question": "How many vacation days do employees get?", "top_k": 5}


class CountingGenerator:
    """Stands in for the paid LLM; counts how often it was asked to answer."""

    mode = "llm"

    def __init__(self):
        self.calls = 0

    def generate(self, question, chunks):
        self.calls += 1
        return Generation("An answer.", False, [chunks[0].chunk_id], {"model": "fake"})

    def describe(self):
        return {"mode": "llm", "model": "fake"}


@pytest.fixture
def generator():
    return CountingGenerator()


@pytest.fixture
def client(generator):
    return TestClient(create_app(CORPUS, generator=generator, api_token=TOKEN))


@pytest.mark.parametrize("headers", [
    {},
    {"Authorization": "Bearer wrong-token"},
    {"Authorization": TOKEN},                       # no scheme
    {"Authorization": f"Basic {TOKEN}"},            # wrong scheme
    {"Authorization": f"Bearer {TOKEN}x"},          # prefix of the real token is not enough
    {"Authorization": "Bearer "},
], ids=["missing", "wrong", "no-scheme", "basic", "longer", "empty"])
def test_query_without_the_right_token_is_refused_before_any_llm_call(client, generator, headers):
    response = client.post("/query", json=QUESTION, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert TOKEN not in response.text
    assert generator.calls == 0


def test_query_with_the_right_token_is_answered(client, generator):
    response = client.post("/query", json=QUESTION, headers={"Authorization": f"Bearer {TOKEN}"})

    assert response.status_code == 200
    assert response.json()["answer"] == "An answer."
    assert generator.calls == 1


def test_bearer_scheme_is_case_insensitive(client):
    response = client.post("/query", json=QUESTION, headers={"Authorization": f"bearer {TOKEN}"})

    assert response.status_code == 200


def test_health_stays_open_and_says_auth_is_on_without_the_token(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["auth"] == "bearer token required for /query"
    assert TOKEN not in response.text


def test_without_a_token_configured_query_is_open_for_local_use(generator, monkeypatch):
    monkeypatch.delenv("RAG_API_TOKEN", raising=False)
    client = TestClient(create_app(CORPUS, generator=generator))

    assert client.post("/query", json=QUESTION).status_code == 200
    assert client.get("/health").json()["auth"] == "none"


def test_token_is_read_from_the_environment(generator, monkeypatch):
    monkeypatch.setenv("RAG_API_TOKEN", TOKEN)
    client = TestClient(create_app(CORPUS, generator=generator))

    assert client.post("/query", json=QUESTION).status_code == 401
    assert client.post("/query", json=QUESTION,
                       headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_token_fails_at_startup_instead_of_leaving_query_open(generator, monkeypatch,
                                                                      blank):
    monkeypatch.setenv("RAG_API_TOKEN", blank)

    with pytest.raises(RuntimeError, match="RAG_API_TOKEN is set but blank"):
        create_app(CORPUS, generator=generator)
