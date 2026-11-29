"""Dataset lifecycle: review before publish (R-04), immutable checksummed versions (R-03),
runs only against published versions."""

import pytest
from sqlalchemy import event, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import RunConfigurationError
from app.core.hashing import dataset_checksum, sha256_of
from app.core.orchestrator import run_evaluation
from app.persistence.database import Base, make_engine, make_session_factory
from app.persistence.guards import ImmutableRecordError
from app.persistence.models import (
    CaseOrigin,
    DatasetVersion,
    ReviewStatus,
    TestCaseRecord,
    VersionStatus,
)
from app.services import datasets as ds
from app.services.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PreconditionRequiredError,
    StaleReviewError,
)
from tests.fixtures.lookup_plugin import ANSWERS, make_registry, make_spec

APPROVED, REJECTED = ReviewStatus.APPROVED, ReviewStatus.REJECTED
UNREVIEWED = ReviewStatus.UNREVIEWED


def _review(session, case, decision=APPROVED, *, reviewer="alice", note=None, digest=None):
    """Review `case` as a reviewer who is looking at its current content, unless `digest`
    names the content they saw."""
    return ds.review_case(session, case.id, reviewer=reviewer, decision=decision, note=note,
                          content_sha256=digest or ds.content_digest(case))


def _draft(session, n=3, approve=True):
    dataset = ds.create_dataset(session, name="policies", plugin_id="lookup")
    draft = dataset.versions[0]
    for i in range(n):
        ds.add_case(session, draft.id, case_key=f"c{i}", input={"text": f"input {i}"},
                    expected={"answer": f"answer number {i}"})
    if approve:
        for case in draft.cases:
            _review(session, case)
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
    case = _case(draft, "c0")
    with pytest.raises(InvalidInputError, match="reviewer"):
        _review(session, case, reviewer="  ")
    with pytest.raises(InvalidInputError, match="decision"):
        _review(session, case, ReviewStatus.UNREVIEWED)


def test_review_records_who_and_when(session):
    _, draft = _draft(session, n=1, approve=False)

    case = _review(session, _case(draft, "c0"), REJECTED, note="expected answer is wrong")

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


# -- a review names the content it reviewed (AUD-001) ---------------------------


def test_the_case_digest_is_the_per_case_object_the_dataset_checksum_hashes(session):
    _, draft = _draft(session, n=1, approve=False)
    case = _case(draft, "c0")
    content = {"id": "c0", "input": {"text": "input 0"},
               "expected": {"answer": "answer number 0"}, "metadata": {}}

    assert ds.to_core_case(case).model_dump(mode="json") == content
    assert ds.content_digest(case) == sha256_of(content)
    assert dataset_checksum([ds.to_core_case(case)]) == sha256_of([content])


def test_review_metadata_is_not_part_of_the_digest(session):
    _, draft = _draft(session, n=1, approve=False)
    case = _case(draft, "c0")
    before = ds.content_digest(case)

    _review(session, case, REJECTED, note="wrong answer")

    assert ds.content_digest(case) == before


@pytest.mark.parametrize("digest", [None, "", "   "], ids=["missing", "empty", "blank"])
def test_a_review_without_the_content_digest_is_refused_as_a_missing_precondition(session,
                                                                                    digest):
    _, draft = _draft(session, n=1, approve=False)
    case = _case(draft, "c0")

    with pytest.raises(PreconditionRequiredError, match="content_sha256"):
        ds.review_case(session, case.id, reviewer="alice", decision=APPROVED,
                       content_sha256=digest)

    assert case.review_status is UNREVIEWED and case.reviewed_by is None


@pytest.mark.parametrize("decision", [APPROVED, REJECTED])
def test_a_review_from_a_stale_view_is_refused_and_the_edited_case_stays_unreviewed(session,
                                                                                    decision):
    _, draft = _draft(session, n=1, approve=False)
    case = _case(draft, "c0")
    seen = ds.content_digest(case)  # the reviewer opens the case
    ds.update_case(session, case.id, input={"text": "edited after the reviewer opened it"})

    with pytest.raises(StaleReviewError, match="changed") as refused:
        _review(session, case, decision, note="looked fine", digest=seen)

    assert refused.value.current_sha256 == ds.content_digest(case) != seen
    assert case.review_status is UNREVIEWED
    assert (case.reviewed_by, case.reviewed_at, case.review_note) == (None, None, None)
    with pytest.raises(ConflictError, match="unreviewed"):
        ds.publish(session, draft.id, publisher="bob")


