# 0002 — Verdicts, errors and aggregation

**Status:** accepted

**Context.** The brief says not applicable is never 0, and an error counts as a
fail. The first design draft did not say what an error does to a *score*
aggregate such as mean context recall.

**Decision.**

- `NOT_APPLICABLE` is excluded from every numerator and denominator.
- `ERROR` is excluded from score means (scoring it 0 would be the same
  fabrication as scoring N/A as 0) but counts as a failure everywhere a
  failure is counted: pass rate, error rate, and certification. With the
  default `max_error_rate: 0`, any error on a gated metric fails certification.
- A gated metric with no applicable results is `INSUFFICIENT_EVIDENCE` and fails.
- Connector failures produce `ERROR` results for that case's checks without
  calling them.

**Consequences.** A run can never certify by having its hard cases crash. A
policy that tolerates some errors (`max_error_rate > 0`) has to say so
explicitly, and the report shows the error count beside the mean.
