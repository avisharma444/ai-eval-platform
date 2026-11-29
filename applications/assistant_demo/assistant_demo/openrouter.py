"""OpenRouter chat transport with standard text/refusal response fields."""

from collections.abc import AsyncGenerator, AsyncIterator
from typing import Annotated, Literal

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    StringConstraints,
    field_serializer,
)

UPSTREAM_URL = "https://openrouter.ai/api/v1/chat/completions"
UPSTREAM_MODEL = "openai/gpt-4o-mini-2024-07-18"
UPSTREAM_PROVIDER = "openai"
MAX_OUTPUT_TOKENS = 256
UPSTREAM_TIMEOUT_S = 20.0

NonEmptyText = Annotated[str, StringConstraints(min_length=1)]
FinishReason = Literal["stop", "length", "content_filter"]


class UpstreamProtocolError(Exception):
    """OpenRouter returned an incomplete or unsupported completion."""


class Delta(BaseModel):
    model_config = ConfigDict(strict=True)

    role: Literal["assistant"] | None = None
    content: str | None = None
    refusal: str | None = None
    tool_calls: None = Field(default=None, exclude=True)

    @property
    def visible(self) -> bool:
        return any(part and part.strip() for part in (self.content, self.refusal))


class Message(Delta):
    role: Literal["assistant"]


class StreamChoice(BaseModel):
    index: Literal[0]
    delta: Delta
    finish_reason: FinishReason | None = None

    @field_serializer("delta")
    def serialize_delta(self, delta: Delta) -> dict:
        return delta.model_dump(exclude_none=True)


class CompletionChoice(BaseModel):
    index: Literal[0]
    message: Message
    finish_reason: FinishReason


class Usage(BaseModel):
    prompt_tokens: NonNegativeInt
    completion_tokens: NonNegativeInt
    total_tokens: NonNegativeInt


class Reply(BaseModel):
    model_config = ConfigDict(strict=True)

    id: NonEmptyText
    created: NonNegativeInt
    model: NonEmptyText
    error: None = Field(default=None, exclude=True)


class Chunk(Reply):
    object: Literal["chat.completion.chunk"]
    choices: Annotated[list[StreamChoice], Field(max_length=1)]


class Completion(Reply):
    object: Literal["chat.completion"]
    choices: Annotated[list[CompletionChoice], Field(min_length=1, max_length=1)]
    usage: Usage | None = None


def request_payload(messages: list[dict[str, str]], stream: bool) -> dict:
    return {
        "model": UPSTREAM_MODEL,
        "messages": messages,
        "stream": stream,
        "temperature": 0,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "provider": {
            "order": [UPSTREAM_PROVIDER],
            "allow_fallbacks": False,
            "require_parameters": True,
        },
    }


async def completion(
    client: httpx.AsyncClient, api_key: str, payload: dict,
) -> Completion:
    async with client:
        response = await client.post(
            UPSTREAM_URL, headers={"Authorization": f"Bearer {api_key}"}, json=payload,
        )
        response.raise_for_status()
        result = Completion.model_validate_json(response.content)
        if not result.choices[0].message.visible:
            raise UpstreamProtocolError("OpenRouter sent an empty completion")
        return result


async def _sse_data(response: httpx.Response) -> AsyncIterator[str]:
    lines: list[str] = []
    async for line in response.aiter_lines():
        if not line:
            if lines:
                yield "\n".join(lines)
                lines.clear()
        else:
            field, _, value = line.partition(":")
            if field == "data":
                lines.append(value.removeprefix(" "))


async def stream(
    client: httpx.AsyncClient, api_key: str, payload: dict,
) -> AsyncGenerator[str, None]:
    async with client, client.stream(
        "POST", UPSTREAM_URL,
        headers={"Authorization": f"Bearer {api_key}", "Accept": "text/event-stream"},
        json=payload,
    ) as response:
        response.raise_for_status()
        if response.headers.get("content-type", "").split(";", 1)[0] != "text/event-stream":
            raise UpstreamProtocolError("OpenRouter did not return an event stream")

        visible = False
        finish: Chunk | None = None
        async for data in _sse_data(response):
            if data == "[DONE]":
                if finish is None or not visible:
                    raise UpstreamProtocolError("OpenRouter ended without visible text or finish")
                terminal = f"data: {finish.model_dump_json()}\n\ndata: [DONE]\n\n"
                break

            chunk = Chunk.model_validate_json(data)
            if not chunk.choices:  # Optional accounting frame.
                continue
            choice = chunk.choices[0]
            if finish is not None:
                # OpenRouter can repeat the terminal choice on its accounting frame.
                first = finish.choices[0]
                if (
                    chunk.id != finish.id
                    or chunk.model != finish.model
                    or choice.finish_reason != first.finish_reason
                    or choice.delta.content not in (None, "", first.delta.content)
                    or choice.delta.refusal not in (None, "", first.delta.refusal)
                ):
                    raise UpstreamProtocolError("OpenRouter sent a conflicting choice after finish")
                continue
            visible |= choice.delta.visible
            if choice.finish_reason is not None:
                finish = chunk
            elif choice.delta.model_dump(exclude_none=True):
                yield f"data: {chunk.model_dump_json()}\n\n"
        else:
            raise UpstreamProtocolError("OpenRouter ended without the stream terminator")
    yield terminal
