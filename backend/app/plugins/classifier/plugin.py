from __future__ import annotations

import httpx

from app.core.contracts import ApplicationPlugin
from app.plugins.classifier.checks import Accuracy, Auc, SelectionRateRatio
from app.plugins.classifier.connector import HttpPredictionConnector


class ClassifierPlugin(ApplicationPlugin):
    id = "classifier"
    version = "1.0.0"
    name = "Binary classifier"
    description = ("Accuracy per case; AUC with an interval and a selection-rate ratio "
                   "over the run. Fairness is not applicable without a declared sensitive "
                   "attribute.")

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._connector = HttpPredictionConnector(transport=transport)
        self._checks = [Accuracy(), Auc(), SelectionRateRatio()]

    def connectors(self):
        return [self._connector]

    def checks(self):
        return list(self._checks)
