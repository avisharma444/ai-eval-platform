"""The demo RAG bot: corpus integrity, chunking, retrieval, refusal, HTTP contract."""

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from rag_demo.app import create_app
from rag_demo.corpus import CorpusIntegrityError, chunk_document, load_corpus
from rag_demo.retriever import Bm25Retriever, tokenize

CORPUS = Path(__file__).resolve().parents[3] / "data/corpus/clef-handbook"


@pytest.fixture(scope="module")
def documents():
    return load_corpus(CORPUS)


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(CORPUS))


def test_corpus_loads_all_documents_with_titles(documents):
    assert len(documents) == 38
    assert {d.doc_id for d in documents} >= {"vacation-and-sick-leave", "working-remotely"}
    assert all(d.title for d in documents)


def test_tampered_corpus_is_refused(tmp_path):
    copy = tmp_path / "corpus"
    shutil.copytree(CORPUS, copy)
    (copy / "docs" / "sabbatical.md").write_text("# Sabbatical\nUnlimited sabbaticals.\n")

    with pytest.raises(CorpusIntegrityError, match="sabbatical"):
        load_corpus(copy)


def test_chunks_are_clean_bounded_and_uniquely_identified(documents):
    all_chunks = [c for d in documents for c in chunk_document(d, max_words=120, overlap=30)]

    assert len({c.chunk_id for c in all_chunks}) == len(all_chunks)
    assert all(len(c.text.split()) <= 120 for c in all_chunks)
    # markdown link targets and table markup are stripped; URLs written as prose are kept
    assert not any("<td>" in c.text or "](" in c.text or "/blob/master/" in c.text
                   for c in all_chunks)
    holidays = [c for c in all_chunks if c.doc_id == "holiday-list"]
    assert any("Cesar Chavez Day" in c.text for c in holidays)


def test_tokenizer_folds_simple_plurals():
    assert tokenize("Policies and vacation days") == ["policy", "vacation", "day"]


def test_stopwords_are_function_words_only():
    """Regression: a misplaced lint comment once turned 'word', 'list', 'text', 'reads'
    and 'better' into stopwords without any test noticing."""
    assert tokenize("word list text reads better") == ["word", "list", "text", "read", "better"]


def test_retrieval_finds_the_right_document_deterministically(documents):
    retriever = Bm25Retriever([c for d in documents for c in chunk_document(d)])

    first = retriever.search("How many weeks of paid leave after adopting a child?", k=5)
    second = retriever.search("How many weeks of paid leave after adopting a child?", k=5)

    assert first[0][0].doc_id == "new-parent-leave"
    assert [(c.chunk_id, s) for c, s in first] == [(c.chunk_id, s) for c, s in second]


def test_query_returns_answer_and_ranked_contexts(client):
    response = client.post("/query", json={"question": "How much is the referral bonus?",
                                           "top_k": 4})

    body = response.json()
    assert response.status_code == 200
    assert body["refused"] is False and body["answer"]
    assert len(body["contexts"]) == 4
    assert body["contexts"][0]["doc_id"] == "referral-bonuses"
    assert {"chunk_id", "doc_id", "title", "text", "score"} <= set(body["contexts"][0])
    scores = [c["score"] for c in body["contexts"]]
    assert scores == sorted(scores, reverse=True)
    assert body["generator"]["mode"] == "extractive"


def test_query_with_no_supporting_text_is_refused(client):
    body = client.post("/query", json={"question": "zxqv blorf quantum giraffe"}).json()

    assert body["refused"] is True
    assert "can't answer" in body["answer"]


def test_weakly_supported_question_is_refused_by_the_coverage_gate(client):
    """Retrieval finds text (score > 0), but too little of the question is covered.
    Found by the mutation check: removing the gate left every other test green."""
    body = client.post("/query", json={"question": "Can I bring my dog to the office?"}).json()

    assert body["contexts"] and body["contexts"][0]["score"] > 0
    assert body["retrieval"]["coverage"] < 0.5
    assert body["refused"] is True
    assert body["generation"]["skipped"].startswith("coverage gate")


def test_empty_question_is_rejected(client):
    assert client.post("/query", json={"question": "  "}).status_code == 422


def test_health_reports_the_indexed_corpus(client):
    body = client.get("/health").json()

    assert body["status"] == "ok" and body["documents"] == 38 and body["chunks"] > 38
    assert body["corpus_sha256"]


@pytest.mark.parametrize(("setting", "expected"), [
    (None, "unknown"), ("  ", "unknown"), ("  target-12abc34  ", "target-12abc34"),
])
def test_health_reports_build_revision(client, monkeypatch, setting, expected):
    if setting is None:
        monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    else:
        monkeypatch.setenv("RENDER_GIT_COMMIT", setting)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["build"] == {"revision": expected}
