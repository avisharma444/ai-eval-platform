"""HTTP connector for RAG endpoints.

POSTs {"question", "top_k"} to `config["url"]` and validates the response
against `RagResponse`. The raw JSON is kept as the observation payload. Any
failure (network, HTTP status, invalid response) raises, and the core records it
as an ERROR for that case.

Auth. A protected target is reached with `config["auth_token_env"]`: the *name* of an
environment variable on the evaluator that holds the bearer token. Run configs are
stored and shown, so they never hold the token itself.
- Only names starting with `EVAL_TARGET_` are accepted; otherwise whoever can start a
  run could have any server secret (the database URL, an LLM key) sent anywhere.
- The token is sent only to the URL prefix in `<name>_URL`, set next to it on the
  evaluator (same scheme, host and port; path under the prefix's path). Without that
  variable the token is never sent, so a run config pointing elsewhere cannot collect it.
"""

from __future__ import annotations

import json
import math
import os
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.contracts import Connector, ConnectorOutput, TestCase
from app.plugins.rag.schemas import RagInput, RagResponse

AUTH_ENV_PREFIX = "EVAL_TARGET_"
_AUTH_ENV_NAME = re.compile(rf"{AUTH_ENV_PREFIX}[A-Z0-9_]+")


def _within(url: str, allowed: str) -> bool:
    target, prefix = urlsplit(url), urlsplit(allowed)
    return (not target.username and not target.password
            and target.scheme == prefix.scheme and target.hostname == prefix.hostname
            and target.port == prefix.port
            and target.path.startswith(prefix.path or "/"))


def _auth_headers(config: dict[str, Any], url: str) -> dict[str, str]:
    name = config.get("auth_token_env")
    if name is None:
        return {}
    if (not isinstance(name, str) or not _AUTH_ENV_NAME.fullmatch(name)
            or name.endswith("_URL")):
        raise ValueError(f"auth_token_env must name a variable matching "
                         f"{AUTH_ENV_PREFIX}[A-Z0-9_]+ that does not end in _URL")
    token = os.environ.get(name, "").strip()
    if not token:
        raise ValueError(f"auth_token_env names {name}, which is not set on the evaluator")
    allowed = os.environ.get(f"{name}_URL", "").strip()
    if not allowed:
        raise ValueError(f"{name}_URL is not set on the evaluator: a target token is sent "
                         "only to the URL prefix named there")
    if not _within(url, allowed):
        raise ValueError(f"the token in {name} is not sent: this run's url is not under "
                         f"{name}_URL")
    return {"Authorization": f"Bearer {token}"}


def _reject_non_finite(constant: str) -> float:
    raise ValueError(f"the response contains the non-finite number {constant}, which is not "
                     "valid JSON")


def _finite_float(literal: str) -> float:
    value = float(literal)
    if not math.isfinite(value):  # e.g. 1e999, valid JSON that overflows to inf
        raise ValueError(f"the response contains the number {literal}, which overflows to a "
                         "non-finite value")
    return value


class HttpRagConnector(Connector):
    id = "http"
    version = "1.0.0"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport  # injectable for in-process targets and tests

    async def execute(self, case: TestCase, config: dict[str, Any]) -> ConnectorOutput:
        url = config.get("url")
        if not url:
            raise ValueError("RAG connector config needs a 'url'")
        question = RagInput.model_validate(case.input).question
        body = {"question": question, "top_k": int(config.get("top_k", 5))}
        headers = _auth_headers(config, str(url))
        async with httpx.AsyncClient(transport=self._transport,
                                     timeout=float(config.get("timeout_s", 30))) as client:
            response = await client.post(url, json=body, headers=headers)
            response.raise_for_status()
            raw = json.loads(response.content, parse_constant=_reject_non_finite,
                             parse_float=_finite_float)
        RagResponse.model_validate(raw)
        return ConnectorOutput(payload=raw, metadata={"request": body})
