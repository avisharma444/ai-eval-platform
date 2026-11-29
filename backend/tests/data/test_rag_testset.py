"""The Option A question set and corpus are consistent with each other and with the brief (R-A4)."""

import hashlib
import json
from pathlib import Path

import pytest

from app.core.contracts import TestCase
from app.core.hashing import dataset_checksum
from app.persistence.models import ReviewStatus
from app.plugins.rag.schemas import RagExpected, RagInput
from app.services import datasets as ds

REPO = Path(__file__).resolve().parents[3]
CORPUS = REPO / "data/corpus/clef-handbook"
TESTSET = REPO / "data/testsets/rag-policy-v1.jsonl"
# version 1 as published on the deployed service (2026-11-28); runs are pinned to it
PUBLISHED_CHECKSUM = "sha256:21cd360ef3b076d45c5124fc945fcd975d7f6a01b22da5582abbb9b9c78e0a61"


@pytest.fixture(scope="module")
def manifest():
    return json.loads((CORPUS / "manifest.json").read_text())


@pytest.fixture(scope="module")
def cases():
    return [json.loads(line) for line in TESTSET.read_text().splitlines() if line.strip()]


def test_corpus_files_match_their_manifest_checksums(manifest):
    assert manifest["document_count"] == len(manifest["documents"]) == 38
    for doc in manifest["documents"]:
        data = (CORPUS / "docs" / f"{doc['doc_id']}.md").read_bytes()
        assert hashlib.sha256(data).hexdigest() == doc["sha256"], doc["doc_id"]


def test_testset_meets_the_brief_minimums(cases):
    unanswerable = [c for c in cases if not c["expected"]["answerable"]]
    assert len(cases) >= 30
    assert len(unanswerable) >= 8


def test_every_case_is_valid_for_the_rag_plugin(cases):
    keys = [c["case_key"] for c in cases]
    assert len(keys) == len(set(keys))
    for case in cases:
        RagInput.model_validate(case["input"])
        RagExpected.model_validate(case["expected"])


def test_every_relevant_document_exists_in_the_corpus(cases, manifest):
    doc_ids = {d["doc_id"] for d in manifest["documents"]}
    missing = {(c["case_key"], d) for c in cases
               for d in c["expected"]["relevant_doc_ids"] if d not in doc_ids}
    assert not missing


# -- the published version keeps its identity (ADR 0011) ------------------------------


def test_the_published_question_set_keeps_its_checksum(cases):
    core = [TestCase(id=c["case_key"], input=c["input"], expected=c.get("expected"),
                     metadata=c.get("metadata", {})) for c in cases]
    assert dataset_checksum(core) == PUBLISHED_CHECKSUM


def test_reviewing_and_publishing_the_question_set_reproduces_its_published_checksum(
        session, cases):
    """Each review names its case's digest; the checksum publication stores is unchanged."""
    dataset = ds.create_dataset(session, name="rag-policy-v1", plugin_id="rag")
    version_id = dataset.versions[0].id
    for c in cases:
        ds.add_case(session, version_id, case_key=c["case_key"], input=c["input"],
                    expected=c.get("expected"), metadata=c.get("metadata", {}))
    session.commit()
    for record in ds.get_version(session, version_id).cases:
        ds.review_case(session, record.id, reviewer="Reviewer", decision=ReviewStatus.APPROVED,
                       content_sha256=ds.content_digest(record))

    assert ds.publish(session, version_id, publisher="Reviewer").checksum == PUBLISHED_CHECKSUM
