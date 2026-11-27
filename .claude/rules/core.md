---
paths:
  - "backend/app/core/**"
---

# Rules for the evaluation core

- The core knows only: test cases, observations, checks, check results, metrics,
  policies, decisions and manifests. Words like question, chunk, retrieval,
  conversation, turn, prediction, label or probability must not appear in core
  type or field names.
- Imports allowed: the standard library, `pydantic`, and other `app.core` modules.
  Nothing else (no `app.plugins`, `app.api`, `app.persistence`, `fastapi`,
  `sqlalchemy`, `httpx`, `numpy`).
- Every public function that touches randomness takes an explicit seed.
- Every exception raised by plugin code (connector or check) is caught at the
  orchestrator boundary and turned into an `ERROR` result with the exception type
  and message. Exceptions from the core's own bugs are not swallowed.
- Output ordering must be deterministic: cases in dataset order, checks in
  registration order.
- A change here needs a test in `backend/tests/unit/` and a pass from the
  `independent-reviewer` agent.
