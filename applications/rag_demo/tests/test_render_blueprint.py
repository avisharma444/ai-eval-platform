"""render.yaml (the Render Blueprint) deploys the bot as tested here and never holds a secret."""

import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SECRETS = {"OPENROUTER_API_KEY", "RAG_API_TOKEN", "DATABASE_URL"}


@pytest.fixture(scope="module")
def blueprint():
    return yaml.safe_load((ROOT / "render.yaml").read_text())


@pytest.fixture(scope="module")
def bot(blueprint):
    [service] = [s for s in blueprint["services"] if s["name"] == "clef-rag-bot"]
    return service


def env(service):
    return {v["key"]: v for v in service.get("envVars", [])}


def test_no_secret_is_written_into_the_blueprint(blueprint):
    for service in blueprint["services"]:
        for key, var in env(service).items():
            if key in SECRETS:
                assert "value" not in var, f"{service['name']}: {key} has a literal value"
                assert var.get("sync") is False or var.get("generateValue") is True, key


def test_the_bot_with_an_llm_key_always_requires_a_generated_token(bot):
    variables = env(bot)

    assert variables["RAG_GENERATOR"]["value"] == "llm"
    assert variables["OPENROUTER_API_KEY"]["sync"] is False      # typed into Render, once
    assert variables["RAG_API_TOKEN"]["generateValue"] is True   # random, made by Render


def test_the_bot_runs_on_the_free_plan_and_binds_render_s_port(bot):
    assert bot["type"] == "web" and bot["runtime"] == "python" and bot["plan"] == "free"
    assert "--host 0.0.0.0" in bot["startCommand"] and "--port $PORT" in bot["startCommand"]
    assert "rag_demo.app:create_app" in bot["startCommand"]
    assert bot["healthCheckPath"] == "/health"


def test_paths_in_the_blueprint_exist_in_the_repo(bot):
    package = re.search(r"pip install (\S+)", bot["buildCommand"]).group(1)
    assert (ROOT / package / "pyproject.toml").is_file()
    assert (ROOT / env(bot)["RAG_CORPUS_DIR"]["value"] / "manifest.json").is_file()


def test_the_pinned_python_satisfies_both_packages():
    pinned = (ROOT / ".python-version").read_text().strip()
    assert re.fullmatch(r"3\.\d+", pinned)
    for package in ("backend", "applications/rag_demo"):
        meta = tomllib.loads((ROOT / package / "pyproject.toml").read_text())
        minimum = meta["project"]["requires-python"].removeprefix(">=")
        assert tuple(map(int, pinned.split("."))) >= tuple(map(int, minimum.split("."))), package
