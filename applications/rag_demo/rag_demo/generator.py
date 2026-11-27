"""Answer generation: the shared result type and the extractive baseline.

Two generators sit behind the same `generate(question, chunks)` interface:

- `ExtractiveGenerator` (this file): deterministic, no LLM. Returns the retrieved
  sentence that best matches the question. Kept as the no-LLM baseline and for
  running without an API key.
- `LlmGenerator` (`rag_demo/llm.py`): a pinned LLM through OpenRouter. This is the
  generator that satisfies the brief's "at least one LLM" requirement (R-17).

Retrieval and every retrieval score are independent of the generator. Refusal is
decided by the generator (an LLM judging the excerpts) unless the coverage gate in
`app.py` refuses first.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from rag_demo.corpus import Chunk
from rag_demo.retriever import Bm25Retriever, tokenize

REFUSAL = "I can't answer that from the Clef handbook."


@dataclass(frozen=True)
class Generation:
    answer: str
    refused: bool
    cited_chunk_ids: list[str]
    record: dict = field(default_factory=dict)  # what produced it; returned to the caller


class ExtractiveGenerator:
    mode = "extractive"

    def __init__(self, retriever: Bm25Retriever) -> None:
        self._retriever = retriever

    def generate(self, question: str, chunks: Sequence[Chunk]) -> Generation:
        terms = set(tokenize(question))
        best, best_score, source = "", 0.0, None
        for chunk in chunks:
            for sentence in re.split(r"(?<=[.!?])\s+", chunk.text):
                score = sum(self._retriever.idf(t) for t in set(tokenize(sentence)) & terms)
                if score > best_score:
                    best, best_score, source = sentence.strip(), score, chunk.chunk_id
        cited = [source] if source else []
        return Generation(answer=best or REFUSAL, refused=not best, cited_chunk_ids=cited,
                          record={"mode": self.mode, "cited_chunk_ids": cited})

    def describe(self) -> dict:
        return {"mode": self.mode, "model": None,
                "note": "deterministic extractive baseline; not an LLM"}
