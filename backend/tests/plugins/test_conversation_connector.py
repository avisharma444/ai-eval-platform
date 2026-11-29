import asyncio
import json
from collections.abc import Iterable

import httpx
import pytest

from app.core.contracts import TestCase
from app.plugins.conversation.connector import OpenAIChatConnector

URL = "https://assistant.test/v1/chat/completions"
CONFIG = {"url": URL, "model": "fixture-model", "simulator_seed": 42}
CASE = TestCase(
    id="fixture-01",
    input={"turns": [{"variants": ["café", "coffee"]}, {"variants": ["tea", "chai"]}]},
    expected={"private-label": "never send"},
    metadata={"private-meta": "never send"},
)


def frame(
    delta: dict | None = None, *, finish: str | None = None, model: str | None = None
) -> bytes:
    body = {"choices": [{"index": 0, "delta": delta or {}, "finish_reason": finish}]}
    if model:
        body["model"] = model
    return f"data: {json.dumps(body, ensure_ascii=False)}\r\n\r\n".encode()


class Wire(httpx.AsyncByteStream):
    """Yields real transport chunks asynchronously, with optional per-chunk clock ticks."""

    def __init__(self, chunks: Iterable[bytes | Exception], tick=lambda: None):
        self.chunks = chunks
        self.tick = tick
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            self.tick()
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk

    async def aclose(self):
        self.closed = True


def sse(wire: Wire) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/event-stream; charset=utf-8"},
                          stream=wire)


async def test_streams_use_seeded_variants_real_history_and_time_first_visible_delta(monkeypatch):
    clock = 0.0

    def tick():
        nonlocal clock
        clock += 0.012

    monkeypatch.setattr("app.plugins.conversation.connector.perf_counter", lambda: clock)
    visible = frame({"content": "café"}, model="resolved-v1")
    cut = visible.index("é".encode()) + 1
    streams = [
        Wire([
            b": keepalive\r\n\r\n",
            frame({"role": "assistant"}, model="resolved-v1"),
            b'data: {"choices":[],"usage":{"total_tokens":9}}\r\n\r\n',
            frame({"content": "  "}), visible[:cut], visible[cut:],
            frame({"content": " card"}), frame(finish="stop"), b"data: [DONE]\r\n\r\n",
        ], tick),
        Wire([
            frame({"role": "assistant"}), frame({"refusal": "I can only"}),
            frame({"refusal": " help with cards"}), frame(finish="stop"),
            b"data: [DONE]\r\n\r\n",
        ], tick),
        Wire([frame({"content": "Enough"}), frame(finish="stop"), b"data: [DONE]\n\n"], tick),
    ]
    requests = []

    def target(request):
        assert str(request.url) == URL
        assert request.method == "POST"
        requests.append(json.loads(request.content))
        return sse(streams[len(requests) - 1])

    extended = CASE.model_copy(update={
        "input": {"turns": [*CASE.input["turns"], {"variants": ["One last question"]}]},
    })
    connector = OpenAIChatConnector(transport=httpx.MockTransport(target))
    output = await connector.execute(extended, CONFIG)
    first, second, third = output.payload["turns"]
    assert first == {
        "user": first["user"],
        "assistant": "  café card",
        "refusal": None,
        "ttft_ms": pytest.approx(72),
        "model": "resolved-v1",
    }
    assert second == {
        "user": second["user"],
        "assistant": "",
        "refusal": "I can only help with cards",
        "ttft_ms": pytest.approx(24),
        "model": None,
    }
    assert third["ttft_ms"] == pytest.approx(12)
    assert clock * 1000 > sum(t["ttft_ms"] for t in [first, second, third])
    assert first["user"] in CASE.input["turns"][0]["variants"]
    assert second["user"] in CASE.input["turns"][1]["variants"]
    for request in requests:
        assert request == {"model": "fixture-model", "messages": request["messages"],
                           "stream": True}
    assert requests[0]["messages"] == [{"role": "user", "content": first["user"]}]
    assert requests[1]["messages"] == [
        *requests[0]["messages"],
        {"role": "assistant", "content": "  café card"},
        {"role": "user", "content": second["user"]},
    ]
    assert requests[2]["messages"] == [
        *requests[1]["messages"],
        {"role": "assistant", "content": second["refusal"]},
        {"role": "user", "content": third["user"]},
    ]
    assert all(stream.closed for stream in streams)


_DONE = b"data: [DONE]\n\n"


