---
paths:
  - "backend/app/plugins/**"
---

# Rules for application plugins

- A plugin may import from `app.core`. It must not import another plugin, and the
  core must never import it.
- Validate the target's raw response with a plugin-specific Pydantic schema inside
  the connector. A malformed response raises, which the core records as `ERROR`.
- A check that cannot apply to a case returns `NOT_APPLICABLE` with a reason that
  names what was missing (for example "no relevant documents labelled: question is
  unanswerable"). Never return a score of 0 for that.
- Evidence must let a reviewer see the cause without re-running anything: include
  the expected value, the observed value and the specific items that drove the
  verdict.
- Bump a check's `version` whenever its scoring logic changes.
- Any LLM call (generator, judge, simulated user) pins an exact model version and
  temperature, and records both in the observation or evidence.
