"""What SQLite cannot show, checked on a real PostgreSQL (Q-5).

Skipped unless TEST_DATABASE_URL points at a PostgreSQL database. The tests run in a
fresh schema that is dropped afterwards, so tables already in the database are never
touched. Use a direct (unpooled) connection string: the schema is selected through a
connection option that poolers such as Neon's do not pass on.

    TEST_DATABASE_URL=postgresql://... backend/.venv/bin/python -m pytest tests/postgres
"""

import os
import uuid

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from app.api.main import create_app
from app.core.certification import CertificationPolicy, Gate
from app.core.registry import PluginRegistry
from app.persistence.database import Base, make_engine, make_session_factory, normalize_url
from app.persistence.guards import ImmutableRecordError
from app.persistence.models import DatasetVersion, RunStatus, TestCaseRecord, VersionStatus
from app.services import runs
from tests.fixtures.lookup_plugin import ANSWERS, QA, WELL_BEHAVED, LookupPlugin

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL.startswith(("postgres://", "postgresql")),
                                reason="set TEST_DATABASE_URL to a PostgreSQL database")

KEY = "operator-key-0000-not-a-real-secret"
AUTH = {"Authorization": f"Bearer {KEY}"}
POLICY = CertificationPolicy(name="lookup-release", version="1",
                             gates=[Gate(metric="exact_match", min=0.9)])
BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _alembic(url: str) -> Config:
    config = Config(os.path.join(BACKEND, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(BACKEND, "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))  # configparser escaping
    config.attributes["configure_logger"] = False
    return config


def _fresh_schema():
    schema = f"eval_test_{uuid.uuid4().hex[:10]}"
    admin = make_engine(URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(normalize_url(URL)).update_query_dict(
        {"options": f"-csearch_path={schema}"})
    return admin, schema, url.render_as_string(hide_password=False)


def _drop(admin, schema):
    with admin.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    admin.dispose()


@pytest.fixture(scope="module")
def engine():
    """A fresh schema, built by the migrations (not by create_all)."""
    admin, schema, url = _fresh_schema()
    try:
        command.upgrade(_alembic(url), "head")
        engine = make_engine(url)
        yield engine
        engine.dispose()
    finally:
        _drop(admin, schema)


@pytest.fixture(scope="module")
def client(engine):
    registry = PluginRegistry()
    registry.register(LookupPlugin())
    app = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY},
                     api_key=KEY)
    with TestClient(app) as client:
        client.registry = registry
        yield client


def unique(name: str) -> str:
    return f"{name}-{uuid.uuid4().hex[:6]}"


def published_version(client, cases) -> str:
    dataset = client.post("/datasets", headers=AUTH,
                          json={"name": unique("set"), "plugin_id": "lookup"}).json()
    version_id = dataset["versions"][0]["id"]
    added = client.post(f"/versions/{version_id}/cases", headers=AUTH, json={"cases": cases})
    assert added.status_code == 201, added.text
    for case in added.json():
        client.post(f"/cases/{case['id']}/review", headers=AUTH,
                    json={"reviewer": "Reviewer", "decision": "APPROVED"}).raise_for_status()
    published = client.post(f"/versions/{version_id}/publish", headers=AUTH,
                            json={"publisher": "Reviewer"})
    assert published.status_code == 200, published.text
    return version_id


def application(client, **config) -> str:
    response = client.post("/applications", headers=AUTH, json={
        "name": unique("target"), "plugin_id": "lookup", "connector_id": "lookup",
        "connector_config": {"answers": ANSWERS, **config}, "check_ids": WELL_BEHAVED})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def start(client, version_id, app_id, seed=7):
    return client.post("/runs", headers=AUTH, json={
        "application_id": app_id, "dataset_version_id": version_id,
        "policy": "lookup-release", "seed": seed})


QA_CASES = [{"case_key": f"c{i:02d}", "input": {"text": q}, "expected": {"answer": a}}
            for i, (q, a) in enumerate(QA)]


# -- schema --------------------------------------------------------------------------


def test_the_migrations_build_exactly_the_models_schema_on_postgres(engine):
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def test_the_migrations_downgrade_cleanly_on_postgres():
    admin, schema, url = _fresh_schema()
    try:
        command.upgrade(_alembic(url), "head")
        command.downgrade(_alembic(url), "base")
        engine = make_engine(url)
        remaining = set(inspect(engine).get_table_names()) - {"alembic_version"}
        engine.dispose()
        assert remaining == set()
    finally:
        _drop(admin, schema)


def test_postgres_itself_allows_only_one_draft_per_dataset(client, engine):
    dataset = client.post("/datasets", headers=AUTH,
                          json={"name": unique("drafts"), "plugin_id": "lookup"}).json()
    with make_session_factory(engine)() as session:
        session.add(DatasetVersion(dataset_id=dataset["id"], number=2,
                                   status=VersionStatus.DRAFT))
        with pytest.raises(IntegrityError):
            session.flush()


# -- the dataset lifecycle -----------------------------------------------------------


def test_published_cases_cannot_change_through_the_orm_on_postgres(client, engine):
    version_id = published_version(client, QA_CASES[:2])
    with make_session_factory(engine)() as session:
        case = session.query(TestCaseRecord).filter_by(version_id=version_id).first()
        case.input = {"text": "changed"}
        with pytest.raises(ImmutableRecordError):
            session.flush()


def test_jsonb_tampering_by_raw_sql_fails_the_run_before_any_call(client, engine):
    version_id = published_version(client, QA_CASES)
    app_id = application(client)
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE test_cases SET input = jsonb_set(input::jsonb, '{text}', '\"tampered\"') "
            "WHERE version_id = :v AND case_key = 'c00'"), {"v": version_id})

    run = client.get(f"/runs/{start(client, version_id, app_id).json()['id']}").json()

    assert run["status"] == "FAILED"
    assert "checksum mismatch" in run["failure_reason"]
    assert run["exit_code"] == 1


