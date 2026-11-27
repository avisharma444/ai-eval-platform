"""Enumerations shared by the evaluation core."""

from enum import StrEnum


class Verdict(StrEnum):
    """Outcome of one check.

    PASS / FAIL: the check ran and its condition held / did not hold.
    NOT_APPLICABLE: the check cannot meaningfully apply; never a score of 0.
    ERROR: the connector or the check failed; counts as a failure.
    """

    PASS = "PASS"
    FAIL = "FAIL"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    ERROR = "ERROR"


class CheckScope(StrEnum):
    CASE = "CASE"  # evaluated once per test case
    RUN = "RUN"  # evaluated once over all observations of a run


class Aggregation(StrEnum):
    """How the core rolls case-level results up into one metric value."""

    MEAN_SCORE = "MEAN_SCORE"  # mean of scores over PASS/FAIL results
    PASS_RATE = "PASS_RATE"  # passes / (passes + fails + errors)


class MetricStatus(StrEnum):
    OK = "OK"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class GateStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class CertificationStatus(StrEnum):
    CERTIFIED = "CERTIFIED"
    NOT_CERTIFIED = "NOT_CERTIFIED"
