"""Register the B and C demo endpoints on an existing evaluation API."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
VALIDATION_SCORES = ROOT / "applications/credit_demo/artifacts/validation_scores.json"


def target_origin(value: str) -> str:
    parts = urlsplit(value)
    if (
        not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or (parts.scheme != "https" and not (
            parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1", "::1"}
        ))
    ):
        raise argparse.ArgumentTypeError("use an HTTPS origin or a local HTTP origin")
    return value.rstrip("/")


def configurations(origin: str, references: dict[str, list[float]]) -> list[dict]:
    warmup_url = f"{origin}/health"
    chat = {
        "name": "scope-faq-v1",
        "plugin_id": "conversation",
        "connector_id": "openai-chat",
        "connector_config": {
            "url": f"{origin}/v1/chat/completions",
            "model": "scope-faq-v1",
            "simulator_seed": 42,
            "timeout_s": 25,
            "auth_token_env": "EVAL_TARGET_CONVERSATION_TOKEN",
        },
        "check_ids": [
            "goal_completion", "over_refusal", "under_refusal", "ttft_p50_ms", "ttft_p95_ms",
        ],
        "check_config": {},
        "warmup_url": warmup_url,
        "description": "Synthetic banking FAQ with seeded scripted conversations.",
    }
    models = [
        {
            "name": f"german-credit-{name}",
            "plugin_id": "classifier",
            "connector_id": "http-prediction",
            "connector_config": {"url": f"{origin}/predict/{name}"},
            "check_ids": [
                "accuracy", "accuracy_bootstrap", "auc", "f1", "brier_score",
                "selection_rate_ratio", "equal_opportunity_gap", "psi",
            ],
            "check_config": {
                "auc": {"min": 0.65},
                "selection_rate_ratio": {"sensitive_attribute": "age_group", "min": 0.70},
                "equal_opportunity_gap": {"sensitive_attribute": "age_group"},
                "psi": {"reference_scores": references[name]},
            },
            "warmup_url": warmup_url,
            "description": "Historical German Credit benchmark, positive label means good credit.",
        }
        for name in ("logistic", "forest")
    ]
    return [chat, *models]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", type=target_origin, default="http://127.0.0.1:8000")
    parser.add_argument("--target", type=target_origin, required=True)
    args = parser.parse_args()
    registrations = configurations(args.target, json.loads(VALIDATION_SCORES.read_text()))
    key = os.environ.get("EVAL_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    with httpx.Client(base_url=args.api, headers=headers, timeout=60, trust_env=False) as client:
        response = client.get("/applications")
        response.raise_for_status()
        existing = {item["name"]: item for item in response.json()}
        for config in registrations:
            name = config["name"]
            if name in existing:
                item = existing[name]
                if any(item.get(field) != value for field, value in config.items()):
                    raise SystemExit(f"{name} is registered with different settings")
            else:
                response = client.post("/applications", json=config)
                if response.status_code != 201:
                    raise SystemExit(f"{name}: HTTP {response.status_code}: {response.text}")
                item = response.json()
            print(f"{name} {item['id']}")


if __name__ == "__main__":
    main()
