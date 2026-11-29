"""The REST API: the dataset lifecycle and runs over HTTP, with an operator key on every
write. Reads stay open so a reviewer can follow a report without an account."""

import hashlib
import json
import os

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.certification import CertificationPolicy, Gate
from app.core.registry import PluginRegistry
from app.persistence.database import Base, make_engine, make_session_factory
from app.persistence.models import RunStatus
from app.services import runs
from tests.fixtures.lookup_plugin import ANSWERS, QA, WELL_BEHAVED, LookupPlugin

KEY = "operator-key-0000-not-a-real-secret"
AUTH = {"Authorization": f"Bearer {KEY}"}
POLICY = CertificationPolicy(name="lookup-release", version="1",
                             gates=[Gate(metric="exact_match", min=0.9)])


@pytest.fixture
def engine():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def registry():
    registry = PluginRegistry()
    registry.register(LookupPlugin())
    return registry


@pytest.fixture
def client(engine, registry):
    app = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY},
                     api_key=KEY)
    with TestClient(app) as client:
        yield client


def published_version(client, cases=QA) -> str:
    dataset = client.post("/datasets", json={"name": "lookup-set", "plugin_id": "lookup"},
                          headers=AUTH).json()
    version_id = dataset["versions"][0]["id"]
    added = client.post(f"/versions/{version_id}/cases", headers=AUTH, json={
        "origin": "GENERATED", "generator": {"model": "claude-opus-5-5"},
        "cases": [{"case_key": f"c{i:02d}", "input": {"text": q}, "expected": {"answer": a}}
                  for i, (q, a) in enumerate(cases)]})
    assert added.status_code == 201
    for case in added.json():
        reviewed = review(client, case)
        assert reviewed.status_code == 200
    published = client.post(f"/versions/{version_id}/publish", headers=AUTH,
                            json={"publisher": "Avi"})
    assert published.status_code == 200, published.text
    return version_id


def review(client, case, decision="APPROVED", *, digest=None, note=None):
    """Review `case` as shown in an earlier reply, echoing its digest unless told otherwise."""
    return client.post(f"/cases/{case['id']}/review", headers=AUTH, json={
        "reviewer": "Avi", "decision": decision, "note": note,
        "content_sha256": case["content_sha256"] if digest is None else digest})


def draft_case(client, case_input=None) -> tuple[str, dict]:
    dataset = client.post("/datasets", json={"name": "d", "plugin_id": "lookup"},
                          headers=AUTH).json()
    version_id = dataset["versions"][0]["id"]
    [case] = client.post(f"/versions/{version_id}/cases", headers=AUTH, json={"cases": [
        {"case_key": "c00", "input": case_input or {"text": "x"}}]}).json()
    return version_id, case


def digest_of(case: dict) -> str:
    """The case digest, computed here independently of the service: SHA-256 of canonical
    JSON (sorted keys, no whitespace) of {id, input, expected, metadata}."""
    content = {"id": case["case_key"], "input": case["input"], "expected": case["expected"],
               "metadata": case["metadata"]}
    text = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def application(client, answers=ANSWERS, name="lookup-target") -> str:
    response = client.post("/applications", headers=AUTH, json={
        "name": name, "plugin_id": "lookup", "connector_id": "lookup",
        "connector_config": {"answers": answers}, "check_ids": WELL_BEHAVED})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def start_run(client, version_id, app_id, policy="lookup-release"):
    return client.post("/runs", headers=AUTH, json={
        "application_id": app_id, "dataset_version_id": version_id, "policy": policy,
        "seed": 7})


# -- the whole flow -----------------------------------------------------------------


def test_review_publish_run_and_certify_over_http(client):
    version_id = published_version(client)
    app_id = application(client)

    started = start_run(client, version_id, app_id)

    assert started.status_code == 202
    assert started.json()["status"] == "QUEUED"
    run = client.get(f"/runs/{started.json()['id']}").json()  # the background run has finished
    assert run["status"] == "COMPLETED"
    assert run["decision"]["status"] == "CERTIFIED"
    assert run["decision"]["exit_code"] == 0
    assert run["policy"] == {"name": "lookup-release", "version": "1",
                             "checksum": POLICY.checksum, "scope": None}
    assert run["dataset"]["checksum"].startswith("sha256:")
    assert {m["metric_id"] for m in run["metrics"]} >= {"exact_match", "latency_p95_ms"}


