"""HTTP connector for any RAG endpoint that follows the documented response contract."""

import json

import httpx
import pytest
from pydantic import ValidationError

from app.core.contracts import TestCase
from app.core.enums import Aggregation, CheckScope
from app.plugins import build_registry
from app.plugins.rag.connector import AUTH_ENV_PREFIX, HttpRagConnector

CASE = TestCase(id="q01", input={"question": "How many vacation days?"})
VALID = {
    "answer": "15 days.",
    "refused": False,
    "contexts": [{"chunk_id": "v#0", "doc_id": "vacation", "title": "Vacation", "text": "...",
                  "score": 3.2}],
    "generator": {"mode": "extractive", "model": None},
}


def connector(handler):
    return HttpRagConnector(transport=httpx.MockTransport(handler))


async def test_connector_posts_question_and_top_k_and_keeps_the_raw_response():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=VALID)

    output = await connector(handler).execute(CASE, {"url": "http://bot/query", "top_k": 3})

    assert seen == {"url": "http://bot/query",
                    "body": {"question": "How many vacation days?", "top_k": 3}}
    assert output.payload == VALID  # raw, including fields the plugin does not model


async def test_connector_rejects_a_response_without_contexts():
    with pytest.raises(ValidationError):
        await connector(lambda r: httpx.Response(200, json={"answer": "x"})).execute(
            CASE, {"url": "http://bot/query"})


@pytest.mark.parametrize("answer", ["", " \t\n", "\u00a0"])
@pytest.mark.parametrize("flag", [
    {}, {"refused": None}, {"refused": False}, {"refused": "true"}, {"refused": 1},
])
async def test_blank_non_refusal_is_a_validation_error(answer, flag):
    raw = {**VALID, **flag, "answer": answer}
    if not flag:
        del raw["refused"]

    with pytest.raises(ValidationError, match="non-refusal must contain a non-blank answer"):
        await connector(lambda r: httpx.Response(200, json=raw)).execute(CASE, {"url": URL})


async def test_an_explicit_refusal_can_have_an_empty_answer():
    raw = {**VALID, "refused": True, "answer": ""}

    output = await connector(lambda r: httpx.Response(200, json=raw)).execute(CASE, {"url": URL})

    assert output.payload == raw


async def test_conflicting_text_under_one_chunk_id_is_a_validation_error():
    chunk = VALID["contexts"][0]
    raw = {**VALID, "contexts": [chunk, {**chunk, "text": "untrusted target text"}]}

    reason = "rank 2 repeats a chunk_id with different text"
    with pytest.raises(ValidationError, match=reason) as exc:
        await connector(lambda r: httpx.Response(200, json=raw)).execute(CASE, {"url": URL})
    assert "untrusted target text" not in str(exc.value)


async def test_exact_duplicate_chunks_are_preserved_in_the_observation():
    raw = {**VALID, "contexts": VALID["contexts"] * 2}

    output = await connector(lambda r: httpx.Response(200, json=raw)).execute(CASE, {"url": URL})

    assert output.payload == raw


async def test_connector_raises_on_http_errors():
    with pytest.raises(httpx.HTTPStatusError):
        await connector(lambda r: httpx.Response(500)).execute(CASE, {"url": "http://bot/query"})


async def test_connector_requires_a_url():
    with pytest.raises(ValueError, match="url"):
        await connector(lambda r: httpx.Response(200, json=VALID)).execute(CASE, {})


def test_rag_plugin_lists_six_versioned_case_checks_in_order():
    [rag] = [p for p in build_registry().describe() if p["id"] == "rag"]

    assert rag["version"] == "1.1.0"
    assert [(c["id"], c["version"]) for c in rag["connectors"]] == [("http", "1.1.0")]
    checks = {c["id"]: c for c in rag["checks"]}
    assert list(checks) == [
        "context_precision_at_k", "context_recall", "mrr", "refusal_correctness",
        "refusal_on_answerable", "refusal_on_unanswerable",
    ]
    assert [c["version"] for c in checks.values()] == ["1.1.0"] + ["1.0.0"] * 5
    assert all(c["scope"] == CheckScope.CASE for c in checks.values())
    assert all(checks[name]["aggregation"] == Aggregation.PASS_RATE for name in
               ("refusal_correctness", "refusal_on_answerable", "refusal_on_unanswerable"))
    assert checks["context_recall"]["aggregation"] == Aggregation.MEAN_SCORE


# -- bearer-token auth: the run config names a variable, never holds the secret -------

URL = "https://bot.example.test/query"
TOKEN = "target-token-0000-not-a-real-secret"
ENV = f"{AUTH_ENV_PREFIX}DEMO_BOT"
ALLOWED = "https://bot.example.test/"


@pytest.fixture
def token_env(monkeypatch):
    """The token, and the URL prefix it may be sent to."""
    monkeypatch.setenv(ENV, TOKEN)
    monkeypatch.setenv(f"{ENV}_URL", ALLOWED)


class Target:
    def __init__(self, status=200):
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, request):
        self.requests.append(request)
        return httpx.Response(self.status, json=VALID if self.status == 200 else {"detail": "no"})


