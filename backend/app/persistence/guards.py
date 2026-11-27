"""ORM-level guard: published dataset versions and their cases cannot change.

This runs on every flush of every session, so it protects published data even
from code that bypasses the dataset service. It reads the *stored* status from
the database rather than trusting in-memory attribute history, which is empty
for expired objects (e.g. after a rollback) and could be forged by assigning
`status = DRAFT` before editing.

It does not see raw SQL. That gap is covered by checksum re-verification before
every run: the stored checksum must match the cases actually loaded.
"""

from __future__ import annotations

from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session

from app.persistence.models import DatasetVersion, TestCaseRecord, VersionStatus


class ImmutableRecordError(Exception):
    """An attempt was made to change a published dataset version or its cases."""


def _is_persistent(obj: object) -> bool:
    state = inspect(obj)
    return state.persistent or state.deleted


def _stored_version_status(session: Session, version_id: str | None) -> VersionStatus | None:
    if version_id is None:
        return None
    return session.scalar(select(DatasetVersion.status).where(DatasetVersion.id == version_id))


def _stored_status_of_case_version(session: Session, case: TestCaseRecord) -> VersionStatus | None:
    return session.scalar(
        select(DatasetVersion.status)
        .join(TestCaseRecord, TestCaseRecord.version_id == DatasetVersion.id)
        .where(TestCaseRecord.id == case.id)
    )


def _target_version_published(session: Session, case: TestCaseRecord) -> bool:
    """Is the version this case is (being) attached to published, in memory or in storage?"""
    version = case.version
    if version is not None:
        if version.status is VersionStatus.PUBLISHED:
            return True
        if _is_persistent(version):
            return _stored_version_status(session, version.id) is VersionStatus.PUBLISHED
        return False
    return _stored_version_status(session, case.version_id) is VersionStatus.PUBLISHED


def _refuse_changes_to_published(session: Session, _flush_context, _instances) -> None:
    published = VersionStatus.PUBLISHED

    for obj in session.new:
        if isinstance(obj, TestCaseRecord) and _target_version_published(session, obj):
            raise ImmutableRecordError(
                f"cannot add case '{obj.case_key}' to a published dataset version")

    for obj in session.dirty:
        if not session.is_modified(obj):
            continue
        if isinstance(obj, TestCaseRecord) and (
            _stored_status_of_case_version(session, obj) is published
            or _target_version_published(session, obj)
        ):
            raise ImmutableRecordError(
                f"case '{obj.case_key}' belongs to a published dataset version and cannot change")
        if isinstance(obj, DatasetVersion) and _stored_version_status(session, obj.id) is published:
            raise ImmutableRecordError(
                f"dataset version {obj.number} is published and cannot change")

    for obj in session.deleted:
        if isinstance(obj, TestCaseRecord) and (
            _stored_status_of_case_version(session, obj) is published
        ):
            raise ImmutableRecordError(
                f"case '{obj.case_key}' belongs to a published dataset version and cannot be "
                "deleted")
        if isinstance(obj, DatasetVersion) and _stored_version_status(session, obj.id) is published:
            raise ImmutableRecordError(
                f"dataset version {obj.number} is published and cannot be deleted")


def install_guards() -> None:
    """Idempotently register the guard on all sessions."""
    if not event.contains(Session, "before_flush", _refuse_changes_to_published):
        event.listen(Session, "before_flush", _refuse_changes_to_published)


install_guards()
