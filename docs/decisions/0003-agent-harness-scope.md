# 0003 — Agent harness scope

**Status:** accepted

**Context.** The harness draft proposed five subagents (architect, backend,
frontend, test, reviewer), four skills, five rules files and third-party
methodology plugins (Superpowers, ECC).

**Decision.** Keep what adds a capability the main session lacks:

- `independent-reviewer`: read-only, no stake in the code. The most valuable agent.
- `test-engineer`: writes tests only, from requirements rather than implementation.
- Skills: `/implement-feature`, `/review-architecture`, `/verify-assignment`.
  `/prepare-demo` is deferred until there is something deployed to check.
- Rules: `core`, `plugins`, `testing`, path-scoped so they load only when relevant.
  Security and general rules live in `AGENTS.md`.
- Hooks: file protection (pre-edit) and ruff + import-boundary test (post-edit).

Dropped: separate backend/frontend/architect agents (the main session does that
work with full context; a fresh agent would re-derive it) and installing
third-party plugin packs (their workflows are borrowed into our own skills
instead, and nothing is installed that has not been read).

**Consequences.** Rules that matter most are enforced by tests and hooks, not only
by instructions: the core import boundary, dataset immutability and verdict
semantics all fail the build when broken.

**29 November 2026.** The owner committed the project-wide
`jmo-workflow@jmo-skills` plugin entry in `6c4d71c`. This changed the original
stance on installed third-party packs. The audit remediation plan was prepared
by following that plugin's interview instructions manually. The skill command
was unavailable in the session.
