"""Shapes the classifier plugin gives to the core's generic dictionaries.

Test case:   input    = ClassifierInput     {"features": {...}}
             expected = ClassifierExpected  {"label": 0 | 1}
             metadata may hold a sensitive attribute (e.g. "group"), never sent to the model
Observation: payload  = PredictionResponse  {"score": P(label = 1)}, extra fields kept

Any endpoint that answers POST {"features"} with {"score"} in [0, 1] can be evaluated.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, field_validator


class ClassifierInput(BaseModel):
    features: dict[str, Any] = Field(min_length=1)


class ClassifierExpected(BaseModel):
    label: StrictInt

    @field_validator("label")
    @classmethod
    def _binary(cls, value: int) -> int:
        if value not in (0, 1):
            raise ValueError("label must be 0 or 1")
        return value


class PredictionResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    score: StrictFloat | StrictInt = Field(ge=0, le=1, allow_inf_nan=False)