def test_a_failing_case_is_two_clicks_from_the_report(client):
    """R-12: report -> failing case with its reason -> the observation behind it."""
    version_id = published_version(client)
    app_id = application(client, answers={**ANSWERS, QA[2][0]: "wrong", QA[7][0]: "wrong"})
    run_id = start_run(client, version_id, app_id).json()["id"]

    report = client.get(f"/runs/{run_id}/report").json()

    assert report["decision"]["status"] == "NOT_CERTIFIED"
    assert report["decision"]["exit_code"] == 1
    failing = {(f["case_key"], f["check_id"]) for f in report["failures"]}
    assert ("c02", "exact_match") in failing and ("c07", "exact_match") in failing
    first = next(f for f in report["failures"] if f["case_key"] == "c02")
    assert "expected 'answer number 2', got 'wrong'" in first["reason"]
    observation = client.get(first["observation_url"])  # the second click
    assert observation.status_code == 200
    assert observation.json()["payload"] == {"answer": "wrong"}
    assert observation.json()["case_key"] == "c02"


def test_a_crashed_case_is_in_the_report_as_an_error_with_its_cause(client):
    version_id = published_version(client)
    response = client.post("/applications", headers=AUTH, json={
        "name": "crashy", "plugin_id": "lookup", "connector_id": "lookup",
        "connector_config": {"answers": ANSWERS, "crash_on": [QA[4][0]]},
        "check_ids": WELL_BEHAVED})
    run_id = start_run(client, version_id, response.json()["id"]).json()["id"]

    report = client.get(f"/runs/{run_id}/report").json()

    errors = [f for f in report["failures"] if f["verdict"] == "ERROR"]
    assert {f["case_key"] for f in errors} == {"c04"}
    assert report["verdict_counts"]["ERROR"] == len(errors)
    observation = client.get(errors[0]["observation_url"]).json()
    assert observation["payload"] is None
    assert "simulated target crash" in observation["error"]
    assert report["decision"]["status"] == "NOT_CERTIFIED"


def test_results_can_be_filtered_by_verdict_and_check(client):
    version_id = published_version(client)
    app_id = application(client, answers={**ANSWERS, QA[2][0]: "wrong"})
    run_id = start_run(client, version_id, app_id).json()["id"]

    failed = client.get(f"/runs/{run_id}/results", params={"verdict": "FAIL",
                                                           "check_id": "exact_match"}).json()

    assert [(r["case_key"], r["verdict"]) for r in failed] == [("c02", "FAIL")]


# -- the dataset lifecycle over HTTP ------------------------------------------------


def test_publishing_with_unreviewed_cases_is_refused_naming_them(client):
    dataset = client.post("/datasets", json={"name": "d", "plugin_id": "lookup"},
                          headers=AUTH).json()
    version_id = dataset["versions"][0]["id"]
    client.post(f"/versions/{version_id}/cases", headers=AUTH,
                json={"cases": [{"case_key": "c00", "input": {"text": "x"}}]})

    response = client.post(f"/versions/{version_id}/publish", headers=AUTH,
                           json={"publisher": "Avi"})

    assert response.status_code == 409
    assert "c00" in response.json()["detail"] and "unreviewed" in response.json()["detail"]


def test_generated_cases_must_name_their_generator_model(client):
    dataset = client.post("/datasets", json={"name": "d", "plugin_id": "lookup"},
                          headers=AUTH).json()
    response = client.post(f"/versions/{dataset['versions'][0]['id']}/cases", headers=AUTH,
                           json={"origin": "GENERATED",
                                 "cases": [{"case_key": "c00", "input": {"text": "x"}}]})

    assert response.status_code == 422
    assert "generator model" in response.json()["detail"]


