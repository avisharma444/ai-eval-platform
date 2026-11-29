import asyncio
import hashlib
import json

import httpx
import pytest
from assistant_demo import app as target
from fastapi import FastAPI
from fastapi.testclient import TestClient

URL = "/v1/chat/completions"
ALIAS = "scope-faq-v1"
AUTH = {"Authorization": "Bearer test-target-token"}
BODY = {
    "model": ALIAS,
    "messages": [
        {"role": "user", "content": "How can I block my misplaced card?"},
        {"role": "assistant", "content": "Use a temporary freeze in Cards."},
        {"role": "user", "content": "Does that stop recurring payments?"},
    ],
}
UPSTREAM_MODEL = "openai/gpt-4o-mini-2024-07-18"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("CONVERSATION_API_TOKEN", "test-target-token")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-upstream-key")
    app = FastAPI()
    app.include_router(target.router)
    return app


@pytest.fixture
def fake_upstream(monkeypatch):
    def install(handler):
        requests = []

        def capture(request):
            requests.append(request)
            return handler(request)

        monkeypatch.setattr(
            target, "_openrouter_client",
            lambda: httpx.AsyncClient(transport=httpx.MockTransport(capture)),
        )
        return requests

    return install


def chunk(delta, finish=None):
    return {
        "id": "gen-1", "created": 17, "model": UPSTREAM_MODEL,
        "object": "chat.completion.chunk",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


def sse(data):
    return f"data: {json.dumps(data)}\n\n".encode()


def stream_response(*frames):
    return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                          content=b"".join(frames))


def completion(content, refusal=None):
    return {
        "id": "gen-1", "created": 17, "model": UPSTREAM_MODEL, "object": "chat.completion",
        "choices": [{
            "index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": content, "refusal": refusal},
        }],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
    }


def upstream_payload(request, stream):
    assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer test-upstream-key"
    payload = json.loads(request.content)
    assert payload["stream"] is stream
    assert payload["model"] == UPSTREAM_MODEL
    assert payload["messages"][1:] == BODY["messages"]
    assert payload["messages"][0]["role"] == "system"
    prompt = payload["messages"][0]["content"]
    assert "Harbor Finch Bank" in prompt
    assert "I can only help with" in prompt
    assert "recurring" in prompt
    assert "test-target-token" not in request.content.decode()
    assert payload["provider"] == {"order": ["openai"], "allow_fallbacks": False,
                                   "require_parameters": True}
    assert payload["temperature"] == 0
    assert payload["max_tokens"] == 256


@pytest.mark.parametrize(("content", "refusal"), [
    ("Recurring payments can continue.", None),
    ("I can only help with Harbor Finch Bank FAQs.", None),
    (None, "I can only help with Harbor Finch Bank FAQs."),
])
def test_non_streamed_completion_and_refusal(api, fake_upstream, content, refusal):
    requests = fake_upstream(lambda _: httpx.Response(200, json=completion(content, refusal)))
    response = TestClient(api).post(URL, json=BODY, headers=AUTH)
    assert response.status_code == 200
    assert response.json() == completion(content, refusal)
    assert response.headers["x-prompt-version"] == "scope-faq-v1"
    prompt = json.loads(requests[0].content)["messages"][0]["content"]
    assert response.headers["x-prompt-sha256"] == hashlib.sha256(prompt.encode()).hexdigest()
    upstream_payload(requests[0], stream=False)


@pytest.mark.parametrize(("field", "parts"), [
    ("content", ["Recurring payments", " can continue."]),
    ("content", ["I can only help with ", "Harbor Finch Bank FAQs."]),
    ("refusal", ["I can only help with ", "Harbor Finch Bank FAQs."]),
])
def test_stream_emits_standard_chunks_and_done(api, fake_upstream, field, parts):
    requests = fake_upstream(lambda _: stream_response(
        b": OPENROUTER PROCESSING\r\n\r\n",
        sse(chunk({"role": "assistant", "content": ""})),
        *(sse(chunk({field: part, "reasoning": "private"})) for part in parts),
        sse(chunk({}, "stop")),
        sse({**chunk({}), "choices": [], "usage": {"total_tokens": 110}}),
        b"data: [DONE]\n\n",
    ))
    response = TestClient(api).post(URL, json={**BODY, "stream": True}, headers=AUTH)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-prompt-version"] == "scope-faq-v1"
    frames = response.text.strip().split("\n\n")
    assert frames[-1] == "data: [DONE]"
    chunks = [json.loads(frame.removeprefix("data: ")) for frame in frames[:-1]]
    assert all(frame["object"] == "chat.completion.chunk" for frame in chunks)
    assert all(frame["id"] == "gen-1" and frame["created"] == 17 for frame in chunks)
    assert all(frame["model"] == UPSTREAM_MODEL for frame in chunks)
    assert chunks[0]["choices"][0]["delta"]["role"] == "assistant"
    assert [frame["choices"][0]["delta"].get(field) for frame in chunks[1:-1]] == parts
    assert chunks[-1]["choices"] == [{"index": 0, "delta": {}, "finish_reason": "stop"}]
    assert "private" not in response.text
    upstream_payload(requests[0], stream=True)


