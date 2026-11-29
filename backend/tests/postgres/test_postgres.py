"""What SQLite cannot show, checked on a real PostgreSQL (Q-5).

Skipped unless TEST_DATABASE_URL points at a PostgreSQL database. The tests run in a
fresh schema that is dropped afterwards, so tables already in the database are never
touched. Use a direct (unpooled) connection string: the schema is selected through a
connection option that poolers such as Neon's do not pass on.

    TEST_DATABASE_URL=postgresql://... backend/.venv/bin/python -m pytest tests/postgres

The concurrency tests (AUD-002, ADR 0011) hold a transaction open in one session and
start the competing operation in another thread. They wait on PostgreSQL's own lock
table (`pg_blocking_pids`), never on a sleep, and fail if the second operation finishes
without waiting: that would mean nothing serialised the two.
"""

import os
import threading
import time
import uuid

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from app.api.main import create_app
from app.core.certification import CertificationPolicy, Gate
from app.core.hashing import dataset_checksum
from app.core.registry import PluginRegistry
from app.persistence.database import Base, make_engine, make_session_factory, normalize_url
from app.persistence.guards import ImmutableRecordError
from app.persistence.models import (
    DatasetVersion,
    ReviewStatus,
    RunStatus,
    TestCaseRecord,
    VersionStatus,
)
from app.services import datasets as ds
from app.services import runs
from app.services.errors import ConflictError, NotFoundError, StaleReviewError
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
    # lock_timeout: a test that deadlocks fails in seconds instead of hanging
    url = make_url(normalize_url(URL)).update_query_dict(
        {"options": f"-csearch_path={schema} -clock_timeout=20s"})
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
                    json={"reviewer": "Reviewer", "decision": "APPROVED",
                          "content_sha256": case["content_sha256"]}).raise_for_status()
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


# -- concurrency: review and publication integrity (AUD-001, AUD-002, ADR 0011) --------

APPROVED, REJECTED, UNREVIEWED = (ReviewStatus.APPROVED, ReviewStatus.REJECTED,
                                  ReviewStatus.UNREVIEWED)
PUBLISHED, DRAFT = VersionStatus.PUBLISHED, VersionStatus.DRAFT


@pytest.fixture(scope="module")
def factory(engine):
    return make_session_factory(engine)


def _pid(session) -> int:
    return session.execute(text("SELECT pg_backend_pid()")).scalar_one()


class Concurrent:
    """`operation(session)` in another thread and transaction; committed if it returns."""

    def __init__(self, factory, operation):
        self.outcome: dict = {}
        self._started = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(factory, operation),
                                       daemon=True)
        self.thread.start()
        assert self._started.wait(10), "the concurrent session did not start"

    def _run(self, factory, operation):
        with factory() as session:
            self.pid = _pid(session)
            self._started.set()
            try:
                operation(session)
                session.commit()
                self.outcome["committed"] = True
            except Exception as exc:  # handed to the test, which asserts on it
                session.rollback()
                self.outcome["error"] = exc

    def wait_until_blocked_by(self, engine, holder_pid: int, timeout: float = 10.0) -> None:
        deadline = time.monotonic() + timeout
        with engine.connect() as monitor:
            while time.monotonic() < deadline:
                blockers = monitor.execute(text("SELECT pg_blocking_pids(:pid)"),
                                           {"pid": self.pid}).scalar_one()
                monitor.commit()
                if holder_pid in blockers:
                    return
                if not self.thread.is_alive():
                    pytest.fail("the concurrent operation finished without waiting for the "
                                f"version lock, so nothing serialised it: {self.outcome}")
                time.sleep(0.005)  # poll interval only; the condition is the lock wait
        pytest.fail("the concurrent operation never waited for the version lock")

    def result(self, timeout: float = 20.0) -> dict:
        self.thread.join(timeout)
        assert not self.thread.is_alive(), "the concurrent operation is still waiting"
        return self.outcome


def _draft_with_cases(factory, n=2, approve=True) -> tuple[str, list[str]]:
    with factory.begin() as s:
        dataset = ds.create_dataset(s, name=unique("race"), plugin_id="lookup")
        version_id = dataset.versions[0].id
        cases = [ds.add_case(s, version_id, case_key=f"c{i}", input={"text": f"question {i}"},
                             expected={"answer": f"answer {i}"}) for i in range(n)]
    with factory.begin() as s:  # reviewed as a reviewer would: from the stored rows
        for case_id in [c.id for c in cases] if approve else []:
            case = ds.get_case(s, case_id)
            ds.review_case(s, case_id, reviewer="Reviewer", decision=APPROVED,
                           content_sha256=ds.content_digest(case))
    return version_id, [c.id for c in cases]