def test_editing_a_case_clears_its_review(client):
    dataset = client.post("/datasets", json={"name": "d", "plugin_id": "lookup"},
                          headers=AUTH).json()
    version_id = dataset["versions"][0]["id"]
    [case] = client.post(f"/versions/{version_id}/cases", headers=AUTH,
                         json={"cases": [{"case_key": "c00", "input": {"text": "x"}}]}).json()
    assert review(client, case).status_code == 200

    edited = client.patch(f"/cases/{case['id']}", headers=AUTH, json={"input": {"text": "y"}})

    assert edited.status_code == 200
    assert edited.json()["review"]["status"] == "UNREVIEWED"


def test_a_published_version_refuses_changes(client):
    version_id = published_version(client)
    version = client.get(f"/versions/{version_id}").json()
    case_id = version["cases"][0]["id"]

    assert client.patch(f"/cases/{case_id}", headers=AUTH,
                        json={"input": {"text": "y"}}).status_code == 409
    assert client.delete(f"/cases/{case_id}", headers=AUTH).status_code == 409
    assert client.post(f"/versions/{version_id}/cases", headers=AUTH, json={
        "cases": [{"case_key": "new", "input": {"text": "z"}}]}).status_code == 409


def test_a_new_draft_copies_the_published_version(client):
    version_id = published_version(client)
    dataset_id = client.get(f"/versions/{version_id}").json()["dataset_id"]

    draft = client.post(f"/datasets/{dataset_id}/drafts", headers=AUTH)

    assert draft.status_code == 201
    assert draft.json()["number"] == 2 and draft.json()["status"] == "DRAFT"
    assert len(client.get(f"/versions/{draft.json()['id']}").json()["cases"]) == len(QA)


# -- a review names the content it reviewed (AUD-001, ADR 0011) ----------------------


def test_every_case_read_carries_the_digest_of_its_stored_content(client):
    version_id, added = draft_case(client, {"text": "ünïcödé ✓", "n": 1.5})
    listed = client.get(f"/versions/{version_id}").json()["cases"][0]
    edited = client.patch(f"/cases/{added['id']}", headers=AUTH,
                          json={"metadata": {"kind": "edited"}}).json()
    reviewed = review(client, edited).json()

    assert added["content_sha256"] == listed["content_sha256"] == digest_of(listed)
    assert edited["content_sha256"] == reviewed["content_sha256"] == digest_of(edited)
    assert edited["content_sha256"] != added["content_sha256"]


@pytest.mark.parametrize("body", [{}, {"content_sha256": None}, {"content_sha256": ""},
                                  {"content_sha256": "  "}],
                         ids=["missing", "null", "empty", "blank"])
def test_a_review_without_the_digest_is_428_and_records_nothing(client, body):
    version_id, case = draft_case(client)

    response = client.post(f"/cases/{case['id']}/review", headers=AUTH,
                           json={"reviewer": "Avi", "decision": "APPROVED", **body})

    assert response.status_code == 428
    assert "content_sha256" in response.json()["detail"]
    assert client.get(f"/versions/{version_id}").json()["cases"][0]["review"]["status"] == \
        "UNREVIEWED"


@pytest.mark.parametrize("decision", ["APPROVED", "REJECTED"])
def test_a_stale_review_is_409_with_the_current_digest_and_a_fresh_one_is_recorded(client,
                                                                                   decision):
    version_id, _ = draft_case(client)
    stale = client.get(f"/versions/{version_id}").json()["cases"][0]  # the reviewer's view
    edited = client.patch(f"/cases/{stale['id']}", headers=AUTH,
                          json={"input": {"text": "edited meanwhile"}}).json()

    refused = review(client, stale, decision, note="checked")

    assert refused.status_code == 409
    assert refused.json()["content_sha256"] == edited["content_sha256"]
    assert "changed after it was loaded" in refused.json()["detail"]
    current = client.get(f"/versions/{version_id}").json()["cases"][0]
    assert current["review"] == {"status": "UNREVIEWED", "by": None, "at": None, "note": None}
    assert client.post(f"/versions/{version_id}/publish", headers=AUTH,
                       json={"publisher": "Avi"}).status_code == 409

    fresh = review(client, current, decision, note="checked")

    assert fresh.status_code == 200 and fresh.json()["review"]["status"] == decision
    published = client.post(f"/versions/{version_id}/publish", headers=AUTH,
                            json={"publisher": "Avi"})
    assert published.status_code == (200 if decision == "APPROVED" else 409)


