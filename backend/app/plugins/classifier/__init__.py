"""The minimal second plugin (ADR 0004): binary classifiers behind a prediction endpoint.

Its only job is to prove R-02: a second, opposite-shaped pattern (run-level metrics,
numeric payloads, no LLM) added with no change under `app/core`. It is an
extensibility proof, not an implementation of Option C: there is no calibration, PSI
or equal-opportunity gap, and no deployed target.
"""

from app.plugins.classifier.plugin import ClassifierPlugin

__all__ = ["ClassifierPlugin"]
