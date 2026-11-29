"""Run service: a run against a published dataset version is executed by the core and
every observation, check result, metric and decision is stored, each in its own table
(R-05, invariant 4). Unfinished runs never look finished (ADR 0008)."""

import httpx
import pytest
from sqlalchemy import func, select, text

from app.api.runs import run_json
from app.core.aggregation import MetricResult
from app.core.certification import CertificationPolicy, Gate, certify
from app.core.enums import CertificationStatus, Verdict
from app.core.orchestrator import RunManifest
from app.core.registry import PluginRegistry
from app.persistence import models  # noqa: F401
from app.persistence.database import Base, make_engine, make_session_factory
from app.persistence.models import (
    CheckResultRecord,
    DecisionRecord,
    MetricRecord,
    ObservationRecord,
    ReviewStatus,
    Run,
    RunStatus,
)
from app.services import datasets, runs
from app.services.errors import ConflictError, InvalidInputError
from tests.fixtures.lookup_plugin import ANSWERS, QA, WELL_BEHAVED, LookupPlugin
from tests.fixtures.mutating_plugin import MutatingPlugin

POLICY = CertificationPolicy(name="lookup-release", version="1",
                             gates=[Gate(metric="exact_match", min=0.9),
                                    Gate(metric="latency_p95_ms", max=5000)])


@pytest.fixture
def db():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    yield make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def registry():
    registry = PluginRegistry()
    registry.register(LookupPlugin())
    return registry


def published_version(db, *, plugin_id="lookup", name="lookup-set") -> str:
    with db() as s:
        dataset = datasets.create_dataset(s, name=name, plugin_id=plugin_id)
        version = dataset.versions[0]
        for i, (question, answer) in enumerate(QA):
            case = datasets.add_case(s, version.id, case_key=f"c{i:02d}",
                                     input={"text": question}, expected={"answer": answer})
            datasets.review_case(s, case.id, reviewer="Reviewer", decision=ReviewStatus.APPROVED,
                                 content_sha256=datasets.content_digest(case))
        datasets.publish(s, version.id, publisher="Reviewer")
        s.commit()
        return version.id


def application(db, registry, *, answers=None, name="lookup-target", warmup_url=None,
                **config) -> str:
    with db() as s:
        app = runs.register_application(
            s, registry, name=name, plugin_id="lookup", connector_id="lookup",
            connector_config={"answers": answers if answers is not None else ANSWERS, **config},
            check_ids=WELL_BEHAVED, warmup_url=warmup_url)
        s.commit()
        return app.id


def queued_run(db, registry, **app_kwargs) -> str:
    version_id = published_version(db)
    app_id = application(db, registry, **app_kwargs)
    with db() as s:
        run = runs.create_run(s, registry, application_id=app_id, dataset_version_id=version_id,
                              policy=POLICY, seed=7)
        s.commit()
        assert run.status is RunStatus.QUEUED
        return run.id


def count(db, model, run_id) -> int:
    with db() as s:
        return s.scalar(select(func.count()).select_from(model).where(model.run_id == run_id))


# -- a completed run ----------------------------------------------------------------


async def test_a_completed_run_stores_observations_results_metrics_and_decision_separately(
        db, registry):
    run_id = queued_run(db, registry)

    await runs.execute_run(db, registry, run_id)

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.COMPLETED
        assert run.started_at is not None and run.finished_at is not None
        assert run.failure_reason is None
        assert run.manifest["case_count"] == 12
        assert run.manifest["dataset_checksum"] == run.dataset_version.checksum
        assert run.decision.status is CertificationStatus.CERTIFIED
        assert run.decision.policy_checksum == POLICY.checksum
    assert count(db, ObservationRecord, run_id) == 12
    assert count(db, CheckResultRecord, run_id) == 12 * 2 + 1  # two case checks, one run check
    assert count(db, MetricRecord, run_id) == 3 + 2  # one per check, plus latency p50 / p95
    assert count(db, DecisionRecord, run_id) == 1