def test_the_audit_sequence_a_replayed_approval_does_not_cover_an_edit(client):
    """AUD-001 as found: approve, edit (clears it), replay the first approval."""
    version_id, case = draft_case(client)
    assert review(client, case).status_code == 200
    client.patch(f"/cases/{case['id']}", headers=AUTH, json={"input": {"text": "edited"}})

    assert review(client, case).status_code == 409
    publish = client.post(f"/versions/{version_id}/publish", headers=AUTH,
                          json={"publisher": "Avi"})
    assert publish.status_code == 409 and "unreviewed" in publish.json()["detail"]


def test_review_refusals_come_in_order_unknown_then_published_then_missing_digest(client):
    assert client.post("/cases/missing/review", headers=AUTH,
                       json={"reviewer": "Avi", "decision": "APPROVED"}).status_code == 404
    version_id = published_version(client, QA[:1])
    case = client.get(f"/versions/{version_id}").json()["cases"][0]

    for digest in ("", case["content_sha256"]):
        response = review(client, case, "REJECTED", digest=digest)
        assert response.status_code == 409, digest
        assert "published" in response.json()["detail"]
        assert "content_sha256" not in response.json()


def test_a_case_with_a_non_finite_number_is_422(client):
    version_id, case = draft_case(client)
    raw = {"Content-Type": "application/json", **AUTH}

    added = client.post(f"/versions/{version_id}/cases", headers=raw, content=(
        '{"cases": [{"case_key": "c01", "input": {"x": NaN}}]}'))
    edited = client.patch(f"/cases/{case['id']}", headers=raw,
                          content='{"input": {"x": Infinity}}')

    assert (added.status_code, edited.status_code) == (422, 422)
    assert "finite" in added.json()["detail"] and "finite" in edited.json()["detail"]


def test_the_api_version_says_the_review_contract_changed(client):
    assert client.get("/health").json()["version"] == "0.2.0"
    assert client.get("/openapi.json").json()["info"]["version"] == "0.2.0"


# -- what the API refuses -----------------------------------------------------------


def test_runs_on_draft_versions_are_refused(client):
    dataset = client.post("/datasets", json={"name": "d", "plugin_id": "lookup"},
                          headers=AUTH).json()
    app_id = application(client)

    response = start_run(client, dataset["versions"][0]["id"], app_id)

    assert response.status_code == 409
    assert "not published" in response.json()["detail"]


def test_an_unknown_policy_is_refused_naming_the_available_ones(client):
    version_id = published_version(client)
    app_id = application(client)

    response = start_run(client, version_id, app_id, policy="nope")

    assert response.status_code == 422
    assert "lookup-release" in response.json()["detail"]


def test_secrets_in_an_application_config_are_refused(client):
    response = client.post("/applications", headers=AUTH, json={
        "name": "leaky", "plugin_id": "lookup", "connector_id": "lookup",
        "connector_config": {"api_key": "s3cret"}})

    assert response.status_code == 422
    assert "api_key" in response.json()["detail"]
    assert "s3cret" not in response.text


def test_missing_records_are_404(client):
    assert client.get("/runs/nope").status_code == 404
    assert client.get("/versions/nope").status_code == 404
    assert client.get("/datasets/nope").status_code == 404


def test_malformed_requests_are_422(client):
    assert client.post("/datasets", headers=AUTH, json={"name": "x"}).status_code == 422
    assert client.post("/runs", headers=AUTH, json={"policy": "lookup-release"}
                       ).status_code == 422