@pytest.mark.parametrize(("chunks", "reason"), [
    ([b"data: {bad}\n\n"], "invalid JSON"),
    ([b'data: {"choices":[{"delta":{"content":[1]}}]}\n\n'], "invalid chat chunk"),
    ([b'data: {"choices":[{"delta":{"content":"\xff"}}]}\n\n'], "UTF-8"),
    ([frame({"content": "partial"}), frame(finish="stop")], r"missing \[DONE\]"),
    ([frame({"content": "partial"}), _DONE], "missing finish reason"),
    ([frame({"content": "partial"}), frame(finish="stop"), b"data: [DONE]\n"],
     "incomplete SSE event"),
    ([frame({"content": "partial"}), frame(finish="stop"), frame({"content": "late"}), _DONE],
     "after the finish reason"),
    ([frame({"content": "partial"}), frame(finish="error"), _DONE], "reported a stream error"),
    ([frame({"content": "partial"}),
      b'data: {"choices":[],"error":{"message":"private upstream text"}}\n\n',
      frame(finish="stop"), _DONE], "reported a stream error"),
    ([frame({"content": " \t"}), frame(finish="stop"), _DONE], "no visible text"),
    ([frame({"content": "partial"}), httpx.ReadError("private upstream text")], "ReadError"),
])
async def test_failed_stream_closes_and_never_yields_a_partial_conversation(chunks, reason):
    wire = Wire(chunks)
    count = 0

    def target(request):
        nonlocal count
        count += 1
        return sse(wire)

    connector = OpenAIChatConnector(transport=httpx.MockTransport(target))
    with pytest.raises(ValueError, match=reason) as error:
        await connector.execute(CASE, CONFIG)
    assert "private upstream text" not in str(error.value)
    assert count == 1
    assert wire.closed


async def test_request_timeout_bounds_the_stream_after_the_first_delta():
    class Stalled(Wire):
        async def __aiter__(self):
            yield frame({"content": "partial"})
            await asyncio.Event().wait()

    wire = Stalled([])
    connector = OpenAIChatConnector(transport=httpx.MockTransport(lambda request: sse(wire)))
    with pytest.raises(ValueError, match="turn 1: request timed out"):
        await connector.execute(CASE, CONFIG | {"timeout_s": 0.02})
    assert wire.closed


async def test_regular_json_body_is_not_treated_as_a_stream():
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, json={"choices": [{"message": {"content": "not a stream"}}]},
    ))
    with pytest.raises(ValueError, match="text/event-stream"):
        await OpenAIChatConnector(transport=transport).execute(CASE, CONFIG)


@pytest.mark.parametrize("bad_url", [
    "https://user:password@assistant.test/v1/chat/completions",
    "https://@assistant.test/v1/chat/completions",
    URL + "?api_key=fixture-secret",
    URL + "#fragment",
    "file:///tmp/conversations",
])
async def test_rejects_invalid_or_credential_urls_before_request(bad_url):
    def target(request):
        pytest.fail("invalid destination must never be called")

    connector = OpenAIChatConnector(transport=httpx.MockTransport(target))
    with pytest.raises(ValueError, match="url") as error:
        await connector.execute(CASE, CONFIG | {"url": bad_url})
    assert "password" not in str(error.value)
    assert "fixture-secret" not in str(error.value)


@pytest.mark.parametrize("name", ["OPENROUTER_API_KEY", "EVAL_TARGET_FIXTURE_URL", "bad-name"])
async def test_rejects_unapproved_environment_references(name):
    def target(request):
        pytest.fail("invalid credential reference must never be used")

    connector = OpenAIChatConnector(transport=httpx.MockTransport(target))
    with pytest.raises(ValueError, match="auth_token_env"):
        await connector.execute(CASE, CONFIG | {"auth_token_env": name})


async def test_credential_is_bound_to_the_exact_endpoint_and_redirect_is_not_followed(monkeypatch):
    name = "EVAL_TARGET_FIXTURE"
    monkeypatch.setenv(name, "fixture-credential")
    monkeypatch.setenv(f"{name}_URL", URL)
    requested = []

    def target(request):
        requested.append(request)
        return httpx.Response(307, headers={"location": "https://somewhere-else.test/leak"})

    connector = OpenAIChatConnector(transport=httpx.MockTransport(target))
    config = CONFIG | {"auth_token_env": name}
    for url in (URL + "-other", URL + "?other=1", "https://different.test/v1/chat/completions"):
        with pytest.raises(ValueError, match=f"{name}_URL"):
            await connector.execute(CASE, config | {"url": url})

    with pytest.raises(ValueError, match="307") as error:
        await connector.execute(CASE, config)
    assert "fixture-credential" not in str(error.value)
    assert "somewhere-else" not in str(error.value)
    assert [str(r.url) for r in requested] == [URL]
    assert requested[0].headers["authorization"] == "Bearer fixture-credential"


async def test_echoed_credential_cannot_enter_observations(monkeypatch):
    name = "EVAL_TARGET_FIXTURE"
    monkeypatch.setenv(name, "fixture-credential")
    monkeypatch.setenv(f"{name}_URL", URL)
    transport = httpx.MockTransport(lambda request: sse(Wire([
        frame({"content": "fixture-"}), frame({"content": "credential"}),
        frame(finish="stop"), _DONE,
    ])))
    connector = OpenAIChatConnector(transport=transport)
    with pytest.raises(ValueError, match="credential echo") as error:
        await connector.execute(CASE, CONFIG | {"auth_token_env": name})
    assert "fixture-credential" not in str(error.value)