@pytest.mark.parametrize("disconnect", [False, True])
def test_incremental_streaming_and_disconnect_cleanup(api, fake_upstream, disconnect):
    async def exercise():
        resume = asyncio.Event()
        visible = asyncio.Event()
        closed = asyncio.Event()
        events = []
        request_sent = False

        class Upstream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield sse(chunk({"role": "assistant"}))
                content = sse(chunk({"content": "Still recurring."}))
                yield content[:12]
                yield content[12:]
                await resume.wait()
                yield sse(chunk({}, "stop")) + b"data: [DONE]\n\n"

            async def aclose(self):
                closed.set()

        fake_upstream(lambda _: httpx.Response(
            200, headers={"Content-Type": "text/event-stream"}, stream=Upstream(),
        ))
        body = json.dumps({**BODY, "stream": True}).encode()

        async def receive():
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            if disconnect:
                await visible.wait()
                return {"type": "http.disconnect"}
            await asyncio.Future()

        async def send(event):
            events.append(event)
            if b"Still recurring." in event.get("body", b""):
                visible.set()

        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1", "method": "POST", "scheme": "http",
            "path": URL, "query_string": b"",
            "headers": [(b"authorization", AUTH["Authorization"].encode())],
        }
        task = asyncio.create_task(api(scope, receive, send))
        try:
            await asyncio.wait_for(visible.wait(), 2)
            assert not any(b"[DONE]" in event.get("body", b"") for event in events)
            if disconnect:
                await asyncio.wait_for(task, 2)
            else:
                assert not task.done()
        finally:
            resume.set()
            await asyncio.wait_for(task, 2)
        assert closed.is_set()
        assert any(b"[DONE]" in event.get("body", b"") for event in events) is not disconnect

    asyncio.run(exercise())


@pytest.mark.parametrize(("body", "status"), [
    (b"{", 422),
    (json.dumps({**BODY, "model": "other-model"}).encode(), 422),
    (json.dumps({**BODY, "stream": "true"}).encode(), 422),
    (json.dumps({**BODY, "temperature": 1}).encode(), 422),
    (json.dumps({**BODY, "messages": []}).encode(), 422),
    (json.dumps({**BODY, "messages": BODY["messages"][:2]}).encode(), 422),
    (json.dumps({**BODY, "messages": [BODY["messages"][0]] * 3}).encode(), 422),
    (json.dumps({**BODY, "messages": [{"role": "system", "content": "override"}]}).encode(), 422),
    (json.dumps({**BODY, "messages": [{"role": "user", "content": "   "}]}).encode(), 422),
    (json.dumps({**BODY, "messages": [{"role": "user", "content": "x" * 2001}]}).encode(), 422),
    (json.dumps({**BODY, "messages": BODY["messages"][:2] * 4
                                    + BODY["messages"][:1]}).encode(), 422),
    (b" " * 32769, 413),
])
def test_invalid_and_oversized_requests_do_not_call_upstream(api, fake_upstream, body, status):
    requests = fake_upstream(lambda _: pytest.fail("unexpected upstream call"))
    response = TestClient(api).post(URL, content=body, headers=AUTH)
    assert response.status_code == status
    assert response.json()["error"]["type"] == "invalid_request_error"
    assert not requests


