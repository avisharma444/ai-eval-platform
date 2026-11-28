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

Functions flush but never commit; the caller owns the transaction.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.contracts import TestCase
from app.core.hashing import canonical_json, dataset_checksum
from app.persistence.database import utcnow
from app.persistence.models import (
    CaseOrigin,
    Dataset,
    DatasetVersion,
    ReviewStatus,
    TestCaseRecord,
    VersionStatus,
)
from app.services.errors import ConflictError, InvalidInputError, NotFoundError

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
    version = get_version(session, version_id)
    _draft_only(version, "add a case")
    if not _CASE_KEY.fullmatch(case_key):
        raise InvalidInputError(
            f"case key {case_key!r} is not allowed: use 1-200 letters, digits, '.', '_' or "
            "'-', starting with a letter or digit")
    if any(c.case_key == case_key for c in version.cases):
        raise ConflictError(f"case key '{case_key}' already exists in version {version.number}")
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
    case = get_case(session, case_id)
    _draft_only(case.version, "edit a case")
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
    case = get_case(session, case_id)
    _draft_only(case.version, "delete a case")
    session.delete(case)
    session.flush()


def review_case(
    session: Session,
    case_id: str,
    *,
    reviewer: str,
    decision: ReviewStatus,
    note: str | None = None,
) -> TestCaseRecord:
    if decision not in (ReviewStatus.APPROVED, ReviewStatus.REJECTED):
        raise InvalidInputError("a review decision is APPROVED or REJECTED")
    if not reviewer.strip():
        raise InvalidInputError("a review needs the reviewer's name")
    case = get_case(session, case_id)
    _draft_only(case.version, "review a case")
    case.review_status = decision
    case.reviewed_by = reviewer.strip()
    case.reviewed_at = utcnow()
    case.review_note = note
    session.flush()
    return case


# -- publication and runs ------------------------------------------------------


def publish(session: Session, version_id: str, *, publisher: str) -> DatasetVersion:
    version = get_version(session, version_id)
    _draft_only(version, "publish")
    if not publisher.strip():
        raise InvalidInputError("publishing needs the publisher's name")
    if not version.cases:
        raise ConflictError(f"version {version.number} has no cases to publish")
    unreviewed = [c.case_key for c in version.cases if c.review_status is ReviewStatus.UNREVIEWED]
    rejected = [c.case_key for c in version.cases if c.review_status is ReviewStatus.REJECTED]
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
    version.checksum = dataset_checksum(to_core_case(c) for c in version.cases)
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
