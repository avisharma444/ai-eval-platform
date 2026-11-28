"""The classifier plugin's HTTP connector: POST {"features"} -> {"score"} in [0, 1]."""

import json

import httpx
import pytest

from app.core.contracts import TestCase
from app.plugins.classifier.connector import HttpPredictionConnector

URL = "http://model.test/predict"
CASE = TestCase(id="c1", input={"features": {"income": 1.2, "debt": -0.3}},
                expected={"label": 1}, metadata={"group": "b"})


def answering(body=None, status=200, raw=None):
    seen = []

    def handle(request):
        seen.append(request)
        if raw is not None:
            return httpx.Response(status, content=raw)
        return httpx.Response(status, json=body)

    return seen, HttpPredictionConnector(transport=httpx.MockTransport(handle))


async def test_the_features_are_posted_and_the_score_is_the_payload():
    seen, connector = answering({"score": 0.82, "model": "v3"})

    output = await connector.execute(CASE, {"url": URL})

    # only the features: neither the label nor the sensitive attribute reaches the model
    assert json.loads(seen[0].content) == {"features": {"income": 1.2, "debt": -0.3}}
    assert output.payload == {"score": 0.82, "model": "v3"}  # extra fields kept


@pytest.mark.parametrize("raw", [b'{"score": 1.5}', b'{"score": -0.2}', b'{"score": NaN}',
                                 b'{"score": "high"}', b'{"label": 1}', b"not json",
                                 b'{"score": true}', b'{"score": 0.5, "margin": 1e999}',
                                 b'[0.5]'])
async def test_an_invalid_response_raises_so_the_core_records_an_error(raw):
    _, connector = answering(raw=raw)

    with pytest.raises(ValueError):
        await connector.execute(CASE, {"url": URL})


async def test_an_http_error_raises():
    _, connector = answering({"detail": "down"}, status=503)

    with pytest.raises(httpx.HTTPStatusError):
        await connector.execute(CASE, {"url": URL})


@pytest.mark.parametrize("config", [{}, {"url": "ftp://model.test/predict"},
                                    {"url": URL, "auth_token_env": "EVAL_TARGET_X"},
                                    {"url": URL, "timeout_s": 0},
                                    {"url": "http://user:pw@model.test/predict"}])
async def test_a_bad_config_is_refused_before_any_call(config):
    seen, connector = answering({"score": 0.5})

    with pytest.raises(ValueError):
        await connector.execute(CASE, config)
    assert seen == []


async def test_a_case_without_features_is_refused_before_any_call():
    seen, connector = answering({"score": 0.5})

    with pytest.raises(ValueError):
        await connector.execute(TestCase(id="c1", input={"x": 1}), {"url": URL})
    assert seen == []


async def test_a_config_error_names_the_offending_key():
    _, connector = answering({"score": 0.5})

    with pytest.raises(ValueError, match="auth_token_env"):
        await connector.execute(CASE, {"url": URL, "auth_token_env": "EVAL_TARGET_X"})
