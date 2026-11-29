"""Shapes the RAG plugin gives to the core's generic dictionaries.

Test case:   input    = RagInput     {"question"}
             expected = RagExpected  {"answerable", "relevant_doc_ids", "reference_answer"?}
Observation: payload  = RagResponse  {"answer", "refused"?, "contexts": [...], ...}

Any RAG endpoint that returns this response shape can be evaluated. Extra
response fields are allowed and kept in the raw observation.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RagInput(BaseModel):
    question: str

    @field_validator("question")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be empty")
        return value


class RagExpected(BaseModel):
    answerable: bool
    relevant_doc_ids: list[str] = Field(default_factory=list)
    reference_answer: str | None = None  # for human reviewers; no check scores it

    @model_validator(mode="after")
    def _labels_match_answerability(self) -> RagExpected:
        if self.answerable and not self.relevant_doc_ids:
            raise ValueError("an answerable question must name at least one relevant document")
        if not self.answerable and self.relevant_doc_ids:
            raise ValueError("an unanswerable question cannot have relevant documents")
        return self


class RetrievedContext(BaseModel):
    model_config = ConfigDict(extra="allow")

    chunk_id: str
    doc_id: str
    text: str
    title: str | None = None
    score: float | None = None


class RagResponse(BaseModel):
    model_config = ConfigDict(extra="allow", hide_input_in_errors=True)

    answer: str
    refused: bool | None = None  # optional explicit flag; otherwise detected from the text
    contexts: list[RetrievedContext]

    @model_validator(mode="before")
    @classmethod
    def _require_non_blank_answer(cls, raw: Any) -> Any:
        if isinstance(raw, dict):
            answer = raw.get("answer")
            # The blank-answer exception requires a literal JSON true before bool coercion.
            if isinstance(answer, str) and not answer.strip() and raw.get("refused") is not True:
                raise ValueError("a non-refusal must contain a non-blank answer")
        return raw

    @model_validator(mode="after")
    def _consistent_chunk_text(self) -> RagResponse:
        text_by_id: dict[str, str] = {}
        for rank, chunk in enumerate(self.contexts, start=1):
            if text_by_id.setdefault(chunk.chunk_id, chunk.text) != chunk.text:
                raise ValueError(f"rank {rank} repeats a chunk_id with different text")
        return self
