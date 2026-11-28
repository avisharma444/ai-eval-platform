"""HTTP connector for prediction endpoints.

POSTs {"features"} to `config["url"]` and validates the response against
`PredictionResponse`. The raw JSON is kept as the observation payload. Any failure
(network, HTTP status, invalid response) raises, and the core records it as an ERROR
for that case.

It sends no credentials: a config naming `auth_token_env`, or a URL with a user or
password in it, is refused rather than silently ignored, so nobody believes a target is
being called with a token when it is not. Non-finite numbers (NaN, Infinity, or literals
such as 1e999 that overflow) are refused anywhere in the response, because storage
cannot hold them.
"""

from __future__ import annotations

import json
import math
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.contracts import Connector, ConnectorOutput, TestCase
from app.plugins.classifier.schemas import ClassifierInput, PredictionResponse


class PredictionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    timeout_s: float = Field(default=30, gt=0, le=300)

    @field_validator("url")
    @classmethod
    def _http(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("url must be http or https")
        parts = urlsplit(value)
        if parts.username or parts.password:
            raise ValueError("url must not carry credentials")
        return value


def _reject_non_finite(constant: str) -> float:
    raise ValueError(f"the response contains the non-finite number {constant}, which is not "
                     "valid JSON")


def _finite_float(literal: str) -> float:
    value = float(literal)
    if not math.isfinite(value):  # e.g. 1e999, valid JSON that overflows to inf
        raise ValueError(f"the response contains the number {literal}, which overflows to a "
                         "non-finite value")
    return value


def _first_error(exc: ValidationError) -> str:
    error = exc.errors()[0]
    where = ".".join(str(part) for part in error["loc"])
    return f"{where}: {error['msg']}" if where else error["msg"]


class HttpPredictionConnector(Connector):
    id = "http-prediction"
    version = "1.0.0"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport  # injectable for in-process targets and tests

    async def execute(self, case: TestCase, config: dict[str, Any]) -> ConnectorOutput:
        try:
            settings = PredictionConfig.model_validate(config)
        except ValidationError as exc:
            raise ValueError(f"invalid connector config: {_first_error(exc)}") from None
        try:
            features = ClassifierInput.model_validate(case.input).features
        except ValidationError as exc:
            raise ValueError(f"invalid case input: {_first_error(exc)}") from None
        body = {"features": features}
        async with httpx.AsyncClient(transport=self._transport,
                                     timeout=settings.timeout_s) as client:
            response = await client.post(settings.url, json=body)
            response.raise_for_status()
            raw = json.loads(response.content, parse_constant=_reject_non_finite,
                             parse_float=_finite_float)
        if not isinstance(raw, dict):
            raise ValueError("the response is not a JSON object")
        try:
            PredictionResponse.model_validate(raw)
        except ValidationError as exc:
            raise ValueError(f"invalid prediction response: {_first_error(exc)}") from None
        return ConnectorOutput(payload=raw)
