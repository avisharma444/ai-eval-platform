"""HTTP API of the demo RAG bot (the Option A application under test).

    POST /query   {"question": str, "top_k": int}
              ->  {"answer", "refused", "contexts": [{chunk_id, doc_id, title, text, score}],
                   "generator": {...}, "generation": {...}, "retrieval": {...}}
    GET  /health  corpus, index and generator summary (never the API key or token)

Run with:  RAG_CORPUS_DIR=data/corpus/clef-handbook uvicorn --factory rag_demo.app:create_app

Configuration (environment):
    RAG_GENERATOR       "extractive" (default, no LLM) or "llm" (OpenRouter)
    OPENROUTER_API_KEY  required when RAG_GENERATOR=llm
    RAG_LLM_MODEL, RAG_LLM_PROVIDER   override the pinned model and its provider
    RAG_MIN_COVERAGE    coverage gate; default 0.5 for extractive, 0 (off) for llm
    RAG_CHUNK_WORDS, RAG_CHUNK_OVERLAP, RAG_CORPUS_DIR
    RAG_API_TOKEN       if set, /query needs "Authorization: Bearer <token>" (401 otherwise);
                        a deployment with an LLM key sets it so strangers cannot spend the key.
                        Set but blank is a startup error, never an open endpoint.

Refusal. A question whose retrieval finds nothing is refused without calling the
generator. Otherwise the coverage gate refuses when the best chunk covers less than
`min_coverage` of the question's IDF-weighted terms. The extractive baseline cannot
judge whether text answers a question, so it relies on that gate (0.5, fixed before
any evaluation). The LLM generator judges the excerpts itself, so the gate is off
by default in LLM mode (see docs/decisions/0007-llm-generator.md).

A generation failure returns HTTP 502, which the evaluator records as ERROR.
"""

from __future__ import annotations

import hmac
import os
from pathlib import Path
from typing import Protocol

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

from rag_demo.corpus import Chunk, chunk_document, corpus_checksum, load_corpus
from rag_demo.generator import REFUSAL, ExtractiveGenerator, Generation
from rag_demo.llm import GenerationError, LlmGenerator, LlmSettings
from rag_demo.retriever import Bm25Retriever


class Generator(Protocol):
    mode: str

    def generate(self, question: str, chunks: list[Chunk]) -> Generation: ...

    def describe(self) -> dict: ...


class QueryRequest(BaseModel):
    question: str
    top_k: int = Field(default=5, ge=1, le=20)

    @field_validator("question")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be empty")
        return value


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _generator_from_env(retriever: Bm25Retriever) -> Generator:
    mode = _env("RAG_GENERATOR", "extractive")
    if mode == "extractive":
        return ExtractiveGenerator(retriever)
    if mode == "llm":
        key = os.environ.get("OPENROUTER_API_KEY", "")
        if not key:
            raise RuntimeError("RAG_GENERATOR=llm needs OPENROUTER_API_KEY in the environment")
        defaults = LlmSettings()
        settings = LlmSettings(model=_env("RAG_LLM_MODEL", defaults.model),
                               provider=_env("RAG_LLM_PROVIDER", defaults.provider))
        return LlmGenerator(key, settings)
    raise RuntimeError(f"unknown RAG_GENERATOR {mode!r}; use 'extractive' or 'llm'")


def _api_token(explicit: str | None) -> str | None:
    token = explicit if explicit is not None else os.environ.get("RAG_API_TOKEN")
    if token is None:
        return None
    if not token.strip():
        raise RuntimeError("RAG_API_TOKEN is set but blank; unset it or give it a value")
    return token.strip()


def create_app(
    corpus_dir: Path | str | None = None,
    *,
    chunk_words: int | None = None,
    overlap: int | None = None,
    min_coverage: float | None = None,
    generator: Generator | None = None,
    api_token: str | None = None,
) -> FastAPI:
    api_token = _api_token(api_token)
    corpus_dir = Path(corpus_dir or _env("RAG_CORPUS_DIR", "data/corpus/clef-handbook"))
    chunk_words = chunk_words or int(_env("RAG_CHUNK_WORDS", "120"))
    overlap = overlap if overlap is not None else int(_env("RAG_CHUNK_OVERLAP", "30"))

    documents = load_corpus(corpus_dir)
    chunks = [c for d in documents for c in chunk_document(d, chunk_words, overlap)]
    retriever = Bm25Retriever(chunks)
    generator = generator or _generator_from_env(retriever)
    default_gate = "0.5" if generator.mode == "extractive" else "0"
    min_coverage = (min_coverage if min_coverage is not None
                    else float(_env("RAG_MIN_COVERAGE", default_gate)))
    settings = {"chunk_words": chunk_words, "overlap": overlap, "min_coverage": min_coverage,
                "method": "bm25", "k1": retriever.k1, "b": retriever.b}

    app = FastAPI(title="Clef handbook RAG demo", version="0.3.0")

    def require_token(authorization: str | None = Header(default=None)) -> None:
        if api_token is None:
            return
        scheme, _, supplied = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(
                supplied.strip().encode(), api_token.encode()):
            raise HTTPException(status_code=401, detail="missing or invalid bearer token",
                                headers={"WWW-Authenticate": "Bearer"})

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "documents": len(documents), "chunks": len(chunks),
                "build": {"revision": os.environ.get("RENDER_GIT_COMMIT", "").strip() or "unknown"},
                "corpus_sha256": corpus_checksum(corpus_dir), "retrieval": settings,
                "generator": generator.describe(),
                "auth": "bearer token required for /query" if api_token else "none"}

    @app.post("/query", dependencies=[Depends(require_token)])
    def query(request: QueryRequest) -> dict:
        hits = retriever.search(request.question, k=request.top_k)
        coverage = retriever.coverage(request.question, hits[0][0]) if hits else 0.0
        if not hits or hits[0][1] <= 0:
            result = Generation(REFUSAL, True, [], {"skipped": "retrieval found no text"})
        elif coverage < min_coverage:
            result = Generation(REFUSAL, True, [], {
                "skipped": f"coverage gate: {coverage:.3f} < {min_coverage}"})
        else:
            try:
                result = generator.generate(request.question, [c for c, _ in hits])
            except GenerationError as exc:
                raise HTTPException(status_code=502,
                                    detail=f"answer generation failed: {exc}") from exc
        return {
            "answer": result.answer,
            "refused": result.refused,
            "contexts": [{"chunk_id": c.chunk_id, "doc_id": c.doc_id, "title": c.title,
                          "heading": c.heading, "text": c.text, "score": score}
                         for c, score in hits],
            "generator": generator.describe(),
            "generation": result.record,
            "retrieval": {**settings, "top_score": hits[0][1] if hits else 0.0,
                          "coverage": round(coverage, 4)},
        }

    return app
