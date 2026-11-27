from __future__ import annotations

import httpx

from app.core.contracts import ApplicationPlugin
from app.plugins.rag.checks import (
    ContextPrecisionAtK,
    ContextRecall,
    MeanReciprocalRank,
    RefusalCorrectness,
)
from app.plugins.rag.connector import HttpRagConnector


class RagPlugin(ApplicationPlugin):
    id = "rag"
    version = "1.0.0"
    name = "RAG chatbot"
    description = "Retrieval precision@k, context recall, MRR and refusal correctness."

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._connector = HttpRagConnector(transport=transport)
        self._checks = [ContextPrecisionAtK(), ContextRecall(), MeanReciprocalRank(),
                        RefusalCorrectness()]

    def connectors(self):
        return [self._connector]

    def checks(self):
        return list(self._checks)
