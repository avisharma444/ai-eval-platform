"""Generic data contracts and plugin interfaces.

The core deliberately has no notion of what an application does. Anything
application-specific lives inside the `input`, `expected`, `payload` and
`evidence` dictionaries, whose shapes are defined and validated by plugins.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.enums import Aggregation, CheckScope, Verdict

# ---------------------------------------------------------------------------
# Data contracts
# ---------------------------------------------------------------------------


class TestCase(BaseModel):
    """One frozen test case. Plugins define the shape of `input` and `expected`."""

    __test__ = False  # not a pytest test class

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    input: dict[str, Any]
    expected: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ConnectorOutput(BaseModel):
    """What a connector returns. The core wraps it into an `Observation`."""

    payload: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)


class Observation(BaseModel):
    """The raw response of the application for one case, as captured by the core.

    Exactly one of `payload` and `error` is set. `latency_ms` is wall-clock time
    measured by the core around the connector call.
    """

    case_id: str
    payload: dict[str, Any] | None
    latency_ms: float | None
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _payload_xor_error(self) -> Observation:
        if (self.payload is None) == (self.error is None):
            raise ValueError("an observation has exactly one of payload or error")
        return self

    @property
    def ok(self) -> bool:
        return self.error is None


class Interval(BaseModel):
    """A two-sided confidence interval."""

    low: float
    high: float
    confidence: float = 0.95
    method: str

    @model_validator(mode="after")
    def _ordered(self) -> Interval:
        if self.low > self.high:
            raise ValueError("interval low must not exceed high")
        return self


class CheckResult(BaseModel):
    """The outcome of one check, with its reason and evidence.

    `case_id` is None for run-level checks. `observation_ref` is set by the core
    and points at the observation the result was computed from.
    """

    check_id: str
    case_id: str | None = None
    verdict: Verdict
    score: float | None = None
    interval: Interval | None = None
    reason: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    observation_ref: str | None = None

    @field_validator("reason")
    @classmethod
    def _reason_required(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("every check result needs a non-empty reason")
        return value

    @field_validator("score")
    @classmethod
    def _score_finite(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("score must be a finite number")
        return value

    @model_validator(mode="after")
    def _no_score_without_a_judgement(self) -> CheckResult:
        if self.verdict in (Verdict.NOT_APPLICABLE, Verdict.ERROR) and (
            self.score is not None or self.interval is not None
        ):
            raise ValueError(f"a {self.verdict.value} result cannot carry a score or interval")
        return self


class CaseContext(BaseModel):
    """Everything a case-level check may look at."""

    model_config = ConfigDict(frozen=True)

    case: TestCase
    observation: Observation
    check_config: dict[str, Any] = Field(default_factory=dict)


class RunContext(BaseModel):
    """Everything a run-level check may look at: all cases and observations, aligned."""

    model_config = ConfigDict(frozen=True)

    cases: tuple[TestCase, ...]
    observations: tuple[Observation, ...]
    check_config: dict[str, Any] = Field(default_factory=dict)
    seed: int


# ---------------------------------------------------------------------------
# Plugin interfaces
# ---------------------------------------------------------------------------


class Connector(ABC):
    """Knows how to call one kind of target and translate its response."""

    id: ClassVar[str]
    version: ClassVar[str]

    @abstractmethod
    async def execute(self, case: TestCase, config: dict[str, Any]) -> ConnectorOutput:
        """Send one case to the target. Raise on any failure; the core records it."""


class CaseCheck(ABC):
    """A check evaluated once per case."""

    id: ClassVar[str]
    version: ClassVar[str]
    description: ClassVar[str] = ""
    aggregation: ClassVar[Aggregation]
    scope: ClassVar[CheckScope] = CheckScope.CASE

    @abstractmethod
    async def evaluate(self, context: CaseContext) -> CheckResult: ...


class RunCheck(ABC):
    """A check evaluated once over the whole run (e.g. metrics that need every case)."""

    id: ClassVar[str]
    version: ClassVar[str]
    description: ClassVar[str] = ""
    scope: ClassVar[CheckScope] = CheckScope.RUN

    @abstractmethod
    async def evaluate(self, context: RunContext) -> CheckResult: ...


Check = CaseCheck | RunCheck


class ApplicationPlugin(ABC):
    """Bundles the connectors and checks for one application pattern."""

    id: ClassVar[str]
    version: ClassVar[str]
    name: ClassVar[str] = ""
    description: ClassVar[str] = ""

    @abstractmethod
    def connectors(self) -> Sequence[Connector]: ...

    @abstractmethod
    def checks(self) -> Sequence[Check]: ...
