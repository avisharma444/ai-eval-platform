from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_the_new_render_target_reuses_the_provider_key_without_a_literal_secret():
    blueprint = yaml.safe_load((ROOT / "render.yaml").read_text())
    services = {service["name"]: service for service in blueprint["services"]}
    target = services["ai-eval-pattern-targets"]
    env = {entry["key"]: entry for entry in target["envVars"]}
    assert target["plan"] == "free"
    assert target["healthCheckPath"] == "/health"
    assert env["OPENROUTER_API_KEY"]["fromService"] == {
        "type": "web", "name": "clef-rag-bot", "envVarKey": "OPENROUTER_API_KEY",
    }
    assert env["CONVERSATION_API_TOKEN"] == {
        "key": "CONVERSATION_API_TOKEN", "generateValue": True,
    }
    evaluator_env = {entry["key"]: entry for entry in services["ai-eval-api"]["envVars"]}
    assert evaluator_env["EVAL_TARGET_CONVERSATION_TOKEN"]["fromService"] == {
        "type": "web", "name": target["name"], "envVarKey": "CONVERSATION_API_TOKEN",
    }
    assert evaluator_env["EVAL_TARGET_CONVERSATION_TOKEN_URL"]["value"] == (
        "https://ai-eval-pattern-targets.onrender.com/v1/chat/completions"
    )
