"""OpenAI-compatible chat streaming with a seeded, fixture-driven simulated user."""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
from collections.abc import AsyncIterator
from time import perf_counter
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
from pydantic import ValidationError

from app.core.contracts import Connector, ConnectorOutput, TestCase
from app.core.hashing import derive_seed
from app.plugins.conversation.schemas import (
    ChatChunk,
    ChatConfig,
    ConversationInput,
    ConversationObservation,
    ObservedTurn,
)

_AUTH_ENV_NAME = re.compile(r"EVAL_TARGET_[A-Z0-9_]+")
_CREDENTIAL_QUERY_NAMES = {
    "accesskey", "accesstoken", "apikey", "auth", "authorization", "bearer",
    "clientsecret", "cookie", "credential", "key", "password", "secret", "sig",
    "signature", "token", "xamzcredential", "xamzsignature",
}


def _endpoint(raw: str) -> httpx.URL:
    try:
        parts = urlsplit(raw)
        query_names = {re.sub(r"[^a-z0-9]", "", name.casefold())
                       for name, _ in parse_qsl(parts.query, keep_blank_values=True)}
        if (parts.scheme not in {"http", "https"} or not parts.hostname
                or parts.username is not None or "#" in raw or "\\" in raw
                or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw)
                or query_names & _CREDENTIAL_QUERY_NAMES):
            raise ValueError
        return httpx.URL(raw)
    except (ValueError, httpx.InvalidURL):
        raise ValueError("url must be an exact HTTP(S) endpoint without credentials or "
                         "a fragment") from None


def _bearer_token(name: str | None, endpoint: httpx.URL) -> str | None:
    if name is None:
        return None
    if not _AUTH_ENV_NAME.fullmatch(name) or name.endswith("_URL"):
        raise ValueError("auth_token_env must be an EVAL_TARGET_* name that does not end in _URL")
    binding = f"{name}_URL"
    configured_url = os.environ.get(binding, "").strip()
    try:
        allowed = _endpoint(configured_url)
    except ValueError:
        raise ValueError(f"{binding} must configure an exact HTTP(S) endpoint") from None
    if endpoint != allowed:
        raise ValueError(f"the target token is bound to the exact endpoint in {binding}")
    token = os.environ.get(name, "").strip()
    if not token or not re.fullmatch(r"[\x21-\x7e]+", token):
        raise ValueError(f"{name} must contain a non-empty bearer token")
    return token


async def _sse_lines(response: httpx.Response) -> AsyncIterator[str]:
    """Split SSE lines on LF, CRLF or CR, validating UTF-8 across transport chunks."""
    pending = b""
    skip_lf = False
    first_line = True
    async for chunk in response.aiter_bytes():
        if skip_lf:
            chunk = chunk.removeprefix(b"\n")
        skip_lf = chunk.endswith(b"\r")
        *lines, pending = (pending + chunk).replace(b"\r\n", b"\n").replace(
            b"\r", b"\n",
        ).split(b"\n")
        for raw_line in lines:
            encoding = "utf-8-sig" if first_line else "utf-8"
            first_line = False
            try:
                line = raw_line.decode(encoding)
            except UnicodeDecodeError:
                raise ValueError("SSE stream contains invalid UTF-8") from None
            yield line
    if pending:
        raise ValueError("incomplete SSE event at end of stream")


async def _sse_events(response: httpx.Response) -> AsyncIterator[str]:
    data: list[str] = []
    async for line in _sse_lines(response):
        if not line:
            if data:
                yield "\n".join(data)
                data.clear()
            continue
        field, _, value = line.partition(":")
        if field == "data":
            data.append(value.removeprefix(" "))
    if data:
        raise ValueError("incomplete SSE event at end of stream")


def _reject_constant(_: str) -> None:
    raise ValueError("non-finite JSON constant")


def _chat_chunk(data: str) -> ChatChunk:
    try:
        # Python's JSON decoder accepts NaN and Infinity by default.
        raw = json.loads(data, parse_constant=_reject_constant)
    except ValueError:
        raise ValueError("invalid JSON in SSE data") from None
    if isinstance(raw, dict) and raw.get("error") is not None:
        raise ValueError("target reported a stream error")
    try:
        chunk = ChatChunk.model_validate(raw)
        for choice in chunk.choices:
            for text in (choice.delta.content, choice.delta.refusal):
                if text is not None:
                    text.encode("utf-8", errors="strict")
    except (ValidationError, UnicodeEncodeError):
        raise ValueError("invalid chat chunk in SSE data") from None
    return chunk