async def test_every_stored_result_has_a_reason_and_points_at_its_observation(db, registry):
    run_id = queued_run(db, registry)
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        run = runs.get_run(s, run_id)
        observed = {o.case_key for o in run.observations}
        for result in run.results:
            assert result.reason.strip()
            if result.case_key is not None:
                assert result.observation_ref == f"observation:{result.case_key}"
                assert result.case_key in observed


async def test_mutating_plugin_leaves_persisted_observations_and_cases_intact(db, registry):
    plugin = MutatingPlugin()
    registry.register(plugin)
    version_id = published_version(db, plugin_id=plugin.id)
    with db() as s:
        app = runs.register_application(
            s, registry, name="mutating-target", plugin_id=plugin.id,
            connector_id=plugin.connector.id, connector_config={"aliased_output": True},
        )
        policy = CertificationPolicy(name="fixture", gates=[Gate(metric="case_sentinel", min=1)])
        run = runs.create_run(s, registry, application_id=app.id, dataset_version_id=version_id,
                              policy=policy)
        run_id = run.id
        s.commit()

    await runs.execute_run(db, registry, run_id)

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.decision.status is CertificationStatus.CERTIFIED
        assert run.manifest["dataset_checksum"] == run.dataset_version.checksum
        cases, _ = datasets.cases_for_run(s, version_id)
        assert [case.expected for case in cases] == [{"answer": answer} for _, answer in QA]
        assert all(o.payload == {"nested": {"values": [1]}} for o in run.observations)
        assert all(o.meta == {"tags": ["original"]} for o in run.observations)


async def test_lookup_observation_keeps_its_existing_stored_json(db, registry):
    run_id = queued_run(db, registry)
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        payload, metadata = s.execute(text(
            "SELECT payload, metadata FROM observations WHERE run_id = :run_id AND position = 0"
        ), {"run_id": run_id}).one()
        assert payload.encode() == b'{"answer": "answer number 0"}'
        assert metadata.encode() == b"{}"


async def test_the_stored_decision_can_be_recomputed_from_stored_metrics_and_policy(db, registry):
    """A reviewer can check the verdict from the evidence alone."""
    run_id = queued_run(db, registry)
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        run = runs.get_run(s, run_id)
        metrics = {m.metric_id: MetricResult.model_validate(m.data) for m in run.metrics}
        again = certify(metrics, CertificationPolicy.model_validate(run.policy))
        assert again.status is run.decision.status
        assert again.policy_checksum == run.decision.policy_checksum
        assert [g.model_dump(mode="json") for g in again.gates] == run.decision.gates


async def test_wrong_answers_are_failures_that_lead_to_their_observation(db, registry):
    """The two-click path at service level: failing result -> the observation behind it."""
    answers = {**ANSWERS, QA[3][0]: "something else"}
    run_id = queued_run(db, registry, answers=answers)
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        failures = runs.run_results(s, run_id, verdicts=[Verdict.FAIL, Verdict.ERROR])
        assert {(r.case_key, r.check_id) for r in failures} == {("c03", "exact_match"),
                                                                 ("c03", "token_overlap")}
        observation = runs.get_observation(s, run_id, "c03")
        assert observation.payload == {"answer": "something else"}
        # 11/12 exact matches meets the 0.9 gate: certified, with the failure still on record
        decision = runs.get_run(s, run_id).decision
        assert decision.status is CertificationStatus.CERTIFIED
        [gate] = [g for g in decision.gates if g["metric"] == "exact_match"]
        assert gate["observed"] == pytest.approx(11 / 12)


async def test_a_crashing_target_is_stored_as_errors_and_fails_certification(db, registry):
    run_id = queued_run(db, registry, crash_on=[QA[5][0]])
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.COMPLETED  # the run finished; one case errored
        observation = runs.get_observation(s, run_id, "c05")
        assert observation.payload is None
        assert "ConnectionError" in observation.error
        errored = runs.run_results(s, run_id, verdicts=[Verdict.ERROR])
        assert {r.case_key for r in errored} == {"c05"}
        assert run.decision.status is CertificationStatus.NOT_CERTIFIED
        assert any("errored" in reason for reason in run.decision.reasons)