# -- runs ----------------------------------------------------------------------------


def test_a_full_run_is_stored_and_reported_on_postgres(client):
    cases = [*QA_CASES,
             {"case_key": "uni", "input": {"text": "ünïcödé ✓"}, "expected": {"answer": "ok"}}]
    version_id = published_version(client, cases)
    app_id = application(client, crash_on=[QA[4][0]],
                         answers={**ANSWERS, "ünïcödé ✓": "ok — ✓ 漢字"})

    run = client.get(f"/runs/{start(client, version_id, app_id).json()['id']}").json()
    report = client.get(f"/runs/{run['id']}/report").json()

    assert run["status"] == "COMPLETED"
    assert report["decision"]["status"] == "NOT_CERTIFIED"  # the crash is an error
    errors = [f for f in report["failures"] if f["verdict"] == "ERROR"]
    assert {f["case_key"] for f in errors} == {"c04"}
    observation = client.get(f"/runs/{run['id']}/observations/uni").json()
    assert observation["payload"] == {"answer": "ok — ✓ 漢字"}  # JSONB round trip


def test_insufficient_evidence_is_stored_on_postgres(client):
    """`INSUFFICIENT_EVIDENCE` (21 characters) in the metric and gate columns."""
    version_id = published_version(client, [
        {"case_key": "open1", "input": {"text": "open question 1"}},
        {"case_key": "open2", "input": {"text": "open question 2"}}])
    run_id = start(client, version_id, application(client)).json()["id"]

    run = client.get(f"/runs/{run_id}").json()

    exact = next(m for m in run["metrics"] if m["metric_id"] == "exact_match")
    assert exact["status"] == "INSUFFICIENT_EVIDENCE"
    assert run["decision"]["gates"][0]["status"] == "INSUFFICIENT_EVIDENCE"


def test_the_largest_seed_fits_the_postgres_column(client):
    version_id = published_version(client, QA_CASES[:2])

    response = start(client, version_id, application(client), seed=2**31 - 1)

    assert response.status_code == 202
    assert client.get(f"/runs/{response.json()['id']}").json()["seed"] == 2**31 - 1


def test_restart_recovery_on_postgres(client, engine):
    version_id = published_version(client, QA_CASES[:2])
    app_id = application(client)
    factory = make_session_factory(engine)
    with factory() as session:
        run = runs.create_run(session, client.registry, application_id=app_id,
                              dataset_version_id=version_id, policy=POLICY)
        run.status = RunStatus.RUNNING
        session.commit()
        run_id = run.id
        assert run_id in runs.recover_interrupted_runs(session)
        session.commit()
        assert runs.get_run(session, run_id).status is RunStatus.INTERRUPTED
