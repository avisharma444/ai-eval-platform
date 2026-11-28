"""render.yaml (the Render Blueprint) deploys the bot and the evaluation backend as tested
here, and never holds a secret."""

import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SECRETS = {"OPENROUTER_API_KEY", "RAG_API_TOKEN", "DATABASE_URL", "EVAL_API_KEY",
           "EVAL_TARGET_RAG_BOT_TOKEN"}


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
                assert (var.get("sync") is False or var.get("generateValue") is True
                        or "fromService" in var), key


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


# -- the evaluation backend --------------------------------------------------------------


@pytest.fixture(scope="module")
def api(blueprint):
    [service] = [s for s in blueprint["services"] if s["name"] == "ai-eval-api"]
    return service


def test_the_backend_runs_migrations_then_serves_on_render_s_port(api):
    assert api["type"] == "web" and api["runtime"] == "python" and api["plan"] == "free"
    assert api["region"] == "oregon"  # next to the bot and the Neon database
    start = api["startCommand"]
    assert start.index("alembic upgrade head") < start.index("uvicorn")
    assert "--host 0.0.0.0" in start and "--port $PORT" in start
    assert "app.api.main:create_app" in start
    assert api["healthCheckPath"] == "/health"


def test_the_backend_gets_its_database_and_operator_key_without_them_in_the_file(api):
    variables = env(api)
    assert variables["DATABASE_URL"]["sync"] is False        # the Neon URL, set in Render
    assert variables["EVAL_API_KEY"]["generateValue"] is True


def test_the_backend_reads_the_bot_token_from_the_bot_and_may_send_it_only_to_the_bot(api, bot):
    variables = env(api)
    assert variables["EVAL_TARGET_RAG_BOT_TOKEN"]["fromService"] == {
        "type": "web", "name": bot["name"], "envVarKey": "RAG_API_TOKEN"}
    allowed = variables["EVAL_TARGET_RAG_BOT_TOKEN_URL"]["value"]
    assert allowed == f"https://{bot['name']}.onrender.com/"


def test_the_backend_paths_exist(api):
    package = re.search(r"pip install (\S+)", api["buildCommand"]).group(1)
    assert (ROOT / package / "pyproject.toml").is_file()
    workdir = re.search(r"cd (\S+) &&", api["startCommand"]).group(1)
    assert (ROOT / workdir / "alembic.ini").is_file()
    policies = ROOT / workdir / env(api)["EVAL_POLICIES_DIR"]["value"]
    assert any(policies.glob("*.yaml"))


# -- the dashboard (static site) -------------------------------------------------------


@pytest.fixture(scope="module")
def dashboard(blueprint):
    [service] = [s for s in blueprint["services"] if s["name"] == "ai-eval-dashboard"]
    return service


def test_the_dashboard_is_a_static_site_built_from_frontend(dashboard):
    assert dashboard["type"] == "web" and dashboard["runtime"] == "static"
    assert "plan" not in dashboard and "region" not in dashboard  # unsupported for static sites
    root = ROOT / dashboard["rootDir"]
    assert (root / "package.json").is_file() and (root / "package-lock.json").is_file()
    assert "npm ci" in dashboard["buildCommand"] and "npm run build" in dashboard["buildCommand"]
    assert dashboard["staticPublishPath"].strip("./") == "dist"
    assert "frontend/**" in dashboard["buildFilter"]["paths"]


def test_the_dashboard_s_node_version_is_pinned_for_render():
    meta = __import__("json").loads((ROOT / "frontend/package.json").read_text())
    assert meta["engines"]["node"].startswith(">=20") and "<" in meta["engines"]["node"]


def test_the_api_lets_browsers_call_it_and_still_needs_the_key_for_writes(api):
    variables = env(api)
    assert variables["EVAL_CORS_ORIGINS"]["value"] == "*"
    assert variables["EVAL_API_KEY"]["generateValue"] is True