# -- what a run refuses -------------------------------------------------------------


def test_runs_only_start_from_published_versions(db, registry):
    app_id = application(db, registry)
    with db() as s:
        draft = datasets.create_dataset(s, name="draft-set", plugin_id="lookup").versions[0]
        datasets.add_case(s, draft.id, case_key="c00", input={"text": "x"})
        s.commit()
        with pytest.raises(ConflictError, match="not published"):
            runs.create_run(s, registry, application_id=app_id, dataset_version_id=draft.id,
                            policy=POLICY)


def test_the_dataset_and_the_application_must_use_the_same_plugin(db, registry):
    version_id = published_version(db, plugin_id="rag", name="rag-set")
    app_id = application(db, registry)
    with db() as s, pytest.raises(ConflictError, match="plugin"):
        runs.create_run(s, registry, application_id=app_id, dataset_version_id=version_id,
                        policy=POLICY)


def test_a_policy_gating_a_metric_the_checks_cannot_produce_is_refused_up_front(db, registry):
    version_id = published_version(db)
    app_id = application(db, registry)
    bad = CertificationPolicy(name="wrong", gates=[Gate(metric="context_recall", min=0.8)])
    with db() as s:
        with pytest.raises(InvalidInputError, match="context_recall"):
            runs.create_run(s, registry, application_id=app_id, dataset_version_id=version_id,
                            policy=bad)
        assert s.scalar(select(func.count()).select_from(Run)) == 0


async def test_tampered_cases_fail_the_run_before_any_target_call(db, registry):
    run_id = queued_run(db, registry)
    with db() as s:
        s.execute(text("UPDATE test_cases SET input = '{\"text\": \"input 99\"}' "
                       "WHERE case_key = 'c00'"))
        s.commit()

    await runs.execute_run(db, registry, run_id)

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.FAILED
        assert "checksum mismatch" in run.failure_reason
        assert run.decision is None
    assert count(db, ObservationRecord, run_id) == 0


@pytest.mark.parametrize("key", ["api_key", "token", "Authorization", "password", "secret",
                                 "openrouter_api_key"])
def test_secrets_cannot_be_stored_in_an_application_config(db, registry, key):
    """Application and run configs are shown by the read API; secrets go in environment
    variables named by `*_env` keys."""
    with db() as s, pytest.raises(InvalidInputError, match=key):
        runs.register_application(s, registry, name="leaky", plugin_id="lookup",
                                  connector_id="lookup",
                                  connector_config={"url": "https://x.test", key: "s3cret"})


def test_a_secret_named_by_an_environment_variable_is_allowed(db, registry):
    with db() as s:
        app = runs.register_application(s, registry, name="ok", plugin_id="lookup",
                                        connector_id="lookup",
                                        connector_config={"auth_token_env": "EVAL_TARGET_X"})
        assert app.connector_config == {"auth_token_env": "EVAL_TARGET_X"}


def test_an_application_must_name_a_registered_plugin_connector_and_checks(db, registry):
    with db() as s:
        for kwargs, phrase in [({"plugin_id": "nope"}, "nope"),
                               ({"connector_id": "nope"}, "nope"),
                               ({"check_ids": ["nope"]}, "nope")]:
            params = {"plugin_id": "lookup", "connector_id": "lookup", **kwargs}
            with pytest.raises(InvalidInputError, match=phrase):
                runs.register_application(s, registry, name=f"bad-{phrase}-{len(kwargs)}",
                                          connector_config={}, **params)


# -- execution lifecycle ------------------------------------------------------------


async def test_a_run_keeps_the_configuration_it_was_created_with(db, registry):
    run_id = queued_run(db, registry)
    with db() as s:
        run = runs.get_run(s, run_id)
        run.application.connector_config = {"answers": {}}  # every answer would now be wrong
        s.commit()

    await runs.execute_run(db, registry, run_id)

    with db() as s:
        assert runs.get_run(s, run_id).decision.status is CertificationStatus.CERTIFIED


