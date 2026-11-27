"""Dataset lifecycle: review before publish (R-04), immutable checksummed versions (R-03),
runs only against published versions."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import RunConfigurationError
from app.core.hashing import dataset_checksum
from app.core.orchestrator import run_evaluation
from app.persistence.guards import ImmutableRecordError
from app.persistence.models import (
    CaseOrigin,
    DatasetVersion,
    ReviewStatus,
    TestCaseRecord,
    VersionStatus,
)
from app.services import datasets as ds
from app.services.errors import ConflictError, InvalidInputError, NotFoundError
from tests.fixtures.lookup_plugin import ANSWERS, make_registry, make_spec

APPROVED, REJECTED = ReviewStatus.APPROVED, ReviewStatus.REJECTED


def _draft(session, n=3, approve=True):
    dataset = ds.create_dataset(session, name="policies", plugin_id="lookup")
    draft = dataset.versions[0]
    for i in range(n):
        ds.add_case(session, draft.id, case_key=f"c{i}", input={"text": f"input {i}"},
                    expected={"answer": f"answer number {i}"})
    if approve:
        for case in draft.cases:
            ds.review_case(session, case.id, reviewer="alice", decision=APPROVED)
    return dataset, draft


def _case(draft, key):
    return next(c for c in draft.cases if c.case_key == key)


# -- creation and review -------------------------------------------------------


def test_new_dataset_starts_with_an_empty_draft_v1(session):
    dataset = ds.create_dataset(session, name="policies", plugin_id="lookup")

    [v1] = dataset.versions
    assert (v1.number, v1.status, v1.checksum, v1.cases) == (1, VersionStatus.DRAFT, None, [])


def test_dataset_names_are_unique(session):
    ds.create_dataset(session, name="policies", plugin_id="lookup")
    with pytest.raises(ConflictError, match="already exists"):
        ds.create_dataset(session, name="policies", plugin_id="lookup")


def test_every_new_case_starts_unreviewed(session):
    _, draft = _draft(session, n=1, approve=False)
    generated = ds.add_generated_cases(
        session, draft.id, [{"case_key": "g1", "input": {"text": "q"}}],
        generator={"model": "example-model-2026-01-01", "temperature": 0},
    )

    assert _case(draft, "c0").review_status is ReviewStatus.UNREVIEWED
    assert generated[0].review_status is ReviewStatus.UNREVIEWED
    assert generated[0].origin is CaseOrigin.GENERATED
    assert generated[0].generator["model"] == "example-model-2026-01-01"


def test_generated_cases_must_name_a_pinned_generator_model(session):
    _, draft = _draft(session, n=0)
    with pytest.raises(InvalidInputError, match="model"):
        ds.add_generated_cases(session, draft.id, [{"case_key": "g1", "input": {}}],
                               generator={"temperature": 0})


def test_duplicate_case_key_in_a_version_is_refused(session):
    _, draft = _draft(session, n=1)
    with pytest.raises(ConflictError, match="c0"):
        ds.add_case(session, draft.id, case_key="c0", input={"text": "again"})


def test_review_needs_a_named_reviewer_and_a_real_decision(session):
    _, draft = _draft(session, n=1, approve=False)
    case_id = _case(draft, "c0").id
    with pytest.raises(InvalidInputError, match="reviewer"):
        ds.review_case(session, case_id, reviewer="  ", decision=APPROVED)
    with pytest.raises(InvalidInputError, match="decision"):
        ds.review_case(session, case_id, reviewer="alice", decision=ReviewStatus.UNREVIEWED)


def test_review_records_who_and_when(session):
    _, draft = _draft(session, n=1, approve=False)

    case = ds.review_case(session, _case(draft, "c0").id, reviewer="alice", decision=REJECTED,
                          note="expected answer is wrong")

    assert (case.review_status, case.reviewed_by, case.review_note) == (
        REJECTED, "alice", "expected answer is wrong")
    assert case.reviewed_at is not None


def test_editing_a_reviewed_case_clears_its_approval(session):
    _, draft = _draft(session, n=1)

    case = ds.update_case(session, _case(draft, "c0").id, expected={"answer": "changed"})

    assert case.review_status is ReviewStatus.UNREVIEWED
    assert case.reviewed_by is None and case.reviewed_at is None


def test_an_edit_that_changes_nothing_keeps_the_approval(session):
    _, draft = _draft(session, n=1)
    case = _case(draft, "c0")

    ds.update_case(session, case.id, input={"text": "input 0"})

    assert case.review_status is APPROVED


# -- publishing ----------------------------------------------------------------


def test_publish_is_refused_while_any_case_is_unreviewed(session):
    _, draft = _draft(session, n=3, approve=False)
    ds.review_case(session, _case(draft, "c0").id, reviewer="alice", decision=APPROVED)

    with pytest.raises(ConflictError, match=r"unreviewed.*c1.*c2"):
        ds.publish(session, draft.id, publisher="bob")
    assert draft.status is VersionStatus.DRAFT and draft.checksum is None


def test_publish_is_refused_while_any_case_is_rejected(session):
    _, draft = _draft(session, n=2)
    ds.review_case(session, _case(draft, "c1").id, reviewer="alice", decision=REJECTED)

    with pytest.raises(ConflictError, match=r"rejected.*c1"):
        ds.publish(session, draft.id, publisher="bob")


def test_publish_is_refused_for_an_empty_draft(session):
    _, draft = _draft(session, n=0)
    with pytest.raises(ConflictError, match="no cases"):
        ds.publish(session, draft.id, publisher="bob")


def test_publish_freezes_the_version_with_the_core_checksum(session):
    _, draft = _draft(session, n=3)

    published = ds.publish(session, draft.id, publisher="bob")

    expected = dataset_checksum([ds.to_core_case(c) for c in draft.cases])
    assert published.status is VersionStatus.PUBLISHED
    assert published.checksum == expected
    assert published.published_by == "bob" and published.published_at is not None


# -- immutability --------------------------------------------------------------


def test_published_version_refuses_every_edit_through_the_service(session):
    _, draft = _draft(session, n=2)
    ds.publish(session, draft.id, publisher="bob")
    case_id = _case(draft, "c0").id

    for attempt in (
        lambda: ds.add_case(session, draft.id, case_key="new", input={}),
        lambda: ds.update_case(session, case_id, input={"text": "changed"}),
        lambda: ds.delete_case(session, case_id),
        lambda: ds.review_case(session, case_id, reviewer="alice", decision=REJECTED),
        lambda: ds.publish(session, draft.id, publisher="bob"),
    ):
        with pytest.raises(ConflictError, match="published"):
            attempt()


def test_published_cases_cannot_change_even_when_the_service_is_bypassed(session):
    _, draft = _draft(session, n=2)
    ds.publish(session, draft.id, publisher="bob")
    session.commit()

    _case(draft, "c0").input = {"text": "sneaky edit"}
    with pytest.raises(ImmutableRecordError):
        session.flush()
    session.rollback()

    session.delete(_case(draft, "c1"))
    with pytest.raises(ImmutableRecordError):
        session.flush()
    session.rollback()

    draft.checksum = "sha256:forged"
    with pytest.raises(ImmutableRecordError):
        session.flush()
    session.rollback()

    session.add(TestCaseRecord(version_id=draft.id, case_key="extra", position=99, input={}))
    with pytest.raises(ImmutableRecordError):
        session.flush()


def test_a_published_version_cannot_be_unpublished_by_resetting_its_status(session):
    """Regression: the first guard trusted in-memory history, which is empty once the
    object is expired, so this edit slipped through."""
    _, draft = _draft(session, n=1)
    ds.publish(session, draft.id, publisher="bob")
    session.commit()
    session.expire_all()

    draft.status = VersionStatus.DRAFT
    with pytest.raises(ImmutableRecordError):
        session.flush()


def test_a_case_cannot_be_moved_out_of_a_published_version(session):
    dataset, v1 = _draft(session, n=1)
    ds.publish(session, v1.id, publisher="bob")
    v2 = ds.create_draft(session, dataset.id)
    session.commit()

    _case(v1, "c0").version_id = v2.id
    with pytest.raises(ImmutableRecordError):
        session.flush()


def test_changes_go_into_a_new_draft_version(session):
    dataset, v1 = _draft(session, n=2)
    ds.publish(session, v1.id, publisher="bob")
    v1_checksum = v1.checksum

    v2 = ds.create_draft(session, dataset.id)
    assert (v2.number, v2.parent_version_id, v2.status) == (2, v1.id, VersionStatus.DRAFT)
    assert [c.case_key for c in v2.cases] == ["c0", "c1"]
    assert all(c.review_status is APPROVED for c in v2.cases)  # same content, same approval

    edited = ds.update_case(session, _case(v2, "c0").id, expected={"answer": "revised"})
    assert edited.review_status is ReviewStatus.UNREVIEWED
    assert _case(v1, "c0").expected == {"answer": "answer number 0"}

    ds.review_case(session, edited.id, reviewer="alice", decision=APPROVED)
    ds.publish(session, v2.id, publisher="bob")
    assert v2.checksum != v1_checksum
    assert v1.checksum == v1_checksum


def test_only_one_draft_at_a_time(session):
    dataset, _ = _draft(session, n=1)
    with pytest.raises(ConflictError, match="draft"):
        ds.create_draft(session, dataset.id)


def test_one_draft_rule_is_enforced_by_the_database(session):
    dataset, _ = _draft(session, n=1)
    session.add(DatasetVersion(dataset_id=dataset.id, number=99, status=VersionStatus.DRAFT))
    with pytest.raises(IntegrityError):
        session.flush()


def test_unknown_ids_raise_not_found(session):
    with pytest.raises(NotFoundError):
        ds.publish(session, "missing", publisher="bob")
    with pytest.raises(NotFoundError):
        ds.update_case(session, "missing", input={})
    with pytest.raises(NotFoundError):
        ds.create_draft(session, "missing")


# -- runs ----------------------------------------------------------------------


def test_a_draft_cannot_be_run(session):
    _, draft = _draft(session, n=2)
    with pytest.raises(ConflictError, match="published"):
        ds.cases_for_run(session, draft.id)


async def test_a_published_version_runs_with_its_checksum_verified(session):
    _, draft = _draft(session, n=3)
    ds.publish(session, draft.id, publisher="bob")

    cases, checksum = ds.cases_for_run(session, draft.id)
    result = await run_evaluation(
        make_spec(cases=cases, dataset_checksum=checksum,
                  connector_config={"answers": dict(ANSWERS)}),
        make_registry(),
    )

    assert [c.id for c in cases] == ["c0", "c1", "c2"]
    assert result.manifest.dataset_checksum == checksum


async def test_raw_sql_tampering_with_published_cases_is_caught_before_running(session):
    _, draft = _draft(session, n=3)
    ds.publish(session, draft.id, publisher="bob")
    session.commit()

    session.execute(text("UPDATE test_cases SET input = :v WHERE case_key = 'c0'"),
                    {"v": '{"text": "tampered"}'})
    session.expire_all()
    cases, checksum = ds.cases_for_run(session, draft.id)

    with pytest.raises(RunConfigurationError, match="checksum mismatch"):
        await run_evaluation(make_spec(cases=cases, dataset_checksum=checksum), make_registry())