def test_a_stale_approval_after_an_edit_is_refused_and_a_fresh_one_publishes(session):
    """AUD-001 end to end: approve, edit (clears it), replay the old approval, refresh."""
    _, draft = _draft(session, n=1, approve=False)
    case = _case(draft, "c0")
    stale = ds.content_digest(case)
    _review(session, case, digest=stale)
    ds.update_case(session, case.id, input={"text": "edited"})
    assert case.review_status is UNREVIEWED

    with pytest.raises(StaleReviewError):
        _review(session, case, digest=stale)
    with pytest.raises(ConflictError, match="unreviewed"):
        ds.publish(session, draft.id, publisher="bob")

    _review(session, case, digest=ds.content_digest(case))
    published = ds.publish(session, draft.id, publisher="bob")

    assert published.checksum == dataset_checksum([ds.to_core_case(case)])
    assert case.input == {"text": "edited"} and case.review_status is APPROVED


@pytest.mark.parametrize("variant", [
    str.upper,
    lambda d: d.removeprefix("sha256:"),
    lambda d: d + " ",
    lambda d: " " + d,
    lambda d: d[:-1],
], ids=["upper-case", "no-prefix", "trailing-space", "leading-space", "truncated"])
def test_the_digest_must_match_exactly(session, variant):
    _, draft = _draft(session, n=1, approve=False)
    case = _case(draft, "c0")

    with pytest.raises(StaleReviewError):
        _review(session, case, digest=variant(ds.content_digest(case)))

    assert case.review_status is UNREVIEWED


def test_each_edit_changes_the_digest_and_only_the_latest_content_can_be_reviewed(session):
    _, draft = _draft(session, n=1, approve=False)
    case = _case(draft, "c0")
    seen = [ds.content_digest(case)]
    ds.update_case(session, case.id, input={"text": "first edit"})
    seen.append(ds.content_digest(case))
    ds.update_case(session, case.id, metadata={"kind": "second edit"})
    seen.append(ds.content_digest(case))

    assert len(set(seen)) == 3
    for old in seen[:2]:
        with pytest.raises(StaleReviewError):
            _review(session, case, digest=old)
    _review(session, case, digest=seen[2])
    assert case.review_status is APPROVED

    ds.update_case(session, case.id, metadata={"kind": "second edit"})  # changes nothing
    assert ds.content_digest(case) == seen[2] and case.review_status is APPROVED


def test_a_review_binds_content_not_edit_history(session):
    """Content edited and then put back is byte for byte what the reviewer saw, so the
    review applies to it (ADR 0011). The edit in between still cleared the old review."""
    _, draft = _draft(session, n=1)
    case = _case(draft, "c0")
    seen = ds.content_digest(case)
    ds.update_case(session, case.id, input={"text": "temporary"})
    ds.update_case(session, case.id, input={"text": "input 0"})
    assert case.review_status is UNREVIEWED

    _review(session, case, REJECTED, note="no", digest=seen)

    assert case.review_status is REJECTED


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_content_with_a_non_finite_number_is_refused(session, bad):
    """JSON has no NaN or infinity, and the case digest would turn them into null, so
    an approval of {"x": null} would also cover {"x": inf}."""
    _, draft = _draft(session, n=1)
    case = _case(draft, "c0")

    with pytest.raises(InvalidInputError, match="finite"):
        ds.add_case(session, draft.id, case_key="bad", input={"x": bad})
    for field in ("input", "expected", "metadata"):
        with pytest.raises(InvalidInputError, match="finite"):
            ds.update_case(session, case.id, **{field: {"nested": [bad]}})

    assert [c.case_key for c in draft.cases] == ["c0"]
    assert case.input == {"text": "input 0"} and case.review_status is APPROVED


def test_an_unknown_case_is_not_found_whatever_digest_is_sent(session):
    for digest in (None, "sha256:" + "0" * 64):
        with pytest.raises(NotFoundError):
            ds.review_case(session, "missing", reviewer="alice", decision=APPROVED,
                           content_sha256=digest)