def _fresh_read(factory, version_id) -> dict:
    """What a new transaction sees. A published version must hold only approved cases
    and the checksum of exactly those cases; a draft has no checksum."""
    with factory() as s:
        version = s.get(DatasetVersion, version_id)
        cases = s.scalars(select(TestCaseRecord).where(TestCaseRecord.version_id == version_id)
                          .order_by(TestCaseRecord.position)).all()
        seen = {"status": version.status, "checksum": version.checksum,
                "cases": {c.case_key: (c.review_status, c.input["text"]) for c in cases},
                "computed": dataset_checksum(ds.to_core_case(c) for c in cases)}
    if seen["status"] is PUBLISHED:
        assert all(status is APPROVED for status, _ in seen["cases"].values()), seen
        assert seen["checksum"] == seen["computed"], seen
    else:
        assert seen["checksum"] is None, seen
    return seen


CHANGES = {
    "edit": lambda s, version_id, case_id: ds.update_case(
        s, case_id, input={"text": "changed concurrently"}),
    "add": lambda s, version_id, case_id: ds.add_case(
        s, version_id, case_key="late", input={"text": "added concurrently"}),
    "delete": lambda s, version_id, case_id: ds.delete_case(s, case_id),
    "reject": lambda s, version_id, case_id: ds.review_case(
        s, case_id, reviewer="Reviewer", decision=REJECTED, note="rejected concurrently",
        content_sha256=ds.content_digest(ds.get_case(s, case_id))),
}


def _expect_after_change_then_publish(seen, change):
    """The publish judged the stored cases after the change: only a delete can publish."""
    if change == "delete":
        assert seen["status"] is PUBLISHED
        assert seen["cases"] == {"c1": (APPROVED, "question 1")}
    else:
        assert seen["status"] is DRAFT
        expected_c0 = {"edit": (UNREVIEWED, "changed concurrently"),
                       "add": (APPROVED, "question 0"),
                       "reject": (REJECTED, "question 0")}[change]
        assert seen["cases"]["c0"] == expected_c0


@pytest.mark.parametrize("change", CHANGES)
def test_a_change_committed_before_the_publish_is_seen_by_a_publisher_that_loaded_earlier(
        factory, change):
    """The AUD-002 interleaving: the publisher loads approved cases, then another
    transaction commits a change, then the publisher publishes."""
    version_id, case_ids = _draft_with_cases(factory)
    with factory() as publisher:
        # the version and its cases are held, as a caller that showed them would:
        # otherwise the weakly referencing identity map may drop them, and a later
        # query happens to build fresh objects
        version = ds.get_version(publisher, version_id)
        loaded = list(version.cases)
        assert all(c.review_status is APPROVED for c in loaded)  # cached
        with factory.begin() as other:
            CHANGES[change](other, version_id, case_ids[0])

        if change == "delete":
            ds.publish(publisher, version_id, publisher="Reviewer")
            publisher.commit()
        else:
            with pytest.raises(ConflictError, match="cannot publish"):
                ds.publish(publisher, version_id, publisher="Reviewer")
            publisher.rollback()

    _expect_after_change_then_publish(_fresh_read(factory, version_id), change)


@pytest.mark.parametrize("change", CHANGES)
def test_a_change_during_a_publish_waits_and_is_then_refused(factory, engine, change):
    version_id, case_ids = _draft_with_cases(factory)
    before = _fresh_read(factory, version_id)
    with factory() as publisher:
        holder = _pid(publisher)
        ds.publish(publisher, version_id, publisher="Reviewer")  # holds the lock
        changer = Concurrent(factory,
                             lambda s: CHANGES[change](s, version_id, case_ids[0]))
        changer.wait_until_blocked_by(engine, holder)
        publisher.commit()

    error = changer.result().get("error")
    assert type(error) is ConflictError and "published" in str(error), repr(error)
    after = _fresh_read(factory, version_id)
    assert after["status"] is PUBLISHED
    assert after["cases"] == before["cases"] and after["checksum"] == before["computed"]


@pytest.mark.parametrize("change", CHANGES)
def test_a_publish_during_a_change_waits_and_then_judges_the_stored_cases(factory, engine,
                                                                          change):
    version_id, case_ids = _draft_with_cases(factory)
    with factory() as changer:
        holder = _pid(changer)
        CHANGES[change](changer, version_id, case_ids[0])  # holds the lock
        publisher = Concurrent(factory,
                               lambda s: ds.publish(s, version_id, publisher="Reviewer"))
        publisher.wait_until_blocked_by(engine, holder)
        changer.commit()

    outcome = publisher.result()
    if change == "delete":
        assert outcome == {"committed": True}
    else:
        error = outcome.get("error")
        assert type(error) is ConflictError and "cannot publish" in str(error), repr(error)
    _expect_after_change_then_publish(_fresh_read(factory, version_id), change)


