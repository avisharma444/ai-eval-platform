"""Dataset lifecycle: drafts, review, publication and loading cases for a run.

Rules (R-03, R-04):

- Every case starts UNREVIEWED, whoever or whatever created it. A named person
  must approve it before the version can be published.
- Any change to a case's content clears its review.
- Publishing requires at least one case, none unreviewed and none rejected. It
  freezes the version and stores the core's content checksum.
- Published versions refuse every change. Changes happen in a new draft, which
  starts as a copy of the latest published version.
- Only published versions can be run, and the run re-verifies the checksum.
- A review names the content it reviewed: the `content_digest` the reviewer was shown.
  It applies only while that is still the case's content (AUD-001, ADR 0011).

Concurrency (AUD-002, ADR 0011): every draft change (add, edit, delete, review) and
publish first locks the version row (`SELECT ... FOR UPDATE`), then re-reads from the
database whatever it judges. So they run one at a time per version, each sees what the
one before it committed, and nothing is trusted from a session's cache. The lock lasts
until the caller's transaction ends. SQLite has no row locks; there the re-read still
applies, but concurrent requests are not serialised (single-user and tests only).

Functions flush but never commit; the caller owns the transaction.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.contracts import TestCase
from app.core.hashing import canonical_json, dataset_checksum, sha256_of
from app.persistence.database import utcnow
from app.persistence.models import (
    CaseOrigin,
    Dataset,
    DatasetVersion,
    ReviewStatus,
    TestCaseRecord,
    VersionStatus,
)
from app.services.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PreconditionRequiredError,
    StaleReviewError,
)

_UNSET: Any = object()

# Case keys appear in report links (/runs/{id}/observations/{case_key}), so they are
# restricted to characters that need no URL encoding.
_CASE_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}")


# -- lookups -------------------------------------------------------------------


def get_dataset(session: Session, dataset_id: str) -> Dataset:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise NotFoundError(f"dataset '{dataset_id}' not found")
    return dataset


def get_version(session: Session, version_id: str) -> DatasetVersion:
    version = session.get(DatasetVersion, version_id)
    if version is None:
        raise NotFoundError(f"dataset version '{version_id}' not found")
    return version


def get_case(session: Session, case_id: str) -> TestCaseRecord:
    case = session.get(TestCaseRecord, case_id)
    if case is None:
        raise NotFoundError(f"test case '{case_id}' not found")
    return case


def _draft_only(version: DatasetVersion, action: str) -> None:
    if version.status is not VersionStatus.DRAFT:
        raise ConflictError(
            f"cannot {action}: version {version.number} is published and immutable; "
            "create a new draft version instead"
        )


def to_core_case(record: TestCaseRecord) -> TestCase:
    """The content the core sees and the checksum covers. Review metadata is not content."""
    return TestCase(id=record.case_key, input=record.input, expected=record.expected,
                    metadata=record.meta or {})


def _require_finite(**content: Any) -> None:
    """JSON has no NaN or infinity, and the digest would read them as null, so a review
    of {"x": null} would also cover {"x": inf} (ADR 0011). PostgreSQL's JSONB refuses
    them anyway; SQLite would store them."""
    try:
        canonical_json(content)
    except ValueError:
        raise InvalidInputError(
            "case content must use finite numbers only: NaN and infinity are not JSON"
        ) from None


def content_digest(record: TestCaseRecord) -> str:
    """`sha256:<hex>` of the case's content: exactly the per-case object the dataset
    checksum hashes (case key, input, expected, metadata). A review must name it."""
    return sha256_of(to_core_case(record).model_dump(mode="json"))


# -- the version row lock --------------------------------------------------------


def _lock_version(session: Session, version_id: str) -> DatasetVersion:
    """Lock the version row until the transaction ends, and reload it from the database.

    Every draft change and publish starts here, so they are serialised per version. Once
    the lock is held, every later statement sees what the previous holder committed
    (READ COMMITTED). `populate_existing` replaces anything this session cached earlier,
    and the cases collection is expired so it is re-read on next use.
    """
    version = session.scalars(
        select(DatasetVersion).where(DatasetVersion.id == version_id).with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if version is None:
        raise NotFoundError(f"dataset version '{version_id}' not found")
    session.expire(version, ["cases"])
    return version


def _stored_cases(session: Session, version: DatasetVersion) -> list[TestCaseRecord]:
    """The version's cases as stored now, in dataset order. Call with the lock held."""
    return list(session.scalars(
        select(TestCaseRecord).where(TestCaseRecord.version_id == version.id)
        .order_by(TestCaseRecord.position, TestCaseRecord.case_key)
        .execution_options(populate_existing=True)
    ))


