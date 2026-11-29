from __future__ import annotations

import httpx

from app.core.contracts import ApplicationPlugin
from app.plugins.rag.checks import (
    ContextPrecisionAtK,
    ContextRecall,
    MeanReciprocalRank,
    RefusalCorrectness,
    RefusalOnAnswerable,
    RefusalOnUnanswerable,
)
from app.plugins.rag.connector import HttpRagConnector


class RagPlugin(ApplicationPlugin):
    id = "rag"
    version = "1.1.0"
    name = "RAG chatbot"
    description = "Document-label retrieval and pooled and subgroup refusal behavior."

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._connector = HttpRagConnector(transport=transport)
        self._checks = [ContextPrecisionAtK(), ContextRecall(), MeanReciprocalRank(),
                        RefusalCorrectness(), RefusalOnAnswerable(), RefusalOnUnanswerable()]

    def connectors(self):
        return [self._connector]

    def checks(self):
        return list(self._checks)