# -- the operator key ---------------------------------------------------------------


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"},
                                     {"Authorization": KEY}],
                         ids=["missing", "wrong", "no-scheme"])
def test_every_write_needs_the_operator_key(client, headers):
    writes = [("post", "/datasets", {"name": "d", "plugin_id": "lookup"}),
              ("post", "/applications", {"name": "a", "plugin_id": "lookup",
                                         "connector_id": "lookup"}),
              ("post", "/runs", {"application_id": "a", "dataset_version_id": "v",
                                 "policy": "lookup-release"}),
              ("post", "/versions/v/publish", {"publisher": "x"}),
              ("post", "/versions/v/cases", {"cases": []}),
              ("post", "/cases/c/review", {"reviewer": "x", "decision": "APPROVED"}),
              ("patch", "/cases/c", {"input": {}}),
              ("delete", "/cases/c", None),
              ("post", "/datasets/d/drafts", None)]
    for method, path, body in writes:
        kwargs = {"headers": headers} | ({"json": body} if body is not None else {})
        response = getattr(client, method)(path, **kwargs)
        assert response.status_code == 401, (method, path, response.status_code)
        assert response.headers["www-authenticate"] == "Bearer"


def test_reads_are_open_without_the_key(client):
    for path in ["/health", "/plugins", "/policies", "/datasets", "/applications", "/runs"]:
        assert client.get(path).status_code == 200, path


def test_a_blank_operator_key_fails_at_startup(engine, registry, monkeypatch):
    monkeypatch.setenv("EVAL_API_KEY", "  ")
    with pytest.raises(RuntimeError, match="EVAL_API_KEY is set but blank"):
        create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY})


# -- catalogue and startup ----------------------------------------------------------


def test_policies_and_plugins_are_listed_with_their_checksums(client):
    [policy] = client.get("/policies").json()
    assert policy["name"] == "lookup-release" and policy["checksum"] == POLICY.checksum
    assert [p["id"] for p in client.get("/plugins").json()] == ["lookup"]


def test_startup_marks_runs_left_unfinished_as_interrupted(engine, registry):
    client_app = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY},
                            api_key=KEY)
    with TestClient(client_app) as client:
        version_id = published_version(client)
        app_id = application(client)
    factory = make_session_factory(engine)
    with factory() as s:  # a run the previous process never finished
        run = runs.create_run(s, registry, application_id=app_id,
                              dataset_version_id=version_id, policy=POLICY)
        run.status = RunStatus.RUNNING
        s.commit()
        run_id = run.id

    with TestClient(create_app(engine=engine, registry=registry,
                               policies={POLICY.name: POLICY}, api_key=KEY)) as restarted:
        body = restarted.get(f"/runs/{run_id}").json()

    assert body["status"] == "INTERRUPTED"
    assert body["decision"] is None
    assert body["exit_code"] == 1
    assert "no results were stored" in body["failure_reason"]


# -- independent review findings (S1, S3, S5, S9, N2, N3, N6) -------------------------


def draft_with_case(client) -> tuple[str, dict]:
    dataset = client.post("/datasets", json={"name": "d", "plugin_id": "lookup"},
                          headers=AUTH).json()
    version_id = dataset["versions"][0]["id"]
    [case] = client.post(f"/versions/{version_id}/cases", headers=AUTH, json={"cases": [
        {"case_key": "c00", "input": {"text": "x"}, "expected": {"answer": "a"},
         "metadata": {"topic": "t"}}]}).json()
    return version_id, case


def test_patch_null_expected_clears_it_and_omitted_fields_are_kept(client):
    _, case = draft_with_case(client)

    edited = client.patch(f"/cases/{case['id']}", headers=AUTH, json={"expected": None}).json()

    assert edited["expected"] is None
    assert edited["input"] == {"text": "x"} and edited["metadata"] == {"topic": "t"}


@pytest.mark.parametrize("body", [{"input": None}, {"metadata": None}, {"inptu": {"text": "y"}}],
                         ids=["null-input", "null-metadata", "unknown-field"])