async def _read_turn(
    response: httpx.Response, *, started: float, user: str, token: str | None,
) -> tuple[ObservedTurn, str]:
    if not response.is_success:
        raise ValueError(f"target returned HTTP {response.status_code}")
    content_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "text/event-stream":
        raise ValueError("expected a text/event-stream response")

    content: list[str] = []
    refusal: list[str] = []
    history: list[str] = []
    first_visible_ms = None
    reported_model = None
    finished = False
    async for data in _sse_events(response):
        if data == "[DONE]":
            break
        received = perf_counter()
        chunk = _chat_chunk(data)
        if chunk.model is not None:
            reported_model = chunk.model
        if not chunk.choices:
            continue  # usage and metadata frames
        if finished:
            raise ValueError("received a chat choice after the finish reason")
        choice = chunk.choices[0]
        if choice.finish_reason == "error":
            raise ValueError("target reported a stream error")
        for text, channel in ((choice.delta.content, content), (choice.delta.refusal, refusal)):
            if text is not None:
                channel.append(text)
                history.append(text)
                if first_visible_ms is None and text.strip():
                    first_visible_ms = (received - started) * 1000
        finished = choice.finish_reason is not None
    else:
        raise ValueError("SSE stream is missing [DONE]")

    if not finished:
        raise ValueError("SSE stream is missing finish reason")
    if first_visible_ms is None:
        raise ValueError("SSE stream contained no visible text")

    assistant_text = "".join(content)
    refusal_text = "".join(refusal) or None
    history_text = "".join(history)
    if token and any(token in text for text in (
        user, assistant_text, refusal_text or "", reported_model or "", history_text,
    )):
        raise ValueError("target response would record a credential echo")
    return ObservedTurn(
        user=user, assistant=assistant_text, refusal=refusal_text, ttft_ms=first_visible_ms,
        model=reported_model,
    ), history_text


class OpenAIChatConnector(Connector):
    id = "openai-chat"
    version = "1.0.0"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def execute(self, case: TestCase, config: dict[str, Any]) -> ConnectorOutput:
        try:
            settings = ChatConfig.model_validate(config)
        except ValidationError:
            raise ValueError("invalid chat connector config; check url, model, simulator_seed, "
                             "timeout_s and auth_token_env") from None
        script = ConversationInput.model_validate(case.input)
        endpoint = _endpoint(settings.url)
        token = _bearer_token(settings.auth_token_env, endpoint)
        headers = {"Accept": "text/event-stream"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        rng = random.Random(derive_seed(settings.simulator_seed, "conversation-user", case.id))
        messages: list[dict[str, str]] = []
        turns: list[ObservedTurn] = []

        async with httpx.AsyncClient(
            transport=self._transport, timeout=settings.timeout_s, headers=headers,
            follow_redirects=False, trust_env=False,
        ) as client:
            for index, prompt in enumerate(script.turns, start=1):
                user = rng.choice(prompt.variants)
                messages.append({"role": "user", "content": user})
                body = {"model": settings.model, "messages": messages, "stream": True}
                try:
                    async with asyncio.timeout(settings.timeout_s):
                        started = perf_counter()
                        async with client.stream("POST", endpoint, json=body) as response:
                            turn, reply = await _read_turn(
                                response, started=started, user=user, token=token,
                            )
                except TimeoutError:
                    raise ValueError(f"turn {index}: request timed out after "
                                     f"{settings.timeout_s:g}s") from None
                except httpx.HTTPError as exc:
                    raise ValueError(f"turn {index}: target HTTP stream failed "
                                     f"({type(exc).__name__})") from None
                except ValueError as exc:
                    raise ValueError(f"turn {index}: {exc}") from None
                turns.append(turn)
                messages.append({"role": "assistant", "content": reply})
        return ConnectorOutput(payload=ConversationObservation(turns=turns).model_dump())
