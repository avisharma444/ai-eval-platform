"""A small fixture classifier and a synthetic tabular test set (ADR 0004).

The model is a fixed logistic score over two numeric features. It is served by an
in-process HTTP handler, so the classifier plugin is exercised through its real HTTP
connector with no network. The data is synthetic and seeded.
"""

from __future__ import annotations

import json
import math
import random

import httpx

URL = "http://model.test/predict"


def score(features: dict) -> float:
    """P(label = 1) under the fixture model."""
    z = 1.6 * features["income"] - 1.2 * features["debt"]
    return 1 / (1 + math.exp(-z))


def cases(n: int = 40, *, seed: int = 11, skew: float = 0.0) -> list[dict]:
    """Synthetic applicants in two groups, labelled by sampling the model's own
    probability, so the model ranks them well but not perfectly.

    `skew` lowers group 'b's incomes. A model that scores income then selects group 'b'
    less often, which the fairness check should catch. The group is case metadata: it
    is never sent to the model.
    """
    rng = random.Random(seed)
    out = []
    for i in range(n):
        group = "a" if i % 2 == 0 else "b"
        features = {"income": round(rng.gauss(0, 1) - (skew if group == "b" else 0.0), 4),
                    "debt": round(rng.gauss(0, 1), 4)}
        label = 1 if rng.random() < score(features) else 0
        out.append({"case_key": f"c{i:02d}", "input": {"features": features},
                    "expected": {"label": label}, "metadata": {"group": group}})
    return out


def transport(model=score, *, fail_when=lambda features: False) -> httpx.MockTransport:
    """The fixture model behind POST /predict {"features": {...}} -> {"score": p}.
    `fail_when(features)` makes the endpoint answer 500 for chosen cases."""
    def handle(request: httpx.Request) -> httpx.Response:
        if request.method != "POST" or request.url.path != "/predict":
            return httpx.Response(404)
        features = json.loads(request.content)["features"]
        if fail_when(features):
            return httpx.Response(500, json={"detail": "model crashed"})
        return httpx.Response(200, json={"score": model(features)})

    return httpx.MockTransport(handle)
