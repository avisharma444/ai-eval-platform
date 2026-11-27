"""Shapes the RAG plugin gives to the core's generic dictionaries.

Test case:   input    = RagInput     {"question"}
             expected = RagExpected  {"answerable", "relevant_doc_ids", "reference_answer"?}
Observation: payload  = RagResponse  {"answer", "refused"?, "contexts": [...], ...}

Any RAG endpoint that returns this response shape can be evaluated. Extra
response fields are allowed and kept in the raw observation.
"""

from __future__ import annotations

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
    model_config = ConfigDict(extra="allow")

    answer: str
    refused: bool | None = None  # optional explicit flag; otherwise detected from the text
    contexts: list[RetrievedContext]
