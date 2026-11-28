"""Database models.

Dataset lifecycle: a Dataset has numbered versions. A version is a DRAFT (editable)
until it is PUBLISHED, after which it and its cases are immutable and carry a
content checksum.

Runs: an Application is a registered target (plugin, connector, config). A Run
evaluates one published dataset version against one application under one policy.
What the target returned (ObservationRecord), what the checks concluded
(CheckResultRecord), the aggregates (MetricRecord) and whether that is acceptable
(DecisionRecord) are separate tables (invariant 4). A run copies the application's
configuration and the policy when it is created, so later edits cannot change what
it evaluated.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import CertificationStatus, MetricStatus, Verdict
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


class RunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"  # every case was attempted; a decision exists
    FAILED = "FAILED"  # refused or crashed before results existed; no decision
    INTERRUPTED = "INTERRUPTED"  # the service stopped mid-run; no results, no decision


def _enum(cls: type[StrEnum], length: int = 20) -> Enum:
    # stored as VARCHAR(length); SQLAlchemy refuses a length shorter than the longest
    # value when the model is defined, so too-short columns fail at import
    return Enum(cls, native_enum=False, length=length, validate_strings=True)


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


# -- runs ----------------------------------------------------------------------------


class Application(Base):
    """A registered target. Its config is shown by the read API, so it never holds a secret."""

    __tablename__ = "applications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    plugin_id: Mapped[str] = mapped_column(String(100))
    connector_id: Mapped[str] = mapped_column(String(100))
    connector_config: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    check_ids: Mapped[list[str] | None] = mapped_column(JSONType, default=None)  # None = all
    check_config: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    # fetched before a run so a sleeping target is awake before timing starts (ADR 0008)
    warmup_url: Mapped[str | None] = mapped_column(String(500), default=None)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (Index("ix_runs_status", "status"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"))
    dataset_version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id"))
    status: Mapped[RunStatus] = mapped_column(_enum(RunStatus, 30), default=RunStatus.QUEUED)
    # frozen copies, taken when the run is created
    plugin_id: Mapped[str] = mapped_column(String(100))
    connector_id: Mapped[str] = mapped_column(String(100))
    connector_config: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    check_ids: Mapped[list[str] | None] = mapped_column(JSONType, default=None)
    check_config: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    policy: Mapped[dict[str, Any]] = mapped_column(JSONType)
    policy_checksum: Mapped[str] = mapped_column(String(80))
    seed: Mapped[int] = mapped_column(Integer, default=0)
    concurrency: Mapped[int] = mapped_column(Integer, default=4)
    timeout_s: Mapped[float] = mapped_column(Float, default=30.0)
    warmup_url: Mapped[str | None] = mapped_column(String(500), default=None)
    # outcome
    warmup: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    manifest: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    failure_reason: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    application: Mapped[Application] = relationship()
    dataset_version: Mapped[DatasetVersion] = relationship()
    observations: Mapped[list[ObservationRecord]] = relationship(
        order_by="ObservationRecord.position", cascade="all, delete-orphan")
    results: Mapped[list[CheckResultRecord]] = relationship(
        order_by="CheckResultRecord.position", cascade="all, delete-orphan")
    metrics: Mapped[list[MetricRecord]] = relationship(
        order_by="MetricRecord.position", cascade="all, delete-orphan")
    decision: Mapped[DecisionRecord | None] = relationship(cascade="all, delete-orphan")


class ObservationRecord(Base):
    """What the target returned for one case (or the error instead), exactly as observed."""

    __tablename__ = "observations"
    __table_args__ = (UniqueConstraint("run_id", "case_key", name="uq_observation_per_case"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    case_key: Mapped[str] = mapped_column(String(200))
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    latency_ms: Mapped[float | None] = mapped_column(Float, default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", JSONType, default=dict)


class CheckResultRecord(Base):
    """What one check concluded about one case (or about the whole run)."""

    __tablename__ = "check_results"
    __table_args__ = (Index("ix_check_results_run_verdict", "run_id", "verdict"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    check_id: Mapped[str] = mapped_column(String(100))
    case_key: Mapped[str | None] = mapped_column(String(200), default=None)  # None: run level
    verdict: Mapped[Verdict] = mapped_column(_enum(Verdict, 30))
    score: Mapped[float | None] = mapped_column(Float, default=None)
    interval: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    reason: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    observation_ref: Mapped[str | None] = mapped_column(String(250), default=None)


class MetricRecord(Base):
    """One aggregate. `data` is the core's full MetricResult; value and status are copied
    out for querying."""

    __tablename__ = "metrics"
    __table_args__ = (UniqueConstraint("run_id", "metric_id", name="uq_metric_per_run"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    metric_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[MetricStatus] = mapped_column(_enum(MetricStatus, 30))
    value: Mapped[float | None] = mapped_column(Float, default=None)
    data: Mapped[dict[str, Any]] = mapped_column(JSONType)


class DecisionRecord(Base):
    """Whether the run's metrics meet the policy it was created with."""

    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), unique=True)
    status: Mapped[CertificationStatus] = mapped_column(_enum(CertificationStatus, 30))
    policy_name: Mapped[str] = mapped_column(String(200))
    policy_version: Mapped[str] = mapped_column(String(50))
    policy_checksum: Mapped[str] = mapped_column(String(80))
    gates: Mapped[list[dict[str, Any]]] = mapped_column(JSONType)
    reasons: Mapped[list[str]] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
