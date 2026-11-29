"""The `ai-eval` command (R-11): the verdict as an exit code. 0 certified, 1 not certified
(including a run that failed or was interrupted: no decision is not a certification),
2 when no verdict could be obtained. Tested against the real API, in process."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import cli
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


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("EVAL_API_KEY", KEY)


def published(client, name="lookup-set", cases=QA) -> str:
    dataset = client.post("/datasets", headers=AUTH,
                          json={"name": name, "plugin_id": "lookup"}).json()
    version_id = dataset["versions"][0]["id"]
    added = client.post(f"/versions/{version_id}/cases", headers=AUTH, json={"cases": [
        {"case_key": f"c{i:02d}", "input": {"text": q}, "expected": {"answer": a}}
        for i, (q, a) in enumerate(cases)]}).json()
    for case in added:
        client.post(f"/cases/{case['id']}/review", headers=AUTH,
                    json={"reviewer": "Reviewer", "decision": "APPROVED",
                          "content_sha256": case["content_sha256"]}).raise_for_status()
    client.post(f"/versions/{version_id}/publish", headers=AUTH, json={"publisher": "Reviewer"})
    return version_id


def application(client, name="lookup-target", answers=ANSWERS) -> str:
    return client.post("/applications", headers=AUTH, json={
        "name": name, "plugin_id": "lookup", "connector_id": "lookup",
        "connector_config": {"answers": answers}, "check_ids": WELL_BEHAVED}).json()["id"]


def ai_eval(client, *args) -> int:
    return cli.main(list(args), client=client)


# -- ai-eval run: start, wait, report, exit -------------------------------------------


def test_a_certified_run_exits_0_and_says_where_the_report_is(client, key, capsys):
    published(client)
    application(client)

    code = ai_eval(client, "run", "--app", "lookup-target", "--dataset", "lookup-set",
                   "--policy", "lookup-release")

    out = capsys.readouterr().out
    assert code == 0
    assert "CERTIFIED" in out and "NOT CERTIFIED" not in out
    assert "#/runs/" in out  # the dashboard link
    assert "  scope:" not in out


def test_report_prints_the_policy_scope_under_the_policy_line(capsys):
    scope = "Certifies the measured checks."
    run = {
        "id": "run-id", "status": "COMPLETED", "exit_code": 0, "failure_reason": None,
        "application": {"name": "target"},
        "dataset": {"name": "cases", "number": 1, "checksum": "sha256:fixture"},
        "policy": {"name": "rag-release", "version": "2", "scope": scope},
    }

    cli._print_report({"run": run, "decision": {"status": "CERTIFIED", "gates": []},
                       "failures": []}, "http://dashboard.test")

    assert f"policy rag-release v2\n  scope: {scope}\n" in capsys.readouterr().out


def test_a_not_certified_run_exits_1_and_names_the_failing_cases(client, key, capsys):
    published(client)
    application(client, answers={**ANSWERS, QA[2][0]: "wrong", QA[7][0]: "wrong"})

    code = ai_eval(client, "run", "--app", "lookup-target", "--dataset", "lookup-set",
                   "--policy", "lookup-release")

    out = capsys.readouterr().out
    assert code == 1
    assert "NOT CERTIFIED" in out
    assert "exact_match" in out and "c02" in out and "c07" in out
    assert "expected 'answer number 2', got 'wrong'" in out


def test_a_run_that_failed_has_no_decision_and_exits_1(client, engine, key, capsys):
    version_id = published(client)
    application(client)
    with engine.begin() as connection:  # tamper with a published case behind the service
        connection.execute(text("UPDATE test_cases SET input = '{\"text\": \"x\"}' "
                                "WHERE version_id = :v AND case_key = 'c00'"), {"v": version_id})

    code = ai_eval(client, "run", "--app", "lookup-target", "--dataset", "lookup-set",
                   "--policy", "lookup-release")

    out = capsys.readouterr().out
    assert code == 1
    assert "FAILED" in out and "checksum mismatch" in out


def test_json_output_is_the_report_with_its_exit_code(client, key, capsys):
    published(client)
    application(client)

    code = ai_eval(client, "run", "--app", "lookup-target", "--dataset", "lookup-set",
                   "--policy", "lookup-release", "--json")

    report = json.loads(capsys.readouterr().out)
    assert code == 0 == report["run"]["exit_code"]
    assert report["decision"]["status"] == "CERTIFIED"


def test_the_latest_published_version_is_used_unless_one_is_named(client, key, capsys):
    published(client)
    dataset_id = client.get("/datasets").json()[0]["id"]
    client.post(f"/datasets/{dataset_id}/drafts", headers=AUTH)  # v2 draft must not be used
    application(client)

    assert ai_eval(client, "run", "--app", "lookup-target", "--dataset", "lookup-set",
                   "--policy", "lookup-release", "--json") == 0
    assert json.loads(capsys.readouterr().out)["run"]["dataset"]["number"] == 1

    assert ai_eval(client, "run", "--app", "lookup-target", "--dataset", "lookup-set",
                   "--version", "2", "--policy", "lookup-release") == 2
    assert "not published" in capsys.readouterr().err


# -- ai-eval result: the verdict of an existing run --------------------------------------


def test_result_gives_an_existing_run_s_exit_code(client, key, capsys):
    published(client)
    application(client, answers={**ANSWERS, QA[2][0]: "wrong", QA[7][0]: "wrong"})
    ai_eval(client, "run", "--app", "lookup-target", "--dataset", "lookup-set",
            "--policy", "lookup-release", "--json")
    run_id = json.loads(capsys.readouterr().out)["run"]["id"]

    assert ai_eval(client, "result", run_id) == 1


def test_an_interrupted_run_is_not_certified(client, engine, registry, capsys):
    version_id = published(client)
    app_id = application(client)
    with make_session_factory(engine)() as session:
        run = runs.create_run(session, registry, application_id=app_id,
                              dataset_version_id=version_id, policy=POLICY)
        run.status = RunStatus.INTERRUPTED
        run.failure_reason = runs.INTERRUPTED_REASON
        session.commit()
        run_id = run.id

    assert ai_eval(client, "result", run_id) == 1
    assert "no decision" in capsys.readouterr().out.lower()


def test_waiting_for_a_run_that_does_not_finish_gives_no_verdict(client, engine, registry,
                                                                 capsys):
    version_id = published(client)
    app_id = application(client)
    with make_session_factory(engine)() as session:
        run = runs.create_run(session, registry, application_id=app_id,
                              dataset_version_id=version_id, policy=POLICY)
        run.status = RunStatus.RUNNING
        session.commit()
        run_id = run.id

    assert ai_eval(client, "result", run_id, "--timeout", "0.2", "--poll", "0.05") == 2
    assert "still RUNNING" in capsys.readouterr().err


# -- no verdict: exit 2 -------------------------------------------------------------------


def test_starting_a_run_needs_the_operator_key(client, monkeypatch, capsys):
    monkeypatch.delenv("EVAL_API_KEY", raising=False)
    published(client)
    application(client)

    assert ai_eval(client, "run", "--app", "lookup-target", "--dataset", "lookup-set",
                   "--policy", "lookup-release") == 2
    assert "EVAL_API_KEY" in capsys.readouterr().err


def test_a_wrong_key_gives_no_verdict_and_is_not_echoed(client, monkeypatch, capsys):
    monkeypatch.setenv("EVAL_API_KEY", "wrong-key-1234")
    published(client)
    application(client)

    assert ai_eval(client, "run", "--app", "lookup-target", "--dataset", "lookup-set",
                   "--policy", "lookup-release") == 2
    captured = capsys.readouterr()
    assert "operator key" in captured.err
    assert "wrong-key-1234" not in captured.out + captured.err


@pytest.mark.parametrize(("args", "phrase"), [
    (["--app", "nope", "--dataset", "lookup-set"], "no application"),
    (["--app", "lookup-target", "--dataset", "nope"], "no dataset"),
    (["--app", "lookup-target", "--dataset", "lookup-set", "--policy", "nope"], "unknown policy"),
])
def test_unknown_names_give_no_verdict_and_list_what_exists(client, key, capsys, args, phrase):
    published(client)
    application(client)

    policy = [] if "--policy" in args else ["--policy", "lookup-release"]
    assert ai_eval(client, "run", *args, *policy) == 2
    err = capsys.readouterr().err
    assert phrase in err


def test_an_unreachable_api_gives_no_verdict(capsys):
    def down(request):
        raise httpx.ConnectError("connection refused")

    client = httpx.Client(base_url="http://api.test", transport=httpx.MockTransport(down))

    assert cli.main(["result", "R1"], client=client) == 2
    assert "could not reach" in capsys.readouterr().err


def test_bad_arguments_exit_2(capsys):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["run", "--app"])
    assert excinfo.value.code == 2


def test_a_server_error_gives_no_verdict_and_says_so(capsys):
    client = httpx.Client(base_url="http://api.test",
                          transport=httpx.MockTransport(lambda r: httpx.Response(500)))

    assert cli.main(["result", "R1"], client=client) == 2
    assert "HTTP 500" in capsys.readouterr().err


# -- waking a sleeping target from outside its host (Render: requests from the backend,
#    inside Render, did not wake the sleeping bot; one request from outside did) -----


@pytest.fixture
def awake_api(engine, registry):
    """The API whose own warm-up finds the target awake."""
    app = create_app(engine=engine, registry=registry, policies={POLICY.name: POLICY},
                     api_key=KEY,
                     http_transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    with TestClient(app) as client:
        yield client


def sleepy_application(client, url="https://bot.test/health") -> str:
    return client.post("/applications", headers=AUTH, json={
        "name": "sleepy", "plugin_id": "lookup", "connector_id": "lookup",
        "connector_config": {"answers": ANSWERS}, "check_ids": WELL_BEHAVED,
        "warmup_url": url}).json()["id"]


def waker(replies):
    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(next(replies))

    return seen, httpx.Client(transport=httpx.MockTransport(handle))


def test_run_wakes_the_target_from_here_before_starting(awake_api, key, monkeypatch, capsys):
    monkeypatch.setattr(cli, "WAKE_RETRY_S", 0)
    published(awake_api)
    sleepy_application(awake_api)
    seen, wake = waker(iter([502, 502, 200]))

    code = cli.main(["run", "--app", "sleepy", "--dataset", "lookup-set",
                     "--policy", "lookup-release"], client=awake_api, wake_client=wake)

    assert code == 0
    assert [str(r.url) for r in seen] == ["https://bot.test/health"] * 3
    assert all("authorization" not in r.headers for r in seen)  # the key never goes there
    assert "HTTP 200" in capsys.readouterr().err


def test_a_target_that_never_wakes_is_reported_and_the_run_still_starts(awake_api, key,
                                                                        monkeypatch, capsys):
    # A positive retry interval bounds the attempts to about 50 in the 50 ms window, so
    # the 1000 replies never run out; with 0 the loop could exceed 1000 (StopIteration).
    # The replies stay finite, so a loop that ignored its deadline still fails fast.
    monkeypatch.setattr(cli, "WAKE_RETRY_S", 0.001)
    published(awake_api)
    sleepy_application(awake_api)
    seen, wake = waker(iter([503] * 1000))

    code = cli.main(["run", "--app", "sleepy", "--dataset", "lookup-set", "--policy",
                     "lookup-release", "--wake-timeout", "0.05"],
                    client=awake_api, wake_client=wake)

    assert code == 0  # the run itself measured the target
    assert len(seen) >= 1
    assert "did not answer" in capsys.readouterr().err


def test_no_wake_skips_the_wake_up(awake_api, key):
    published(awake_api)
    sleepy_application(awake_api)
    seen, wake = waker(iter([200]))

    cli.main(["run", "--app", "sleepy", "--dataset", "lookup-set", "--policy",
              "lookup-release", "--no-wake"], client=awake_api, wake_client=wake)

    assert seen == []