def test_patch_with_a_null_required_field_or_an_unknown_field_is_422(client, body):
    _, case = draft_with_case(client)

    assert client.patch(f"/cases/{case['id']}", headers=AUTH, json=body).status_code == 422


@pytest.mark.parametrize("key", ["leave/q01", "a b", "q#1", "50%", "q?x", ""])
def test_case_keys_must_be_safe_in_a_url(client, key):
    """S1: the report links every failure to /runs/{id}/observations/{case_key}."""
    dataset = client.post("/datasets", json={"name": "d", "plugin_id": "lookup"},
                          headers=AUTH).json()
    response = client.post(f"/versions/{dataset['versions'][0]['id']}/cases", headers=AUTH,
                           json={"cases": [{"case_key": key, "input": {"text": "x"}}]})

    assert response.status_code == 422


def test_a_generator_is_only_recorded_for_generated_cases(client):
    dataset = client.post("/datasets", json={"name": "d", "plugin_id": "lookup"},
                          headers=AUTH).json()
    response = client.post(f"/versions/{dataset['versions'][0]['id']}/cases", headers=AUTH,
                           json={"origin": "MANUAL", "generator": {"model": "gpt"},
                                 "cases": [{"case_key": "c00", "input": {"text": "x"}}]})

    assert response.status_code == 422


def test_the_operator_key_needs_the_bearer_scheme(client):
    response = client.post("/datasets", headers={"Authorization": f"Basic {KEY}"},
                           json={"name": "d", "plugin_id": "lookup"})

    assert response.status_code == 401


def test_writes_cannot_be_open_while_a_target_token_is_present(engine, registry, monkeypatch):
    """S3: open writes plus a target token would let anyone register their own URL with
    auth_token_env and receive the token."""
    monkeypatch.delenv("EVAL_API_KEY", raising=False)
    monkeypatch.setenv("EVAL_TARGET_RAG_BOT_TOKEN", "t")

    with pytest.raises(RuntimeError, match="EVAL_TARGET_RAG_BOT_TOKEN"):
        create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY})


def test_exit_codes_for_runs_without_a_decision(client, engine, registry):
    version_id = published_version(client)
    app_id = application(client)
    factory = make_session_factory(engine)
    with factory() as s:
        queued = runs.create_run(s, registry, application_id=app_id,
                                 dataset_version_id=version_id, policy=POLICY)
        failed = runs.create_run(s, registry, application_id=app_id,
                                 dataset_version_id=version_id, policy=POLICY)
        failed.status = RunStatus.FAILED
        s.commit()
        queued_id, failed_id = queued.id, failed.id

    assert client.get(f"/runs/{queued_id}").json()["exit_code"] is None
    assert client.get(f"/runs/{failed_id}").json()["exit_code"] == 1


def test_the_report_carries_the_manifest_and_says_whether_the_run_is_complete(client):
    version_id = published_version(client)
    run_id = start_run(client, version_id, application(client)).json()["id"]

    report = client.get(f"/runs/{run_id}/report").json()

    assert report["complete"] is True
    assert report["manifest"]["seed"] == 7
    assert report["manifest"]["dataset_checksum"].startswith("sha256:")


@pytest.mark.parametrize("seed", [-1, 2**31])
def test_seeds_outside_a_32_bit_integer_are_422(client, seed):
    version_id = published_version(client)
    response = client.post("/runs", headers=AUTH, json={
        "application_id": application(client), "dataset_version_id": version_id,
        "policy": "lookup-release", "seed": seed})

    assert response.status_code == 422



def test_the_report_shows_the_warm_up(engine, registry):
    import httpx

    app = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY},
                     api_key=KEY,
                     http_transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    with TestClient(app) as client:
        version_id = published_version(client)
        response = client.post("/applications", headers=AUTH, json={
            "name": "sleepy", "plugin_id": "lookup", "connector_id": "lookup",
            "connector_config": {"answers": ANSWERS}, "check_ids": WELL_BEHAVED,
            "warmup_url": "https://bot.test/health"})
        assert response.json()["warmup_url"] == "https://bot.test/health"
        run_id = start_run(client, version_id, response.json()["id"]).json()["id"]

        report = client.get(f"/runs/{run_id}/report").json()

    assert report["warmup"]["status_code"] == 200
    assert report["warmup"]["url"] == "https://bot.test/health"


