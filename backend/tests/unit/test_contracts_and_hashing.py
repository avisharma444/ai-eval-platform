import pytest
from pydantic import ValidationError

from app.core.contracts import CheckResult, Observation, TestCase
from app.core.enums import Verdict
from app.core.hashing import dataset_checksum, derive_seed


@pytest.mark.parametrize("verdict", [Verdict.NOT_APPLICABLE, Verdict.ERROR])
def test_not_applicable_and_error_results_cannot_carry_a_score(verdict):
    with pytest.raises(ValidationError, match="cannot carry a score"):
        CheckResult(check_id="c", verdict=verdict, score=0.0, reason="why")


def test_result_requires_non_empty_reason():
    with pytest.raises(ValidationError, match="non-empty reason"):
        CheckResult(check_id="c", verdict=Verdict.PASS, score=1.0, reason="   ")


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_score_must_be_finite(bad):
    with pytest.raises(ValidationError, match="finite"):
        CheckResult(check_id="c", verdict=Verdict.PASS, score=bad, reason="why")


def test_observation_has_exactly_one_of_payload_or_error():
    with pytest.raises(ValidationError):
        Observation(case_id="a", payload=None, latency_ms=1.0)
    with pytest.raises(ValidationError):
        Observation(case_id="a", payload={}, latency_ms=1.0, error="boom")


def _cases():
    return [TestCase(id="b", input={"y": 2, "x": 1}, expected={"k": "v"}),
            TestCase(id="a", input={"q": "z"}, metadata={"tag": "t"})]


def test_checksum_ignores_key_order_and_case_order():
    reordered = [TestCase(id="a", input={"q": "z"}, metadata={"tag": "t"}),
                 TestCase(id="b", input={"x": 1, "y": 2}, expected={"k": "v"})]

    assert dataset_checksum(_cases()) == dataset_checksum(reordered)
    assert dataset_checksum(_cases()).startswith("sha256:")


def test_checksum_changes_when_any_case_content_changes():
    base = dataset_checksum(_cases())
    edited = _cases()
    edited[1] = TestCase(id="a", input={"q": "z"}, metadata={"tag": "changed"})

    assert dataset_checksum(edited) != base


def test_checksum_rejects_duplicate_case_ids():
    with pytest.raises(ValueError, match="duplicate"):
        dataset_checksum([TestCase(id="a", input={}), TestCase(id="a", input={"x": 1})])


def test_derived_seeds_are_stable_and_distinct():
    assert derive_seed(42, "metric", "x") == derive_seed(42, "metric", "x")
    assert derive_seed(42, "metric", "x") != derive_seed(42, "metric", "y")
    assert derive_seed(42, "metric", "x") != derive_seed(43, "metric", "x")