def test_a_published_case_refuses_review_before_any_digest_check(session):
    _, draft = _draft(session, n=1)
    ds.publish(session, draft.id, publisher="bob")
    case = _case(draft, "c0")

    for digest in (None, ds.content_digest(case), "sha256:stale"):
        with pytest.raises(ConflictError, match="published") as refused:
            ds.review_case(session, case.id, reviewer="alice", decision=REJECTED,
                           content_sha256=digest)
        assert type(refused.value) is ConflictError  # not StaleReviewError
    assert case.review_status is APPROVED


# -- publishing ----------------------------------------------------------------


def test_publish_is_refused_while_any_case_is_unreviewed(session):
    _, draft = _draft(session, n=3, approve=False)
    _review(session, _case(draft, "c0"))

    with pytest.raises(ConflictError, match=r"unreviewed.*c1.*c2"):
        ds.publish(session, draft.id, publisher="bob")
    assert draft.status is VersionStatus.DRAFT and draft.checksum is None


def test_publish_is_refused_while_any_case_is_rejected(session):
    _, draft = _draft(session, n=2)
    _review(session, _case(draft, "c1"), REJECTED)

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
    case = _case(draft, "c0")
    case_id = case.id

    for attempt in (
        lambda: ds.add_case(session, draft.id, case_key="new", input={}),
        lambda: ds.update_case(session, case_id, input={"text": "changed"}),
        lambda: ds.delete_case(session, case_id),
        lambda: _review(session, case, REJECTED),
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

    _review(session, edited)
    ds.publish(session, v2.id, publisher="bob")
    assert v2.checksum != v1_checksum
    assert v1.checksum == v1_checksum


def test_a_forked_draft_inherits_approvals_for_identical_content(session):
    dataset, v1 = _draft(session, n=2)
    ds.publish(session, v1.id, publisher="bob")

    v2 = ds.create_draft(session, dataset.id)

    assert [ds.content_digest(c) for c in v2.cases] == [ds.content_digest(c) for c in v1.cases]
    assert [(c.review_status, c.reviewed_by) for c in v2.cases] == [(APPROVED, "alice")] * 2
    assert {c.id for c in v2.cases}.isdisjoint({c.id for c in v1.cases})
    assert ds.publish(session, v2.id, publisher="bob").checksum == v1.checksum


def test_an_edit_in_a_fork_clears_the_inherited_approval_and_old_views_go_stale(session):
    dataset, v1 = _draft(session, n=2)
    ds.publish(session, v1.id, publisher="bob")
    v1_checksum = v1.checksum
    v2 = ds.create_draft(session, dataset.id)
    forked = _case(v2, "c0")
    seen = ds.content_digest(forked)  # the same digest as v1's c0

    ds.update_case(session, forked.id, expected={"answer": "revised"})

    assert forked.review_status is UNREVIEWED and forked.reviewed_by is None
    with pytest.raises(StaleReviewError):
        _review(session, forked, digest=seen)
    with pytest.raises(ConflictError, match=r"unreviewed.*c0"):
        ds.publish(session, v2.id, publisher="bob")
    cases, checksum = ds.cases_for_run(session, v1.id)  # the parent is untouched
    assert checksum == v1_checksum == dataset_checksum(cases)
    assert _case(v1, "c0").review_status is APPROVED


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


# -- concurrency: every change and publish takes the version row lock (AUD-002) --
# SQLite cannot lock a row, so these tests show the other half: each operation judges
# what is stored, never what its session cached earlier. tests/postgres shows the lock.


@pytest.fixture
def factory(tmp_path):
    """Sessions on one SQLite file, so two of them see each other's commits."""
    engine = make_engine(f"sqlite:///{tmp_path / 'lifecycle.db'}")
    Base.metadata.create_all(engine)
    yield make_session_factory(engine)
    engine.dispose()


def _approved_draft(factory, n=2):
    with factory.begin() as s:
        _, draft = _draft(s, n=n)
        return draft.id, [c.id for c in draft.cases]


CHANGES = {
    "edit": lambda s, version_id, case_id: ds.update_case(s, case_id, input={"text": "late"}),
    "add": lambda s, version_id, case_id: ds.add_case(s, version_id, case_key="late",
                                                      input={"text": "late"}),
    "delete": lambda s, version_id, case_id: ds.delete_case(s, case_id),
    "reject": lambda s, version_id, case_id: _review(s, ds.get_case(s, case_id), REJECTED,
                                                     note="late rejection"),
}


@pytest.mark.parametrize("change", CHANGES)
def test_publish_judges_the_stored_cases_not_the_ones_its_session_loaded(factory, change):
    version_id, case_ids = _approved_draft(factory)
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
            ds.publish(publisher, version_id, publisher="bob")
            publisher.commit()
        else:
            with pytest.raises(ConflictError, match="cannot publish"):
                ds.publish(publisher, version_id, publisher="bob")
            publisher.rollback()

    with factory() as reader:
        version = ds.get_version(reader, version_id)
        stored = [ds.to_core_case(c) for c in version.cases]
        if change == "delete":
            assert version.status is VersionStatus.PUBLISHED
            assert [c.id for c in stored] == ["c1"]
            assert version.checksum == dataset_checksum(stored)
        else:
            assert (version.status, version.checksum) == (VersionStatus.DRAFT, None)


def test_a_review_compares_the_digest_with_the_stored_case_not_a_cached_copy(factory):
    _, case_ids = _approved_draft(factory, n=1)
    with factory() as reviewer:
        case = ds.get_case(reviewer, case_ids[0])
        seen = ds.content_digest(case)
        with factory.begin() as editor:
            ds.update_case(editor, case_ids[0], input={"text": "edited elsewhere"})
        assert ds.content_digest(case) == seen  # this session still holds the old content

        with pytest.raises(StaleReviewError):
            ds.review_case(reviewer, case_ids[0], reviewer="alice", decision=APPROVED,
                           content_sha256=seen)
        reviewer.rollback()

    with factory() as reader:
        stored = ds.get_case(reader, case_ids[0])
        assert (stored.input, stored.review_status) == ({"text": "edited elsewhere"}, UNREVIEWED)


def test_an_edit_judges_the_stored_version_status_not_a_cached_draft(factory):
    version_id, case_ids = _approved_draft(factory, n=1)
    with factory() as editor:
        case = ds.get_case(editor, case_ids[0])
        assert case.version.status is VersionStatus.DRAFT  # cached
        with factory.begin() as publisher:
            ds.publish(publisher, version_id, publisher="bob")

        with pytest.raises(ConflictError, match="published"):
            ds.update_case(editor, case_ids[0], input={"text": "too late"})
        editor.rollback()


@pytest.fixture
def statements(session):
    """What a service call sends, in order: LOCK (a SELECT ... FOR UPDATE on the version
    row, as PostgreSQL would receive it), other reads, and WRITE (INSERT/UPDATE/DELETE)."""
    log = []

    def on_orm_execute(state):
        if state.is_select:
            sql = str(state.statement.compile(dialect=postgresql.dialect()))
            log.append("LOCK" if "FROM dataset_versions" in sql and "FOR UPDATE" in sql
                       else "READ")

    def on_cursor_execute(_conn, _cursor, statement, *_args):
        if statement.lstrip().split(None, 1)[0].upper() in ("INSERT", "UPDATE", "DELETE"):
            log.append("WRITE")

    bind = session.get_bind()
    event.listen(session, "do_orm_execute", on_orm_execute)
    event.listen(bind, "before_cursor_execute", on_cursor_execute)
    yield log
    event.remove(session, "do_orm_execute", on_orm_execute)
    event.remove(bind, "before_cursor_execute", on_cursor_execute)


@pytest.mark.parametrize("operation", ["add", "edit", "delete", "review", "publish"])
def test_every_draft_change_and_publish_locks_the_version_row_before_writing(session,
                                                                             statements,
                                                                             operation):
    _, draft = _draft(session, n=2, approve=operation != "review")
    session.flush()
    case = _case(draft, "c0")
    statements.clear()

    {"add": lambda: ds.add_case(session, draft.id, case_key="new", input={"text": "n"}),
     "edit": lambda: ds.update_case(session, case.id, input={"text": "changed"}),
     "delete": lambda: ds.delete_case(session, case.id),
     "review": lambda: _review(session, case),
     "publish": lambda: ds.publish(session, draft.id, publisher="bob")}[operation]()

    assert "WRITE" in statements, statements
    assert "LOCK" in statements[:statements.index("WRITE")], statements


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