def _locked_case(session: Session, case_id: str) -> tuple[DatasetVersion, TestCaseRecord]:
    """Lock the case's version, then reload the case as stored now."""
    version_id = session.scalar(
        select(TestCaseRecord.version_id).where(TestCaseRecord.id == case_id))
    if version_id is None:
        raise NotFoundError(f"test case '{case_id}' not found")
    version = _lock_version(session, version_id)
    case = session.scalars(
        select(TestCaseRecord).where(TestCaseRecord.id == case_id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if case is None:  # deleted while this request waited for the lock
        raise NotFoundError(f"test case '{case_id}' not found")
    if case.version_id != version_id:  # moved; never done by this service
        raise ConflictError(f"test case '{case_id}' changed version; reload and retry")
    return version, case


# -- datasets and versions -----------------------------------------------------


def create_dataset(session: Session, *, name: str, plugin_id: str,
                   description: str = "") -> Dataset:
    if not name.strip() or not plugin_id.strip():
        raise InvalidInputError("a dataset needs a name and a plugin id")
    if session.scalar(select(Dataset.id).where(Dataset.name == name)) is not None:
        raise ConflictError(f"a dataset named '{name}' already exists")
    dataset = Dataset(name=name, plugin_id=plugin_id, description=description)
    dataset.versions.append(DatasetVersion(number=1, status=VersionStatus.DRAFT))
    session.add(dataset)
    session.flush()
    return dataset


def create_draft(session: Session, dataset_id: str) -> DatasetVersion:
    """Open a new draft, copied from the latest published version if there is one."""
    dataset = get_dataset(session, dataset_id)
    if any(v.status is VersionStatus.DRAFT for v in dataset.versions):
        raise ConflictError(f"dataset '{dataset.name}' already has an open draft")
    published = [v for v in dataset.versions if v.status is VersionStatus.PUBLISHED]
    parent = max(published, key=lambda v: v.number) if published else None
    draft = DatasetVersion(
        number=max((v.number for v in dataset.versions), default=0) + 1,
        status=VersionStatus.DRAFT,
        parent_version_id=parent.id if parent else None,
    )
    if parent:
        # Same content, so the existing approval still applies; any edit clears it.
        draft.cases = [
            TestCaseRecord(
                case_key=c.case_key, position=c.position, input=c.input, expected=c.expected,
                meta=c.meta, origin=c.origin, generator=c.generator,
                review_status=c.review_status, reviewed_by=c.reviewed_by,
                reviewed_at=c.reviewed_at, review_note=c.review_note,
            )
            for c in parent.cases
        ]
    dataset.versions.append(draft)
    session.flush()
    return draft


# -- cases ---------------------------------------------------------------------


def _next_position(session: Session, version_id: str) -> int:
    current = session.scalar(
        select(func.max(TestCaseRecord.position)).where(TestCaseRecord.version_id == version_id)
    )
    return 0 if current is None else current + 1


def add_case(
    session: Session,
    version_id: str,
    *,
    case_key: str,
    input: dict[str, Any],
    expected: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    origin: CaseOrigin = CaseOrigin.MANUAL,
    generator: dict[str, Any] | None = None,
) -> TestCaseRecord:
    version = _lock_version(session, version_id)
    _draft_only(version, "add a case")
    if not _CASE_KEY.fullmatch(case_key):
        raise InvalidInputError(
            f"case key {case_key!r} is not allowed: use 1-200 letters, digits, '.', '_' or "
            "'-', starting with a letter or digit")
    if any(c.case_key == case_key for c in _stored_cases(session, version)):
        raise ConflictError(f"case key '{case_key}' already exists in version {version.number}")
    _require_finite(input=input, expected=expected, metadata=metadata)
    record = TestCaseRecord(
        case_key=case_key, position=_next_position(session, version_id), input=input,
        expected=expected, meta=metadata or {}, origin=origin, generator=generator,
        review_status=ReviewStatus.UNREVIEWED,
    )
    version.cases.append(record)
    session.flush()
    return record


def add_generated_cases(
    session: Session,
    version_id: str,
    cases: Sequence[dict[str, Any]],
    *,
    generator: dict[str, Any],
) -> list[TestCaseRecord]:
    """Add LLM-generated cases. The generator's exact model must be recorded (R-18)."""
    model = generator.get("model")
    if not isinstance(model, str) or not model.strip():
        raise InvalidInputError("generated cases must record the exact generator model")
    return [
        add_case(session, version_id, case_key=c["case_key"], input=c["input"],
                 expected=c.get("expected"), metadata=c.get("metadata"),
                 origin=CaseOrigin.GENERATED, generator=dict(generator))
        for c in cases
    ]


def update_case(
    session: Session,
    case_id: str,
    *,
    input: dict[str, Any] = _UNSET,
    expected: dict[str, Any] | None = _UNSET,
    metadata: dict[str, Any] = _UNSET,
) -> TestCaseRecord:
    version, case = _locked_case(session, case_id)
    _draft_only(version, "edit a case")
    _require_finite(**{name: value for name, value in
                       (("input", input), ("expected", expected), ("metadata", metadata))
                       if value is not _UNSET})
    before = canonical_json(to_core_case(case).model_dump(mode="json"))
    if input is not _UNSET:
        case.input = input
    if expected is not _UNSET:
        case.expected = expected
    if metadata is not _UNSET:
        case.meta = metadata
    if canonical_json(to_core_case(case).model_dump(mode="json")) != before:
        case.review_status = ReviewStatus.UNREVIEWED
        case.reviewed_by = case.reviewed_at = case.review_note = None
    session.flush()
    return case


def delete_case(session: Session, case_id: str) -> None:
    version, case = _locked_case(session, case_id)
    _draft_only(version, "delete a case")
    session.delete(case)
    session.flush()


def review_case(
    session: Session,
    case_id: str,
    *,
    reviewer: str,
    decision: ReviewStatus,
    note: str | None = None,
    content_sha256: str | None,
) -> TestCaseRecord:
    """Approve or reject the content the reviewer saw, named by its `content_sha256`.

    Checked in this order, with the version locked: the case exists, its version is a
    draft, a digest was sent, and it is exactly the digest of the stored content. A stale
    digest changes nothing and raises `StaleReviewError` carrying the current digest.
    """
    if decision not in (ReviewStatus.APPROVED, ReviewStatus.REJECTED):
        raise InvalidInputError("a review decision is APPROVED or REJECTED")
    if not reviewer.strip():
        raise InvalidInputError("a review needs the reviewer's name")
    version, case = _locked_case(session, case_id)
    _draft_only(version, "review a case")
    if content_sha256 is None or not content_sha256.strip():
        raise PreconditionRequiredError(
            "a review must name the content it reviewed: send the case's content_sha256 "
            "as it was shown to the reviewer")
    current = content_digest(case)
    if content_sha256 != current:
        raise StaleReviewError(
            f"case '{case.case_key}' changed after it was loaded for review; nothing was "
            "recorded. Reload it and review the current content.", current_sha256=current)
    case.review_status = decision
    case.reviewed_by = reviewer.strip()
    case.reviewed_at = utcnow()
    case.review_note = note
    session.flush()
    return case


# -- publication and runs ------------------------------------------------------


def publish(session: Session, version_id: str, *, publisher: str) -> DatasetVersion:
    """Freeze a draft whose stored cases are all approved, with the checksum of exactly
    those cases. Judged and hashed from rows re-read under the version lock."""
    version = _lock_version(session, version_id)
    _draft_only(version, "publish")
    if not publisher.strip():
        raise InvalidInputError("publishing needs the publisher's name")
    cases = _stored_cases(session, version)
    if not cases:
        raise ConflictError(f"version {version.number} has no cases to publish")
    unreviewed = [c.case_key for c in cases if c.review_status is ReviewStatus.UNREVIEWED]
    rejected = [c.case_key for c in cases if c.review_status is ReviewStatus.REJECTED]
    if unreviewed or rejected:
        problems = []
        if unreviewed:
            problems.append(f"{len(unreviewed)} unreviewed case(s): {', '.join(unreviewed)}")
        if rejected:
            problems.append(f"{len(rejected)} rejected case(s): {', '.join(rejected)}")
        raise ConflictError(
            f"cannot publish version {version.number}: {'; '.join(problems)}. "
            "Every case must be approved by a reviewer; fix or delete rejected cases."
        )
    version.checksum = dataset_checksum(to_core_case(c) for c in cases)
    version.status = VersionStatus.PUBLISHED
    version.published_at = utcnow()
    version.published_by = publisher.strip()
    session.flush()
    return version


def cases_for_run(session: Session, version_id: str) -> tuple[list[TestCase], str]:
    """Cases of a published version, in dataset order, with the checksum stored at publication.

    The orchestrator recomputes the checksum from these cases and refuses to run on a
    mismatch, so rows changed behind the service's back are caught before execution.
    """
    version = get_version(session, version_id)
    if version.status is not VersionStatus.PUBLISHED or version.checksum is None:
        raise ConflictError(
            f"version {version.number} is not published; only published versions can be run"
        )
    return [to_core_case(c) for c in version.cases], version.checksum