async def test_a_run_executes_at_most_once(db, registry):
    """A second execute must not re-run the target or rewrite stored evidence."""
    run_id = queued_run(db, registry)

    def snapshot():
        with db() as s:
            run = runs.get_run(s, run_id)
            return (run.status, run.started_at, run.finished_at, run.decision.id,
                    [o.id for o in run.observations], [r.id for r in run.results])

    await runs.execute_run(db, registry, run_id)
    first = snapshot()
    await runs.execute_run(db, registry, run_id)

    assert snapshot() == first
    assert count(db, ObservationRecord, run_id) == 12
    assert count(db, DecisionRecord, run_id) == 1


def test_a_restart_marks_unfinished_runs_interrupted_with_no_decision(db, registry):
    queued = queued_run(db, registry)
    with db() as s:
        version_id = runs.get_run(s, queued).dataset_version_id
        app_id = runs.get_run(s, queued).application_id
        running = runs.create_run(s, registry, application_id=app_id,
                                  dataset_version_id=version_id, policy=POLICY)
        running.status = RunStatus.RUNNING
        s.commit()
        running_id = running.id

        recovered = runs.recover_interrupted_runs(s)
        s.commit()

        assert sorted(recovered) == sorted([queued, running_id])
        for run_id in (queued, running_id):
            run = runs.get_run(s, run_id)
            assert run.status is RunStatus.INTERRUPTED
            assert "restart" in run.failure_reason and "no results" in run.failure_reason
            assert run.finished_at is not None
            assert run.decision is None


async def test_recovery_leaves_finished_runs_alone(db, registry):
    run_id = queued_run(db, registry)
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        assert runs.recover_interrupted_runs(s) == []
        assert runs.get_run(s, run_id).status is RunStatus.COMPLETED


async def test_an_unexpected_failure_is_recorded_with_its_type_and_message(db, registry, caplog):
    run_id = queued_run(db, registry)

    await runs.execute_run(db, PluginRegistry(), run_id)  # the plugin has gone missing

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.FAILED
        assert "RegistryError" in run.failure_reason and "lookup" in run.failure_reason
        assert run.decision is None
    assert any(r.levelname == "ERROR" and run_id in r.getMessage() for r in caplog.records)


# -- independent review findings (B1, S4, S6, S7, S9) ---------------------------------


async def test_a_run_interrupted_by_another_process_stays_interrupted(db, registry, monkeypatch):
    """B1: if a second process marks the run INTERRUPTED while it executes, the first
    process must not overwrite that with COMPLETED (and flip the exit code to 0)."""
    run_id = queued_run(db, registry)
    real = runs.run_evaluation

    async def other_process_restarts(spec, registry):
        with db() as s:  # another process starting up mid-run
            runs.recover_interrupted_runs(s)
            s.commit()
        return await real(spec, registry)

    monkeypatch.setattr(runs, "run_evaluation", other_process_restarts)
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.INTERRUPTED
        assert run.decision is None
        assert run.failure_reason == runs.INTERRUPTED_REASON
    assert count(db, ObservationRecord, run_id) == 0


async def test_a_failure_after_interruption_does_not_overwrite_it(db, registry, monkeypatch):
    run_id = queued_run(db, registry)

    async def interrupted_then_crashes(spec, registry):
        with db() as s:
            runs.recover_interrupted_runs(s)
            s.commit()
        raise RuntimeError("target exploded")

    monkeypatch.setattr(runs, "run_evaluation", interrupted_then_crashes)
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        assert runs.get_run(s, run_id).status is RunStatus.INTERRUPTED


async def test_storage_is_all_or_nothing(db, registry, monkeypatch):
    """A failure while storing leaves no partial evidence and a FAILED run."""
    run_id = queued_run(db, registry)

    def broken_decision(**_):
        raise RuntimeError("disk full")

    monkeypatch.setattr(runs, "DecisionRecord", broken_decision)
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.FAILED and run.decision is None
    for model in (ObservationRecord, CheckResultRecord, MetricRecord):
        assert count(db, model, run_id) == 0


