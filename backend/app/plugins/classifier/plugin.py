from __future__ import annotations

import httpx

from app.core.contracts import ApplicationPlugin
from app.plugins.classifier.checks import (
    F1,
    Accuracy,
    AccuracyBootstrap,
    Auc,
    BrierScore,
    EqualOpportunityGap,
    Psi,
    SelectionRateRatio,
)
from app.plugins.classifier.connector import HttpPredictionConnector


class ClassifierPlugin(ApplicationPlugin):
    id = "classifier"
    version = "1.1.0"
    name = "Binary classifier"
    description = ("Per-case accuracy and run-level discrimination, accuracy, calibration, "
                   "fairness and score drift.")

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._connector = HttpPredictionConnector(transport=transport)
        self._checks = [
            Accuracy(), Auc(), SelectionRateRatio(), F1(), AccuracyBootstrap(), BrierScore(),
            EqualOpportunityGap(), Psi(),
        ]

    def connectors(self):
        return [self._connector]

    def checks(self):
        return list(self._checks)