def test_health_says_which_target_tokens_are_set_and_where_they_may_go(engine, registry,
                                                                     monkeypatch):
    """Operators can check a token arrived (e.g. via Render's fromService) without it
    ever being shown."""
    monkeypatch.setenv("EVAL_TARGET_DEMO", "target-secret-0000")
    monkeypatch.setenv("EVAL_TARGET_DEMO_URL", "https://bot.test/")
    monkeypatch.setenv("EVAL_TARGET_EMPTY", "  ")
    app = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY},
                     api_key=KEY)

    with TestClient(app) as client:
        response = client.get("/health")

    targets = {t["token_env"]: t for t in response.json()["targets"]}
    assert targets["EVAL_TARGET_DEMO"] == {"token_env": "EVAL_TARGET_DEMO", "token_set": True,
                                           "allowed_url": "https://bot.test/"}
    assert targets["EVAL_TARGET_EMPTY"]["token_set"] is False
    assert "EVAL_TARGET_DEMO_URL" not in targets
    assert "target-secret-0000" not in response.text


def test_an_empty_target_variable_does_not_block_open_local_use(engine, registry,
                                                                monkeypatch):
    """`make` exports undefined variables as empty strings; an empty token is never
    sent, so it must not stop `make api` without an operator key."""
    monkeypatch.delenv("EVAL_API_KEY", raising=False)
    for name in [n for n in os.environ if n.startswith("EVAL_TARGET_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("EVAL_TARGET_RAG_BOT_TOKEN", "")
    monkeypatch.setenv("EVAL_TARGET_RAG_BOT_TOKEN_URL", "")

    app = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY})

    with TestClient(app) as client:
        assert client.get("/health").json()["writes"] == "open (no EVAL_API_KEY set)"


# -- the dashboard: cross-origin calls and per-case evidence ---------------------------


def test_cross_origin_calls_are_allowed_only_when_configured(engine, registry):
    origin = {"Origin": "https://dashboard.test"}
    closed = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY},
                        api_key=KEY)
    opened = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY},
                        api_key=KEY, cors_origins=["*"])

    with TestClient(closed) as client:
        assert "access-control-allow-origin" not in client.get("/health", headers=origin).headers
    with TestClient(opened) as client:
        assert client.get("/health", headers=origin).headers["access-control-allow-origin"] == "*"
        preflight = client.options("/datasets", headers={
            **origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type"})
        assert preflight.status_code == 200
        assert "authorization" in preflight.headers["access-control-allow-headers"].lower()
        # cross-origin access is not authorization: writes still need the operator key
        assert client.post("/datasets", headers=origin,
                           json={"name": "d", "plugin_id": "lookup"}).status_code == 401


def test_cross_origin_settings_come_from_the_environment(engine, registry, monkeypatch):
    monkeypatch.setenv("EVAL_CORS_ORIGINS", "https://a.test, https://b.test")
    app = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY},
                     api_key=KEY)

    with TestClient(app) as client:
        allowed = client.get("/health", headers={"Origin": "https://b.test"})
        other = client.get("/health", headers={"Origin": "https://evil.test"})
    assert allowed.headers["access-control-allow-origin"] == "https://b.test"
    assert "access-control-allow-origin" not in other.headers


def test_results_can_be_filtered_to_one_case(client):
    version_id = published_version(client)
    run_id = start_run(client, version_id,
                       application(client, answers={**ANSWERS, QA[2][0]: "wrong"})).json()["id"]

    results = client.get(f"/runs/{run_id}/results", params={"case_key": "c02"}).json()

    assert {r["check_id"] for r in results} == {"exact_match", "token_overlap"}
    assert all(r["case_key"] == "c02" for r in results)
