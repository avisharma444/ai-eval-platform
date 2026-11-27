# AI usage log

Kept during the build, not reconstructed at the end. Only real interactions and
real mistakes are recorded.

## Tools

| Tool | Used for |
|------|----------|
| ChatGPT | First drafts of the V1 system design and the agent-harness plan. *(Inferred from the `utm_source=chatgpt.com` links in the drafts; confirm or correct.)* |
| Claude Code (Claude Opus 5.5, desktop app) | Reviewing the drafts against the brief, writing the harness (`AGENTS.md`, `CLAUDE.md`, rules, agents, skills, hooks), requirements traceability docs, and the Phase 1 core with tests. |

## Rules files written for the AI

- `AGENTS.md`: shared instructions and the 14 architectural invariants.
- `CLAUDE.md`: imports `AGENTS.md`, adds Claude Code specifics.
- `.claude/rules/{core,plugins,testing}.md`: path-scoped rules.
- `.claude/agents/{independent-reviewer,test-engineer}.md`.
- `.claude/skills/{implement-feature,review-architecture,verify-assignment}/SKILL.md`.
- `.claude/hooks/{protect-files,post-edit-check}.sh`, wired in `.claude/settings.json`.

## Places the AI was wrong

Candidates so far. Pick the two strongest for the final submission.

### W-1 — The design draft deferred a mandatory requirement (uncertainty)

- **What the AI proposed:** V1 scope excluded "advanced statistical certification
  policies", and `MetricResult` had no field for an interval or confidence.
- **Why it was wrong:** the brief lists "uncertainty stated where it exists:
  intervals, and low-confidence flags instead of guesses" under what the system
  must demonstrate, for every option, not just Option C.
- **How it was caught:** requirement traceability. Claude Code transcribed the
  brief into numbered requirements (`docs/REQUIREMENTS.md`) and mapped each to
  the design; R-16 had no home.
- **Fix:** seeded bootstrap intervals and low-confidence flags in the generic
  aggregation, plus borderline flags in certification. Tests:
  `test_aggregation.py::test_small_sample_is_flagged_low_confidence`,
  `test_certification.py::test_gate_is_borderline_when_interval_straddles_threshold`.

### W-2 — The design draft's contracts could not represent a crashed target

- **What the AI proposed:** `Connector.execute()` returns an `Observation` with
  `payload` and `latency_ms`, and no error field.
- **Why it was wrong:** the draft's own definition of done says "target endpoint
  crashes → recorded as ERROR", but a crash produces no observation in that
  contract. Connectors also reported their own latency, so p50/p95 would mean
  different things per plugin.
- **How it was caught:** walking each definition-of-done scenario through the
  contracts before writing code.
- **Fix:** connectors return `ConnectorOutput`; the core times the call and builds
  the `Observation`, with an `error` field for exceptions, timeouts and contract
  violations. Test:
  `test_orchestrator.py::test_connector_crash_becomes_error_results_not_exception`.
### W-3 — Claude's immutability guard could be bypassed after a rollback (strongest candidate)

- **What the AI wrote:** a SQLAlchemy `before_flush` guard meant to stop any change
  to a published dataset version. It decided "was this version already
  published?" from the ORM's in-memory attribute history.
- **Why it was wrong:** that history is empty once an object has been expired,
  which happens after every rollback. An expired published version could then
  have its checksum overwritten, or its `status` set back to `DRAFT` (silently
  unpublishing it), and the guard let both through. This would have broken R-03,
  the core promise that published test sets are frozen.
- **How it was caught:** a test written *before* the guard was trusted,
  `test_published_cases_cannot_change_even_when_the_service_is_bypassed`, tries
  four ways around the service. The third (forging the checksum after a rollback)
  did not raise. 21 of 22 lifecycle tests passed; the one that failed was the one
  that mattered.
- **Fix:** the guard reads the stored status from the database inside the flush
  instead of trusting in-memory state. Regression tests:
  `test_a_published_version_cannot_be_unpublished_by_resetting_its_status`,
  `test_a_case_cannot_be_moved_out_of_a_published_version`. The exact original
  logic is one of the injected bugs in `scripts/mutation_check.py`, so it cannot
  quietly come back.

### Tooling note (not an AI error) — Alembic autogenerate emitted an unimportable migration

Alembic's autogenerate rendered the JSONB variant as
`postgresql.JSONB(astext_type=Text())` without importing `Text`, so
`alembic upgrade` would have crashed with `NameError` at deploy time. Caught by
`tests/integration/test_migrations.py` (written before the migration was
trusted), then fixed by hand. Generated code, from AI or from tools, gets a test
that runs it.

## Consequential prompts

### P-1 — Review the V1 design and harness plan against the brief, then build the foundation

- **Tool:** Claude Code
- **Prompt:** the assignment PDF plus both design drafts (V1 system design;
  agent-harness plan), pasted without further instruction.
- **AI proposal:** keep the architecture; fix four gaps (uncertainty, connector
  failure representation, core-measured latency, ERROR semantics in aggregates);
  trim the harness from five agents to two; start with the core contracts and a
  fixture plugin.
- **Human review:** *(to fill in: what you accepted, rejected or changed)*
- **Verification:** 70 tests passed; ruff clean. Tests and implementation were
  written in the same pass, not strictly tests-first, so a green run alone
  proved little. To compensate, `scripts/mutation_check.py` injects nine
  deliberate bugs into the core (N/A scored as 0, errors ignored by
  certification, insufficient evidence passing, connector and check exceptions
  escaping, core importing a plugin, mean latency, order-dependent checksum,
  unseeded bootstrap). All nine were caught, each by the test written for that
  rule. Both hooks were exercised: the protect hook blocked writes to a published
  dataset, `.env` and `docs/REQUIREMENTS.md`; the post-edit hook blocked a core
  file that imported `app.plugins`.
- **Issues found:** ruff flagged `(str, Enum)` (switched to `StrEnum`) and two
  long lines. No logic defects surfaced.

### P-2 — Scope decision, then the dataset lifecycle

- **Tool:** Claude Code
- **Prompt:** "Option A + 2nd plugin" (answering Claude's question about the
  brief's scope ambiguity).
- **AI proposal:** record the decision (ADR 0004); pick a classifier slice as
  the second plugin because it is the opposite shape to RAG (run-level metrics,
  no LLM); then build Phase 2: models, review workflow, immutable publication,
  ORM guard, Alembic migration, tests first.
- **Human review:** *(to fill in)*
- **Verification:** lifecycle tests written first and run red (module missing);
  then 21/22 green, exposing W-3; after the fix 100 tests pass, ruff clean,
  15/15 injected bugs caught.
- **Issues found:** W-3 (guard bypass), the Alembic `NameError`.
- **References:** `backend/app/services/datasets.py`,
  `backend/app/persistence/guards.py`, `backend/tests/integration/`,
  `docs/decisions/0004-*.md`, `docs/decisions/0005-review-rules.md`.

<!-- Template for new entries

### P-n — <title>

- **Tool:**
- **Objective:**
- **Prompt:** (verbatim or close to it)
- **AI proposal:**
- **Human review:** accepted / rejected / modified, and why
- **Verification:** tests run and their actual result
- **Issues found:**
- **Resolution:**
- **References:** files, commits, tests
-->
