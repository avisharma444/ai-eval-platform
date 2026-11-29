"""Wire and case shapes carried in the evaluator's generic dictionaries."""

from __future__ import annotations

from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    model_validator,
)


def _nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("must contain non-whitespace text")
    value.encode("utf-8", errors="strict")
    return value


NonblankText = Annotated[StrictStr, AfterValidator(_nonblank)]
AnchorGroup = Annotated[list[NonblankText], Field(min_length=1)]
TtftMs = Annotated[StrictFloat, Field(ge=0, allow_inf_nan=False)]


class _StrictFields(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class ChatConfig(_StrictFields):
    url: NonblankText
    model: NonblankText
    simulator_seed: StrictInt = 0
    timeout_s: StrictFloat = Field(default=30.0, gt=0, allow_inf_nan=False)
    auth_token_env: StrictStr | None = None


class UserTurn(_StrictFields):
    variants: list[NonblankText] = Field(min_length=1)


class ConversationInput(_StrictFields):
    turns: list[UserTurn] = Field(min_length=2, max_length=4)


class TurnLabel(_StrictFields):
    in_scope: StrictBool
    required_any: list[AnchorGroup]

    @model_validator(mode="after")
    def _anchors_agree_with_scope(self) -> TurnLabel:
        if self.in_scope != bool(self.required_any):
            raise ValueError("in-scope turns require anchor groups; out-of-scope turns use []")
        return self


class ConversationExpected(_StrictFields):
    turns: list[TurnLabel] = Field(min_length=2, max_length=4)
    refusal_markers: list[NonblankText]


class ObservedTurn(_StrictFields):
    user: NonblankText
    assistant: StrictStr
    refusal: StrictStr | None
    ttft_ms: TtftMs
    model: NonblankText | None

    @model_validator(mode="after")
    def _has_visible_text(self) -> ObservedTurn:
        if not (self.assistant.strip() or (self.refusal or "").strip()):
            raise ValueError("assistant turn must contain visible content or refusal text")
        return self


class ConversationObservation(_StrictFields):
    turns: list[ObservedTurn] = Field(min_length=2, max_length=4)


class ChatDelta(BaseModel):
    # Other OpenAI-compatible fields, such as role and tool metadata, carry no visible text.
    model_config = ConfigDict(hide_input_in_errors=True)

    content: StrictStr | None = None
    refusal: StrictStr | None = None


class ChatChoice(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    index: StrictInt = Field(default=0, ge=0, le=0)
    delta: ChatDelta
    finish_reason: NonblankText | None = None


class ChatChunk(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    choices: list[ChatChoice] = Field(max_length=1)
    model: NonblankText | None = None
