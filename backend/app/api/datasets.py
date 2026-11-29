"""Dataset lifecycle over HTTP: datasets, draft versions, cases, review, publication.

The rules live in `app.services.datasets`; these routes only translate. Every write
needs the operator key.

Every case in a reply carries `content_sha256`, the digest of its content as stored, and
a review must send it back (ADR 0011). A reply after a write re-reads the case in the
same transaction, before the commit and with the version lock still held, so the digest
is that of exactly what is committed: PostgreSQL's JSONB can store a number differently
from how it was sent (1e20 comes back as an integer).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.main import OPERATOR, DbSession
from app.persistence.models import (
    CaseOrigin,
    Dataset,
    DatasetVersion,
    ReviewStatus,
    TestCaseRecord,
)
from app.services import datasets

router = APIRouter(tags=["datasets"])


STRICT = ConfigDict(extra="forbid")


class DatasetIn(BaseModel):
    model_config = STRICT
    name: str = Field(min_length=1, max_length=200)
    plugin_id: str = Field(min_length=1, max_length=100)
    description: str = ""


class CaseIn(BaseModel):
    model_config = STRICT
    case_key: str = Field(max_length=200)
    input: dict[str, Any]
    expected: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CasesIn(BaseModel):
    model_config = STRICT
    cases: list[CaseIn]
    origin: CaseOrigin = CaseOrigin.MANUAL
    generator: dict[str, Any] | None = None  # required for GENERATED: {"model": ...}

    @model_validator(mode="after")
    def _generator_only_for_generated(self) -> CasesIn:
        if self.generator is not None and self.origin is not CaseOrigin.GENERATED:
            raise ValueError("a generator is recorded only for GENERATED cases")
        return self


class CaseUpdate(BaseModel):
    """Omitted fields are kept. `expected` may be null (no expected value); `input` and
    `metadata` may not."""

    model_config = STRICT
    input: dict[str, Any] | None = None
    expected: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _required_fields_not_null(self) -> CaseUpdate:
        for field in ("input", "metadata"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ReviewIn(BaseModel):
    """`content_sha256` is the digest of the case as shown to the reviewer. It is optional
    here only so that leaving it out gives 428 from the service, not a generic 422."""

    model_config = STRICT
    reviewer: str = Field(min_length=1, max_length=200)
    decision: Literal["APPROVED", "REJECTED"]
    note: str | None = None
    content_sha256: str | None = None


class PublishIn(BaseModel):
    model_config = STRICT
    publisher: str = Field(min_length=1, max_length=200)


def case_json(case: TestCaseRecord) -> dict:
    return {"id": case.id, "case_key": case.case_key, "position": case.position,
            "input": case.input, "expected": case.expected, "metadata": case.meta,
            "content_sha256": datasets.content_digest(case),
            "origin": case.origin, "generator": case.generator,
            "review": {"status": case.review_status, "by": case.reviewed_by,
                       "at": case.reviewed_at, "note": case.review_note}}


def stored_case_json(session: Session, case: TestCaseRecord) -> dict:
    """A case just written, as the database holds it. Call before the commit: the lock is
    still held, so no other writer can change or delete the row in between."""
    session.flush()
    session.refresh(case)
    return case_json(case)


def version_json(version: DatasetVersion, *, with_cases: bool = False) -> dict:
    body = {"id": version.id, "dataset_id": version.dataset_id, "number": version.number,
            "status": version.status, "checksum": version.checksum,
            "case_count": len(version.cases),
            "unreviewed": sum(c.review_status is ReviewStatus.UNREVIEWED for c in version.cases),
            "parent_version_id": version.parent_version_id, "created_at": version.created_at,
            "published_at": version.published_at, "published_by": version.published_by}
    if with_cases:
        body["cases"] = [case_json(c) for c in version.cases]
    return body


def dataset_json(dataset: Dataset) -> dict:
    return {"id": dataset.id, "name": dataset.name, "plugin_id": dataset.plugin_id,
            "description": dataset.description, "created_at": dataset.created_at,
            "versions": [version_json(v) for v in dataset.versions]}


@router.get("/datasets")
def list_datasets(session: DbSession) -> list[dict]:
    return [dataset_json(d) for d in session.scalars(select(Dataset).order_by(Dataset.name))]


@router.post("/datasets", status_code=201, dependencies=OPERATOR)
def create_dataset(body: DatasetIn, session: DbSession) -> dict:
    dataset = datasets.create_dataset(session, name=body.name, plugin_id=body.plugin_id,
                                      description=body.description)
    session.commit()
    return dataset_json(dataset)


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: str, session: DbSession) -> dict:
    return dataset_json(datasets.get_dataset(session, dataset_id))


@router.post("/datasets/{dataset_id}/drafts", status_code=201, dependencies=OPERATOR)
def create_draft(dataset_id: str, session: DbSession) -> dict:
    draft = datasets.create_draft(session, dataset_id)
    session.commit()
    return version_json(draft)


@router.get("/versions/{version_id}")
def get_version(version_id: str, session: DbSession) -> dict:
    return version_json(datasets.get_version(session, version_id), with_cases=True)


@router.post("/versions/{version_id}/cases", status_code=201, dependencies=OPERATOR)
def add_cases(version_id: str, body: CasesIn, session: DbSession
              ) -> list[dict]:
    rows = [c.model_dump() for c in body.cases]
    if body.origin is CaseOrigin.GENERATED:
        added = datasets.add_generated_cases(session, version_id, rows,
                                             generator=body.generator or {})
    else:
        added = [datasets.add_case(session, version_id, case_key=r["case_key"],
                                   input=r["input"], expected=r["expected"],
                                   metadata=r["metadata"], origin=body.origin,
                                   generator=body.generator)
                 for r in rows]
    reply = [stored_case_json(session, c) for c in added]
    session.commit()
    return reply


@router.post("/versions/{version_id}/publish", dependencies=OPERATOR)
def publish(version_id: str, body: PublishIn, session: DbSession) -> dict:
    version = datasets.publish(session, version_id, publisher=body.publisher)
    session.commit()
    return version_json(version)


@router.patch("/cases/{case_id}", dependencies=OPERATOR)
def update_case(case_id: str, body: CaseUpdate, session: DbSession) -> dict:
    changes = {field: getattr(body, field) for field in body.model_fields_set}
    reply = stored_case_json(session, datasets.update_case(session, case_id, **changes))
    session.commit()
    return reply


@router.delete("/cases/{case_id}", status_code=204, dependencies=OPERATOR)
def delete_case(case_id: str, session: DbSession) -> None:
    datasets.delete_case(session, case_id)
    session.commit()


@router.post("/cases/{case_id}/review", dependencies=OPERATOR)
def review_case(case_id: str, body: ReviewIn, session: DbSession) -> dict:
    case = datasets.review_case(session, case_id, reviewer=body.reviewer,
                                decision=ReviewStatus(body.decision), note=body.note,
                                content_sha256=body.content_sha256)
    reply = stored_case_json(session, case)
    session.commit()
    return reply
