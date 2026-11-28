"""HTTP connector for RAG endpoints.

POSTs {"question", "top_k"} to `config["url"]` and validates the response
against `RagResponse`. The raw JSON is kept as the observation payload. Any
failure (network, HTTP status, invalid response) raises, and the core records it
as an ERROR for that case.

Auth. A protected target is reached with `config["auth_token_env"]`: the *name* of an
environment variable on the evaluator that holds the bearer token. Run configs are
stored and shown, so they never hold the token itself. Only names starting with
`EVAL_TARGET_` are accepted; otherwise whoever can start a run could have any server
secret (the database URL, an LLM key) sent to a URL of their choosing.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from app.core.contracts import Connector, ConnectorOutput, TestCase
from app.plugins.rag.schemas import RagInput, RagResponse

AUTH_ENV_PREFIX = "EVAL_TARGET_"
_AUTH_ENV_NAME = re.compile(rf"{AUTH_ENV_PREFIX}[A-Z0-9_]+")


def _auth_headers(config: dict[str, Any]) -> dict[str, str]:
    name = config.get("auth_token_env")
    if name is None:
        return {}
    if not isinstance(name, str) or not _AUTH_ENV_NAME.fullmatch(name):
        raise ValueError(f"auth_token_env must name a variable matching "
                         f"{AUTH_ENV_PREFIX}[A-Z0-9_]+")  # the value itself is not echoed
    token = os.environ.get(name, "").strip()
    if not token:
        raise ValueError(f"auth_token_env names {name}, which is not set on the evaluator")
    return {"Authorization": f"Bearer {token}"}


def _reject_non_finite(constant: str) -> float:
    raise ValueError(f"the response contains the non-finite number {constant}, which is not "
                     "valid JSON")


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
        headers = _auth_headers(config)
        async with httpx.AsyncClient(transport=self._transport,
                                     timeout=float(config.get("timeout_s", 30))) as client:
            response = await client.post(url, json=body, headers=headers)
            response.raise_for_status()
            raw = json.loads(response.content, parse_constant=_reject_non_finite)
        RagResponse.model_validate(raw)
        return ConnectorOutput(payload=raw, metadata={"request": body})