async def test_results_and_observations_belong_to_their_own_run(db, registry):
    version_id = published_version(db)
    good = application(db, registry, name="good")
    bad = application(db, registry, name="bad", answers={**ANSWERS, QA[3][0]: "wrong"})
    ids = {}
    for name, app_id in (("good", good), ("bad", bad)):
        with db() as s:
            ids[name] = runs.create_run(s, registry, application_id=app_id,
                                        dataset_version_id=version_id, policy=POLICY).id
            s.commit()
        await runs.execute_run(db, registry, ids[name])

    with db() as s:
        assert runs.run_results(s, ids["good"], verdicts=[Verdict.FAIL]) == []
        assert len(runs.run_results(s, ids["bad"], verdicts=[Verdict.FAIL])) == 2
        assert all(r.run_id == ids["good"] for r in runs.run_results(s, ids["good"]))
        assert runs.get_observation(s, ids["good"], "c03").payload == {"answer": QA[3][1]}
        assert runs.get_observation(s, ids["bad"], "c03").payload == {"answer": "wrong"}


async def test_an_unexpected_failure_does_not_publish_raw_exception_text(db, registry,
                                                                          monkeypatch):
    """S7: failure_reason is public; database errors carry SQL, parameters and hosts."""
    run_id = queued_run(db, registry)

    async def leaky(spec, registry):
        raise RuntimeError("connection to postgresql://admin:pw@db.internal failed "
                           "[SQL: SELECT secret]")

    monkeypatch.setattr(runs, "run_evaluation", leaky)
    await runs.execute_run(db, registry, run_id)

    with db() as s:
        reason = runs.get_run(s, run_id).failure_reason
    assert reason.startswith("RuntimeError")
    assert "pw" not in reason and "SQL" not in reason and "db.internal" not in reason


def test_check_config_for_checks_the_application_does_not_run_is_refused(db, registry):
    """S6: otherwise every run of the application would be accepted and then fail."""
    with db() as s, pytest.raises(InvalidInputError, match="typo"):
        runs.register_application(s, registry, name="typo", plugin_id="lookup",
                                  connector_id="lookup", connector_config={},
                                  check_ids=WELL_BEHAVED, check_config={"typo": {}})


@pytest.mark.parametrize(("connector_config", "check_config", "phrase"), [
    ({"nested": {"headers": {"Authorization": "x"}}}, {}, "Authorization"),
    ({}, {"exact_match": {"api_key": "x"}}, "api_key"),
    ({"auth": "Bearer sk-live-123"}, {}, "auth"),
    ({"header": "Bearer sk-live-123"}, {}, "header"),
    ({"url": "https://user:pw@bot.test/query"}, {}, "url"),
    ({"access_key": "x"}, {}, "access_key"),
    ({"auth_token_env": "sk-live-123-not-a-name"}, {}, "auth_token_env"),
    ({"password_env": "hunter2"}, {}, "password_env"),
], ids=["nested", "check-config", "auth-key", "bearer-value", "url-userinfo", "access-key",
        "env-holds-a-token", "env-holds-a-password"])
def test_secret_detection_covers_values_nesting_and_env_references(db, registry,
                                                                    connector_config,
                                                                    check_config, phrase):
    with db() as s, pytest.raises(InvalidInputError, match=phrase) as excinfo:
        runs.register_application(s, registry, name="leaky", plugin_id="lookup",
                                  connector_id="lookup", connector_config=connector_config,
                                  check_ids=WELL_BEHAVED, check_config=check_config)
    for secret in ("sk-live-123", "hunter2", "pw@"):
        assert secret not in str(excinfo.value)


@pytest.mark.parametrize("config", [{"max_tokens": 400}, {"tokenizer": "bm25"},
                                    {"url": "https://bot.test/query?lang=en"}])
