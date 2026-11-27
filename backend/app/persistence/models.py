"""Database models for the dataset lifecycle.

A Dataset has numbered versions. A version is a DRAFT (editable) until it is
PUBLISHED, after which it and its cases are immutable and carry a content
checksum. Run-related tables are added with the run service.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.persistence.database import Base, JSONType, new_id, utcnow


class VersionStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"


class ReviewStatus(StrEnum):
    UNREVIEWED = "UNREVIEWED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class CaseOrigin(StrEnum):
    MANUAL = "MANUAL"
    GENERATED = "GENERATED"
    IMPORTED = "IMPORTED"


def _enum(cls: type[StrEnum]) -> Enum:
    return Enum(cls, native_enum=False, length=20, validate_strings=True)


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    plugin_id: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    versions: Mapped[list[DatasetVersion]] = relationship(
        back_populates="dataset", order_by="DatasetVersion.number", cascade="all, delete-orphan"
    )


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "number", name="uq_dataset_version_number"),
        # at most one open draft per dataset, enforced by the database
        Index("uq_one_draft_per_dataset", "dataset_id", unique=True,
              sqlite_where=text("status = 'DRAFT'"),
              postgresql_where=text("status = 'DRAFT'")),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[VersionStatus] = mapped_column(_enum(VersionStatus),
                                                  default=VersionStatus.DRAFT)
    checksum: Mapped[str | None] = mapped_column(String(80), default=None)
    parent_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("dataset_versions.id"), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    published_by: Mapped[str | None] = mapped_column(String(200), default=None)

    dataset: Mapped[Dataset] = relationship(back_populates="versions")
    cases: Mapped[list[TestCaseRecord]] = relationship(
        back_populates="version", order_by="[TestCaseRecord.position, TestCaseRecord.case_key]",
        cascade="all, delete-orphan",
    )


class TestCaseRecord(Base):
    __tablename__ = "test_cases"
    __test__ = False  # not a pytest test class
    __table_args__ = (UniqueConstraint("version_id", "case_key", name="uq_case_key_per_version"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id", ondelete="CASCADE"))
    case_key: Mapped[str] = mapped_column(String(200))  # the TestCase.id the core sees
    position: Mapped[int] = mapped_column(Integer)
    input: Mapped[dict[str, Any]] = mapped_column(JSONType)
    expected: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", JSONType, default=dict)
    origin: Mapped[CaseOrigin] = mapped_column(_enum(CaseOrigin), default=CaseOrigin.MANUAL)
    generator: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    review_status: Mapped[ReviewStatus] = mapped_column(_enum(ReviewStatus),
                                                        default=ReviewStatus.UNREVIEWED)
    reviewed_by: Mapped[str | None] = mapped_column(String(200), default=None)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    review_note: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    version: Mapped[DatasetVersion] = relationship(back_populates="cases")
