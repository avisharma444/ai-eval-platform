"""Check corpus identity and the audited chunker's behavior against controlled inputs."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from rag_demo.corpus import Chunk, chunk_document, load_corpus
from rag_demo.retriever import Bm25Retriever


def fingerprint(chunks: Iterable[Chunk]) -> dict[str, str]:
    return {chunk.chunk_id: hashlib.sha256(chunk.text.encode()).hexdigest() for chunk in chunks}


def main():
    corpus = Path("data/corpus/clef-handbook")
    manifest = json.loads((corpus / "manifest.json").read_text())
    material = "".join(f"{d['doc_id']}:{d['sha256']}\n" for d in manifest["documents"])
    assert hashlib.sha256(material.encode()).hexdigest() == manifest["corpus_sha256"]

    docs = load_corpus(corpus)
    chunks = [chunk for doc in docs for chunk in chunk_document(doc)]
    signature = fingerprint(chunks)
    assert len(signature) == len(chunks) == 254
    reversed_docs = fingerprint(chunk for doc in reversed(docs) for chunk in chunk_document(doc))
    reloaded_docs = fingerprint(
        chunk for doc in load_corpus(corpus) for chunk in chunk_document(doc)
    )
    assert reversed_docs == reloaded_docs == signature

    rows = Path("data/testsets/rag-policy-v1.jsonl").read_text().splitlines()
    queries = [json.loads(row)["input"]["question"] for row in rows]
    first = Bm25Retriever(chunks)
    second = Bm25Retriever(chunks[::-1])
    assert all(first.search(question, 5) == second.search(question, 5) for question in queries)

    rechunked = fingerprint(chunk for doc in docs for chunk in chunk_document(doc, 60, 10))
    changed = sorted(
        key for key in signature.keys() & rechunked if signature[key] != rechunked[key]
    )
    assert changed
    doc = next(doc for doc in docs if doc.doc_id == "vacation-and-sick-leave")
    updated = replace(doc, text="# New introduction\nA new policy paragraph.\n\n" + doc.text)
    first_id = f"{doc.doc_id}#0"
    assert signature[first_id] != fingerprint(chunk_document(updated))[first_id]

    print(
        json.dumps(
            {
                "documents": len(docs),
                "chunks": len(chunks),
                "different_text_under_same_id_after_rechunk": len(changed),
                "chunks_after_60_word_10_overlap": len(rechunked),
                "prepend_section_reuses_id_for_other_text": first_id,
                "canonical_id_and_text_sha256": hashlib.sha256(
                    json.dumps(signature, sort_keys=True).encode()
                ).hexdigest(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
