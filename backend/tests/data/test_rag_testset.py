"""The Option A question set and corpus are consistent with each other and with the brief (R-A4)."""

import hashlib
import json
from pathlib import Path

import pytest

from app.plugins.rag.schemas import RagExpected, RagInput

REPO = Path(__file__).resolve().parents[3]
CORPUS = REPO / "data/corpus/clef-handbook"
TESTSET = REPO / "data/testsets/rag-policy-v1.jsonl"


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