async def test_token_named_by_the_config_is_sent_as_a_bearer_header(token_env):
    target = Target()

    output = await connector(target).execute(CASE, {"url": URL, "auth_token_env": ENV})

    assert target.requests[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in repr(output.model_dump())


async def test_no_auth_header_unless_the_config_asks_for_one(token_env):
    target = Target()

    await connector(target).execute(CASE, {"url": URL})

    assert "authorization" not in target.requests[0].headers


async def test_missing_token_variable_raises_naming_the_variable_before_any_call(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.setenv(f"{ENV}_URL", ALLOWED)
    target = Target()

    with pytest.raises(ValueError, match=ENV):
        await connector(target).execute(CASE, {"url": URL, "auth_token_env": ENV})
    assert target.requests == []


@pytest.mark.parametrize("name", ["DATABASE_URL", "OPENROUTER_API_KEY", "eval_target_x",
                                  AUTH_ENV_PREFIX, f"{AUTH_ENV_PREFIX}A-B"])
async def test_only_variables_reserved_for_target_tokens_can_be_sent(monkeypatch, name):
    """A run config names the variable, so without this rule anyone who can start a run
    could send any server secret (the database URL, the LLM key) to a URL they choose."""
    monkeypatch.setenv(name, "server-secret")
    target = Target()

    with pytest.raises(ValueError, match=AUTH_ENV_PREFIX) as excinfo:
        await connector(target).execute(CASE, {"url": URL, "auth_token_env": name})
    assert "server-secret" not in str(excinfo.value)
    assert target.requests == []


async def test_a_rejected_token_is_an_error_that_does_not_contain_it(token_env):

    with pytest.raises(httpx.HTTPStatusError) as excinfo:
        await connector(Target(status=401)).execute(CASE, {"url": URL, "auth_token_env": ENV})
    assert "401" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)


@pytest.mark.parametrize("raw", ['{"answer": "x", "contexts": [{"chunk_id": "a", "doc_id": "d", '
                                 '"text": "t", "score": NaN}]}',
                                 '{"answer": "x", "contexts": [], "latency": Infinity}',
                                 # a valid JSON literal that overflows to inf (review, W-7 pass):
                                 # PostgreSQL JSONB rejects it, failing the whole run's storage
                                 '{"answer": "x", "contexts": [], "latency": 1e999}'])
async def test_non_finite_numbers_in_a_response_are_an_error_for_that_case(raw):
    """S8: NaN/Infinity are not JSON; stored they would be lost or rejected later."""
    def handler(request):
        return httpx.Response(200, content=raw, headers={"content-type": "application/json"})

    with pytest.raises(ValueError, match="non-finite"):
        await connector(handler).execute(CASE, {"url": URL})


async def test_an_invalid_auth_variable_name_is_not_echoed(monkeypatch):
    with pytest.raises(ValueError) as excinfo:
        await connector(Target()).execute(CASE, {"url": URL, "auth_token_env": "sk-live-123"})
    assert "sk-live-123" not in str(excinfo.value)


# -- a token goes only to the URL it was issued for (review S3) -----------------------


async def test_a_token_without_an_allowed_url_is_never_sent(monkeypatch):
    monkeypatch.setenv(ENV, TOKEN)
    monkeypatch.delenv(f"{ENV}_URL", raising=False)
    target = Target()

    with pytest.raises(ValueError, match=f"{ENV}_URL"):
        await connector(target).execute(CASE, {"url": URL, "auth_token_env": ENV})
    assert target.requests == []


@pytest.mark.parametrize("url", [
    "https://evil.test/query",
    "https://bot.example.test.evil.test/query",   # the allowed host as a prefix of another
    "http://bot.example.test/query",              # downgraded scheme
    "https://bot.example.test:8443/query",        # another port
    "https://user@bot.example.test/query",        # credentials smuggled into the URL
], ids=["other-host", "host-suffix", "http", "port", "userinfo"])
async def test_a_token_is_not_sent_outside_its_allowed_url(token_env, url):
    target = Target()

    with pytest.raises(ValueError, match="not sent"):
        await connector(target).execute(CASE, {"url": url, "auth_token_env": ENV})
    assert target.requests == []


async def test_the_allowed_url_can_restrict_the_path(monkeypatch):
    monkeypatch.setenv(ENV, TOKEN)
    monkeypatch.setenv(f"{ENV}_URL", "https://bot.example.test/v1/")
    target = Target()

    with pytest.raises(ValueError, match="not sent"):
        await connector(target).execute(CASE, {"url": "https://bot.example.test/v2/query",
                                              "auth_token_env": ENV})
    await connector(target).execute(CASE, {"url": "https://bot.example.test/v1/query",
                                          "auth_token_env": ENV})
    assert len(target.requests) == 1


async def test_the_allowed_url_variable_cannot_itself_be_used_as_a_token(token_env):
    with pytest.raises(ValueError, match="_URL"):
        await connector(Target()).execute(CASE, {"url": URL, "auth_token_env": f"{ENV}_URL"})
