---
paths:
  - "backend/tests/**"
---

# Rules for tests

- Tests encode the requirements. Name them after the behaviour, for example
  `test_not_applicable_is_excluded_from_mean_not_zero`.
- Never weaken, skip, xfail or delete an existing test to make a change pass. If a
  test is wrong, say why in the commit message and get human approval.
- Unit tests must not touch the network or a real LLM. Use the fixtures in
  `backend/tests/fixtures/`.
- Assert on verdicts and reasons, not only on scores.
- Every bug fix comes with a test that failed before the fix.