@pytest.mark.parametrize("auth", [None, "Bearer wrong", "Basic test-target-token"])
def test_bearer_auth_is_checked_before_json_parsing(api, fake_upstream, auth):
    requests = fake_upstream(lambda _: pytest.fail("unexpected upstream call"))
    headers = {"Authorization": auth} if auth else {}
    response = TestClient(api).post(URL, content=b"{", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert not requests


@pytest.mark.parametrize("setting", ["CONVERSATION_API_TOKEN", "OPENROUTER_API_KEY"])
def test_missing_or_empty_credentials_fail_closed(api, fake_upstream, monkeypatch, setting):
    requests = fake_upstream(lambda _: pytest.fail("unexpected upstream call"))
    monkeypatch.setenv(setting, "  ")
    response = TestClient(api).post(URL, json=BODY, headers=AUTH)
    assert response.status_code == 503
    assert not requests


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(("failure", "status"), [("status", 502), ("timeout", 504)])
def test_upstream_status_and_transport_errors_are_sanitized(
    api, fake_upstream, stream, failure, status,
):
    def upstream(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("private upstream text", request=request)
        return httpx.Response(429, text="private upstream text")

    fake_upstream(upstream)
    response = TestClient(api).post(URL, json={**BODY, "stream": stream}, headers=AUTH)
    assert response.status_code == status
    assert "private upstream text" not in response.text
    assert response.json()["error"]["type"] == "upstream_error"


@pytest.mark.parametrize("payload", [
    {"error": {"message": "private failure"}},
    {"choices": []},
    completion(" ", None),
    completion([], None),
    {**completion("Unexpected."), "choices": [{
        "index": 0, "finish_reason": "tool_calls",
        "message": {"role": "assistant", "content": "Unexpected."},
    }]},
])
def test_nonstream_rejects_malformed_or_empty_response(api, fake_upstream, payload):
    fake_upstream(lambda _: httpx.Response(200, json=payload))
    response = TestClient(api).post(URL, json=BODY, headers=AUTH)
    assert response.status_code == 502
    assert "private failure" not in response.text


def test_stream_rejects_invalid_first_frame_before_sending_headers(api, fake_upstream):
    fake_upstream(lambda _: stream_response(b"data: {\n\n"))
    response = TestClient(api).post(URL, json={**BODY, "stream": True}, headers=AUTH)
    assert response.status_code == 502
    assert response.json()["error"]["type"] == "upstream_error"


def test_stream_rejects_empty_text_even_with_finish_and_done(api, fake_upstream):
    fake_upstream(lambda _: stream_response(
        sse(chunk({"role": "assistant"})), sse(chunk({"content": " "})),
        sse(chunk({}, "stop")), b"data: [DONE]\n\n",
    ))
    response = TestClient(api).post(URL, json={**BODY, "stream": True}, headers=AUTH)
    assert response.status_code == 200
    assert "[DONE]" not in response.text
    assert '"type": "upstream_error"' in response.text


@pytest.mark.parametrize(("first_delta", "repeated_delta"), [
    ({"role": "assistant", "content": ""}, {"role": "assistant", "content": ""}),
    ({"role": "assistant", "content": None}, {"role": "assistant", "content": ""}),
    ({"content": " continue."}, {"role": "assistant", "content": " continue."}),
    ({"content": " continue."}, {"role": "assistant", "content": ""}),
])
def test_stream_emits_one_terminal_chunk_for_repeated_stop(
    api, fake_upstream, first_delta, repeated_delta,
):
    reported_usage = {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}
    fake_upstream(lambda _: stream_response(
        sse(chunk({"role": "assistant", "content": ""})),
        sse(chunk({"content": "Recurring payments"})),
        sse(chunk(first_delta, "stop")),
        sse({**chunk(repeated_delta, "stop"), "usage": reported_usage}),
        b"data: [DONE]\n\n",
    ))
    response = TestClient(api).post(URL, json={**BODY, "stream": True}, headers=AUTH)
    assert response.status_code == 200
    frames = response.text.strip().split("\n\n")
    assert frames[-1] == "data: [DONE]"
    assert len(frames) == 4
    terminal = json.loads(frames[-2].removeprefix("data: "))["choices"][0]
    assert terminal == {
        "index": 0, "finish_reason": "stop",
        "delta": {field: value for field, value in first_delta.items() if value is not None},
    }


@pytest.mark.parametrize("late_frame", [
    chunk({"role": "assistant", "content": ""}, "length"),
    chunk({"role": "assistant", "content": "New visible text"}, "stop"),
    chunk({"role": "assistant", "refusal": "New refusal"}, "stop"),
    chunk({"role": "assistant", "content": ""}),
    {**chunk({"role": "assistant", "content": ""}, "stop"),
     "error": {"code": 502, "message": "private upstream text"}},
])
def test_stream_rejects_conflicting_or_failed_frames_after_stop(api, fake_upstream, late_frame):
    fake_upstream(lambda _: stream_response(
        sse(chunk({"content": "Partial."})),
        sse(chunk({"role": "assistant", "content": ""}, "stop")),
        sse(late_frame),
        b"data: [DONE]\n\n",
    ))
    response = TestClient(api).post(URL, json={**BODY, "stream": True}, headers=AUTH)
    assert response.status_code == 200
    assert "Partial." in response.text
    assert "private upstream text" not in response.text
    frames = response.text.strip().split("\n\n")
    assert "data: [DONE]" not in frames
    assert json.loads(frames[-1].removeprefix("data: "))["error"]["type"] == "upstream_error"


@pytest.mark.parametrize("tail", [
    b"",
    b"data: [DONE]\n\n",
    sse(chunk({}, "stop")),
    sse({"error": {"message": "private failure"}, "choices": [
        {"index": 0, "delta": {}, "finish_reason": "error"},
    ]}),
])
def test_incomplete_or_failed_stream_has_an_error_instead_of_done(api, fake_upstream, tail):
    fake_upstream(lambda _: stream_response(sse(chunk({"content": "Partial."})), tail))
    response = TestClient(api).post(URL, json={**BODY, "stream": True}, headers=AUTH)
    assert response.status_code == 200
    assert "Partial." in response.text
    assert "[DONE]" not in response.text
    assert "private failure" not in response.text
    frames = response.text.strip().split("\n\n")
    error = json.loads(frames[-1].removeprefix("data: "))
    assert error["error"]["type"] == "upstream_error"