def test_ordinary_settings_are_not_mistaken_for_secrets(db, registry, config):
    with db() as s:
        runs.register_application(s, registry, name="fine", plugin_id="lookup",
                                  connector_id="lookup", connector_config=config)



# -- waking a sleeping target before the run (ADR 0008) ---------------------------------


async def test_the_target_is_woken_before_the_run_and_the_warm_up_is_recorded(db, registry):
    seen = []

    def health(request):
        seen.append(str(request.url))
        return httpx.Response(200, json={"status": "ok"})

    run_id = queued_run(db, registry, warmup_url="https://bot.test/health")
    await runs.execute_run(db, registry, run_id, http_transport=httpx.MockTransport(health))

    assert seen == ["https://bot.test/health"]
    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.COMPLETED
        assert run.warmup["url"] == "https://bot.test/health"
        assert run.warmup["status_code"] == 200 and run.warmup["error"] is None
        assert run.warmup["seconds"] >= 0


async def test_a_failed_warm_up_is_recorded_and_the_run_still_measures_the_target(db,
                                                                                  registry,
                                                                                  monkeypatch):
    monkeypatch.setattr(runs, "WARMUP_TIMEOUT_S", 0.05)  # give up quickly
    monkeypatch.setattr(runs, "WARMUP_RETRY_S", 0.01)

    def down(request):
        raise httpx.ConnectError("connection refused")

    run_id = queued_run(db, registry, warmup_url="https://bot.test/health")
    await runs.execute_run(db, registry, run_id, http_transport=httpx.MockTransport(down))

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.COMPLETED  # the cases show what the target did
        assert run.warmup["status_code"] is None and run.warmup["error"] == "ConnectError"


async def test_without_a_warm_up_url_there_is_no_warm_up(db, registry):
    run_id = queued_run(db, registry)
    await runs.execute_run(db, registry, run_id,
                           http_transport=httpx.MockTransport(lambda r: 1 / 0))

    with db() as s:
        assert runs.get_run(s, run_id).warmup is None


async def test_run_persists_build_revisions_from_claim_and_target_health(db, registry, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "  evaluator-abc123  ")

    def health(request):
        monkeypatch.setenv("RENDER_GIT_COMMIT", "a-later-build")
        return httpx.Response(200, json={"build": {"revision": "abc123", "other": "ignore"},
                                         "extra": "ignore"})

    run_id = queued_run(db, registry, warmup_url="https://bot.test/health")
    await runs.execute_run(db, registry, run_id, http_transport=httpx.MockTransport(health))

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.manifest["evaluator_revision"] == "evaluator-abc123"
        assert run.manifest["target_revision"] == run.warmup["target_revision"] == "abc123"
        assert "ignore" not in str(run.warmup)


@pytest.mark.parametrize(("status", "content_type", "body"), [
    (200, "application/json", b'{"build":{"revision":"unknown"}}'),
    (200, "application/json", b'{"build":{"revision":"bad value/secret"}}'),
    (200, "application/json", b'{"build":{"revision":123}}'),
    (200, "application/json", b'{"build":{"revision":"' + b"a" * 65 + b'"}}'),
    (200, "application/json", b'{"build":{"revision":"abc123"}}' + b" " * 65536),
    (200, "application/json", b'{"build":'),
    (200, "application/json", b'{"build":[]}'),
    (200, "text/plain", b'{"build":{"revision":"abc123"}}'),
    (404, "application/json", b'{"build":{"revision":"abc123"}}'),
])
async def test_warm_up_ignores_unsafe_or_unavailable_build_metadata(
        db, registry, monkeypatch, status, content_type, body):
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    run_id = queued_run(db, registry, warmup_url="https://bot.test/health")
    transport = httpx.MockTransport(lambda _: httpx.Response(
        status, headers={"content-type": content_type}, content=body))

    await runs.execute_run(db, registry, run_id, http_transport=transport)

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.COMPLETED
        assert run.warmup["status_code"] == status
        assert run.manifest["evaluator_revision"] is None
        assert run.manifest["target_revision"] is run.warmup["target_revision"] is None
        assert "secret" not in str(run.warmup)


