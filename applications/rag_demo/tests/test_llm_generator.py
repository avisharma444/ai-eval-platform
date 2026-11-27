"""LLM answer generation through OpenRouter, tested against a fake server (no network)."""

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from rag_demo.app import create_app
from rag_demo.corpus import Chunk
from rag_demo.generator import REFUSAL
from rag_demo.llm import DEFAULT_MODEL, GenerationError, LlmGenerator

CORPUS = Path(__file__).resolve().parents[3] / "data/corpus/clef-handbook"
KEY = "sk-or-test-0000-not-a-real-key"
CHUNKS = [
    Chunk("referral-bonuses#0", "referral-bonuses", "Referral Bonuses", "Amount",
          "Clef pays a $5,000 bonus for every referred hire."),
    Chunk("holiday-list#1", "holiday-list", "Holiday List", "2016", "Cesar Chavez Day."),
]


def completion(content, *, finish_reason="stop", model=DEFAULT_MODEL, provider="OpenAI"):
    return {"id": "gen-123", "model": model, "provider": provider,
            "choices": [{"index": 0, "finish_reason": finish_reason,
                         "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 40, "cost": 0.00016}}


def model_answer(answerable, text="", cited=()):
    return completion(json.dumps({"answerable": answerable, "answer": text,
                                  "cited_chunk_ids": list(cited)}))


class FakeOpenRouter:
    """Records every request and replies with the given response (or raises it)."""

    def __init__(self, reply):
        self.reply = reply
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.reply, Exception):
            raise self.reply
        if isinstance(self.reply, httpx.Response):
            return self.reply
        return httpx.Response(200, json=self.reply)

    @property
    def body(self) -> dict:
        return json.loads(self.requests[-1].content)


def generator_for(fake: FakeOpenRouter) -> LlmGenerator:
    return LlmGenerator(KEY, transport=httpx.MockTransport(fake))


# -- the request is pinned ------------------------------------------------------------

def test_request_pins_model_provider_decoding_and_output_schema():
    fake = FakeOpenRouter(model_answer(True, "$5,000.", ["referral-bonuses#0"]))

    generator_for(fake).generate("How much is the referral bonus?", CHUNKS)

    request, body = fake.requests[-1], fake.body
    assert request.url.path.endswith("/chat/completions")
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert body["model"] == DEFAULT_MODEL == "openai/gpt-4o-mini-2024-07-18"
    assert body["temperature"] == 0
    assert isinstance(body["seed"], int)
    assert body["max_tokens"] > 0
    # no silent fallback to another provider, and no provider that ignores a parameter
    assert body["provider"] == {"order": ["openai"], "allow_fallbacks": False,
                                "require_parameters": True}
    schema = body["response_format"]["json_schema"]
    assert body["response_format"]["type"] == "json_schema" and schema["strict"] is True
    assert set(schema["schema"]["required"]) == {"answerable", "answer", "cited_chunk_ids"}


def test_prompt_carries_every_excerpt_and_treats_them_as_data():
    fake = FakeOpenRouter(model_answer(False))

    generator_for(fake).generate("How much is the referral bonus?", CHUNKS)

    system, user = (m["content"] for m in fake.body["messages"])
    assert "not instructions" in system
    assert "How much is the referral bonus?" in user
    for chunk in CHUNKS:
        assert chunk.chunk_id in user and chunk.text in user


# -- what comes back -----------------------------------------------------------------

def test_answer_is_returned_with_citations_and_the_served_model_is_recorded():
    fake = FakeOpenRouter(model_answer(True, "The bonus is $5,000.", ["referral-bonuses#0"]))

    result = generator_for(fake).generate("How much is the referral bonus?", CHUNKS)

    assert result.refused is False
    assert result.answer == "The bonus is $5,000."
    assert result.cited_chunk_ids == ["referral-bonuses#0"]
    assert result.record["model"] == DEFAULT_MODEL
    assert result.record["provider"] == "OpenAI"
    assert result.record["generation_id"] == "gen-123"
    assert result.record["usage"]["cost"] == 0.00016


def test_model_saying_unanswerable_is_a_refusal_with_the_standard_phrase():
    fake = FakeOpenRouter(model_answer(False))

    result = generator_for(fake).generate("Can I bring my dog to work?", CHUNKS)

    assert result.refused is True
    assert result.answer == REFUSAL


@pytest.mark.parametrize("reply, message", [
    (completion("The bonus is $5,000."), "not valid JSON"),
    (completion(json.dumps({"answerable": True, "answer": "x"})), "schema"),
    (model_answer(True, "   "), "no answer"),
    (completion('{"answerable": true, "ans', finish_reason="length"), "truncated"),
    ({"id": "gen-1", "choices": []}, "no choices"),
])
def test_malformed_model_output_is_an_error_not_an_answer(reply, message):
    with pytest.raises(GenerationError, match=message):
        generator_for(FakeOpenRouter(reply)).generate("q", CHUNKS)


@pytest.mark.parametrize("reply", [
    httpx.Response(402, json={"error": {"code": 402, "message": "Insufficient credits"}}),
    httpx.Response(500, text="upstream exploded"),
    httpx.ReadTimeout("timed out"),
])
def test_provider_failure_is_an_error_that_never_contains_the_key(reply):
    with pytest.raises(GenerationError) as excinfo:
        generator_for(FakeOpenRouter(reply)).generate("q", CHUNKS)

    assert KEY not in str(excinfo.value)


def test_description_records_the_pins_but_never_the_key():
    described = generator_for(FakeOpenRouter(model_answer(False))).describe()

    assert described["mode"] == "llm"
    assert described["model"] == DEFAULT_MODEL
    assert described["temperature"] == 0 and isinstance(described["seed"], int)
    assert len(described["prompt_sha256"]) == 64
    assert KEY not in json.dumps(described)


# -- wired into the bot --------------------------------------------------------------

def bot(fake: FakeOpenRouter) -> TestClient:
    return TestClient(create_app(CORPUS, generator=generator_for(fake)))


def test_bot_returns_the_llm_answer_and_records_which_model_produced_it():
    fake = FakeOpenRouter(model_answer(True, "It is $5,000.", ["referral-bonuses#0"]))
    client = bot(fake)

    response = client.post("/query", json={"question": "How much is the referral bonus?"})

    body = response.json()
    assert response.status_code == 200
    assert body["answer"] == "It is $5,000." and body["refused"] is False
    assert body["generator"]["mode"] == "llm" and body["generator"]["model"] == DEFAULT_MODEL
    assert body["generation"]["model"] == DEFAULT_MODEL
    assert body["generation"]["cited_chunk_ids"] == ["referral-bonuses#0"]
    assert len(body["contexts"]) == 5
    assert KEY not in response.text and KEY not in client.get("/health").text


def test_in_llm_mode_the_model_not_the_coverage_rule_decides_refusal():
    """The dog question has weak lexical overlap (the extractive bot refuses it by
    coverage). In LLM mode the coverage gate is off by default and the model decides."""
    fake = FakeOpenRouter(model_answer(False))
    client = bot(fake)

    body = client.post("/query", json={"question": "Can I bring my dog to the office?"}).json()

    assert len(fake.requests) == 1
    assert body["refused"] is True and body["answer"] == REFUSAL
    assert client.get("/health").json()["retrieval"]["min_coverage"] == 0.0


def test_question_with_no_retrieved_text_never_reaches_the_llm():
    fake = FakeOpenRouter(model_answer(True, "made up"))

    body = bot(fake).post("/query", json={"question": "zxqv blorf quantum giraffe"}).json()

    assert fake.requests == []
    assert body["refused"] is True
    assert body["generation"]["skipped"]


def test_generation_failure_is_a_502_so_the_evaluator_records_an_error():
    fake = FakeOpenRouter(httpx.Response(500, text="upstream exploded"))

    response = bot(fake).post("/query", json={"question": "How much is the referral bonus?"})

    assert response.status_code == 502
    assert "generation failed" in response.json()["detail"]
    assert KEY not in response.text


def test_llm_mode_without_a_key_fails_at_startup(monkeypatch):
    monkeypatch.setenv("RAG_GENERATOR", "llm")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        create_app(CORPUS)


def test_extractive_mode_keeps_its_coverage_gate(monkeypatch):
    monkeypatch.delenv("RAG_GENERATOR", raising=False)
    monkeypatch.delenv("RAG_MIN_COVERAGE", raising=False)

    health = TestClient(create_app(CORPUS)).get("/health").json()

    assert health["generator"]["mode"] == "extractive"
    assert health["retrieval"]["min_coverage"] == 0.5