def test_a_review_during_an_edit_waits_and_is_then_refused_as_stale(factory, engine):
    version_id, [case_id] = _draft_with_cases(factory, n=1, approve=False)
    with factory() as s:
        seen = ds.content_digest(ds.get_case(s, case_id))  # what the reviewer was shown
    with factory() as editor:
        holder = _pid(editor)
        edited = ds.update_case(editor, case_id, input={"text": "edited during the review"})
        reviewer = Concurrent(factory, lambda s: ds.review_case(
            s, case_id, reviewer="Reviewer", decision=APPROVED, content_sha256=seen))
        reviewer.wait_until_blocked_by(engine, holder)
        editor.commit()
        current = ds.content_digest(edited)

    error = reviewer.result().get("error")
    assert isinstance(error, StaleReviewError), repr(error)
    assert error.current_sha256 == current != seen
    assert _fresh_read(factory, version_id)["cases"] == {
        "c0": (UNREVIEWED, "edited during the review")}


def test_an_edit_during_a_review_waits_and_then_clears_the_approval(factory, engine):
    version_id, [case_id] = _draft_with_cases(factory, n=1, approve=False)
    with factory() as reviewer:
        holder = _pid(reviewer)
        case = ds.get_case(reviewer, case_id)
        ds.review_case(reviewer, case_id, reviewer="Reviewer", decision=APPROVED,
                       content_sha256=ds.content_digest(case))  # holds the lock
        editor = Concurrent(factory, lambda s: ds.update_case(
            s, case_id, input={"text": "edited during the review"}))
        editor.wait_until_blocked_by(engine, holder)
        reviewer.commit()

    assert editor.result() == {"committed": True}
    assert _fresh_read(factory, version_id)["cases"] == {
        "c0": (UNREVIEWED, "edited during the review")}
    with factory() as s:
        assert ds.get_case(s, case_id).reviewed_by is None


def test_a_review_during_a_delete_waits_and_then_finds_no_case(factory, engine):
    version_id, [case_id] = _draft_with_cases(factory, n=1, approve=False)
    with factory() as s:
        seen = ds.content_digest(ds.get_case(s, case_id))
    with factory() as deleter:
        holder = _pid(deleter)
        ds.delete_case(deleter, case_id)  # holds the lock
        reviewer = Concurrent(factory, lambda s: ds.review_case(
            s, case_id, reviewer="Reviewer", decision=APPROVED, content_sha256=seen))
        reviewer.wait_until_blocked_by(engine, holder)
        deleter.commit()

    error = reviewer.result().get("error")
    assert type(error) is NotFoundError, repr(error)
    assert _fresh_read(factory, version_id)["cases"] == {}


def test_the_case_digest_survives_the_jsonb_round_trip(client, engine):
    """JSONB rewrites some numbers (1e20 comes back as the integer 100000000000000000000)
    and reorders keys, so every reply computes the digest from the stored row."""
    dataset = client.post("/datasets", headers=AUTH,
                          json={"name": unique("jsonb"), "plugin_id": "lookup"}).json()
    version_id = dataset["versions"][0]["id"]
    awkward = {"text": "ünïcödé ✓ 漢字", "big": 1e20, "one": 1.0, "tiny": 1e-7,
               "nested": {"z": [1, 2.5, None, True], "a": "x"}}
    [added] = client.post(f"/versions/{version_id}/cases", headers=AUTH, json={
        "cases": [{"case_key": "j1", "input": awkward, "expected": {"answer": "x"}}]}).json()
    listed = client.get(f"/versions/{version_id}").json()["cases"][0]
    assert added["content_sha256"] == listed["content_sha256"]
    assert listed["input"]["big"] == 10**20  # what JSONB gave back

    edited = client.patch(f"/cases/{added['id']}", headers=AUTH,
                          json={"metadata": {"weight": 1e20}}).json()
    assert edited["content_sha256"] == \
        client.get(f"/versions/{version_id}").json()["cases"][0]["content_sha256"]
    stale = client.post(f"/cases/{added['id']}/review", headers=AUTH, json={
        "reviewer": "Reviewer", "decision": "APPROVED",
        "content_sha256": added["content_sha256"]})
    assert stale.status_code == 409
    assert stale.json()["content_sha256"] == edited["content_sha256"]

    reviewed = client.post(f"/cases/{added['id']}/review", headers=AUTH, json={
        "reviewer": "Reviewer", "decision": "APPROVED",
        "content_sha256": edited["content_sha256"]})
    assert reviewed.status_code == 200, reviewed.text
    published = client.post(f"/versions/{version_id}/publish", headers=AUTH,
                            json={"publisher": "Reviewer"}).json()
    with make_session_factory(engine)() as s:
        cases, checksum = ds.cases_for_run(s, version_id)
    assert published["checksum"] == checksum == dataset_checksum(cases)