async def test_warm_up_does_not_consume_a_body_beyond_the_provenance_limit(db, registry):
    class OversizedBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b" " * 65537
            pytest.fail("warm-up kept reading after the provenance limit")

    run_id = queued_run(db, registry, warmup_url="https://bot.test/health")
    transport = httpx.MockTransport(lambda _: httpx.Response(
        200, headers={"content-type": "application/json"}, stream=OversizedBody()))

    await runs.execute_run(db, registry, run_id, http_transport=transport)

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.status is RunStatus.COMPLETED
        assert run.manifest["target_revision"] is None


async def test_historical_manifest_remains_readable_without_build_revision_fields(db, registry):
    run_id = queued_run(db, registry)
    await runs.execute_run(db, registry, run_id)
    with db() as s:
        run = runs.get_run(s, run_id)
        legacy = {key: value for key, value in run.manifest.items()
                  if key not in {"evaluator_revision", "target_revision"}}
        run.manifest = {**legacy, "core_version": "0.2.0"}
        s.commit()

    with db() as s:
        run = runs.get_run(s, run_id)
        manifest = RunManifest.model_validate(run.manifest)
        assert manifest.core_version == "0.2.0"
        assert manifest.evaluator_revision is manifest.target_revision is None
        assert run_json(run)["manifest"] == {**legacy, "core_version": "0.2.0"}


@pytest.mark.parametrize("url", ["ftp://bot.test/health", "bot.test/health",
                                 "https://user:pw@bot.test/health"])
def test_a_warm_up_url_must_be_plain_http_without_credentials(db, registry, url):
    with db() as s, pytest.raises(InvalidInputError, match="warmup_url"):
        runs.register_application(s, registry, name="w", plugin_id="lookup",
                                  connector_id="lookup", connector_config={}, warmup_url=url)



async def test_the_warm_up_retries_while_the_target_is_still_starting(db, registry,
                                                                     monkeypatch):
    """Render answers 502 while a sleeping instance boots (seen on the first live run),
    so one request is not enough."""
    monkeypatch.setattr(runs, "WARMUP_RETRY_S", 0)
    replies = iter([502, 503, 200])
    seen = []

    def booting(request):
        seen.append(request.url)
        return httpx.Response(next(replies))

    run_id = queued_run(db, registry, warmup_url="https://bot.test/health")
    await runs.execute_run(db, registry, run_id, http_transport=httpx.MockTransport(booting))

    assert len(seen) == 3
    with db() as s:
        warmup = runs.get_run(s, run_id).warmup
        assert warmup["status_code"] == 200 and warmup["attempts"] == 3


async def test_the_warm_up_gives_up_at_its_time_budget(db, registry, monkeypatch):
    monkeypatch.setattr(runs, "WARMUP_TIMEOUT_S", 0.05)
    monkeypatch.setattr(runs, "WARMUP_RETRY_S", 0.01)

    run_id = queued_run(db, registry, warmup_url="https://bot.test/health")
    await runs.execute_run(db, registry, run_id,
                           http_transport=httpx.MockTransport(lambda r: httpx.Response(503)))

    with db() as s:
        run = runs.get_run(s, run_id)
        assert run.warmup["status_code"] == 503 and run.warmup["attempts"] >= 2
        assert run.status is RunStatus.COMPLETED


async def test_a_target_that_answers_is_awake_even_with_a_client_error(db, registry,
                                                                     monkeypatch):
    """A 4xx means the server is up; retrying would not change it."""
    monkeypatch.setattr(runs, "WARMUP_RETRY_S", 0)
    seen = []

    def not_found(request):
        seen.append(request.url)
        return httpx.Response(404)

    run_id = queued_run(db, registry, warmup_url="https://bot.test/health")
    await runs.execute_run(db, registry, run_id, http_transport=httpx.MockTransport(not_found))

    assert len(seen) == 1
