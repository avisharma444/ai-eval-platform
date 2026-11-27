# Tasks

Foundational V1. Research-inspired extensions (metamorphic testing, differential
evaluation, adaptive sampling, regression comparison) start only after Phase 5.

## Phase 0 — Agent harness
- [x] `AGENTS.md`, `CLAUDE.md`, path-scoped rules
- [x] `independent-reviewer` and `test-engineer` agents
- [x] `/implement-feature`, `/review-architecture`, `/verify-assignment` skills
- [x] File-protection and post-edit hooks
- [x] Requirements transcribed with IDs; acceptance criteria mapped to tests
- [x] Mutation check (`scripts/mutation_check.py`): 9 injected core bugs, all caught
- [x] GitHub Actions (`.github/workflows/ci.yml`): lint, import boundary, tests, mutation check; first run green on 2026-11-27

## Phase 1 — Core (in memory)
- [x] Pydantic contracts and verdict enums
- [x] Connector, case-check, run-check and plugin interfaces
- [x] Plugin registry
- [x] Deterministic fixture plugin (test-only)
- [x] Orchestrator with error isolation, timeouts, bounded concurrency
- [x] Aggregation: N/A exclusion, pass/error rates, p50/p95, seeded bootstrap intervals
- [x] Certification engine and policy checksums
- [x] Canonical dataset checksum
- [x] Complete in-memory run → certification test

Phase 1 verification (2026-11-27): `make test` → 70 passed; `make lint` clean;
`scripts/mutation_check.py` → 9/9 injected bugs caught. The `independent-reviewer`
agent has not yet reviewed this code.

## Phase 2 — Persistence and dataset lifecycle
- [x] SQLAlchemy models + Alembic migration for datasets, versions and cases (run tables come with Phase 3)
- [x] Dataset creation and draft versions
- [x] Review workflow (every case starts unreviewed; edits clear review; rejected blocks publish)
- [x] Immutable publication with checksum; edit → new draft (service check + ORM flush guard)
- [x] Runs only against published versions (service refuses drafts; core re-verifies checksum)
- [x] Migration drift test (migrated schema == models) and downgrade test

Phase 2 verification (2026-11-27): `make test` → 100 passed; `make lint` clean;
`scripts/mutation_check.py` → 15/15 injected bugs caught (9 core, 6 lifecycle).
Tested on SQLite only; PostgreSQL unverified (Q-5). The `independent-reviewer`
agent has not yet reviewed Phase 1 or Phase 2.

## Phase 3 — Persistent evaluation pipeline
- [ ] Models + migration for applications, runs, observations, check results, metrics, policies, decisions
- [ ] Run service persisting observations, results, metrics, decisions separately
- [ ] Background execution (DB-backed status, no queue)
- [ ] REST API from `ARCHITECTURE.md`

## Phase 4 — Option A (scope decided, ADR 0004; pending Q-2, Q-4)
- [ ] RAG demo application (returns answer + retrieved chunks)
- [ ] RAG connector and checks: precision@k, recall, MRR, refusal
- [ ] ≥30 reviewed questions, ≥8 unanswerable
- [ ] One certified and one not-certified run

## Phase 5 — Product and delivery
- [ ] Dashboard, dataset review UI, two-click failure drill-down
- [ ] CLI with exit codes 0 / 1
- [ ] Deploy backend, frontend, database (pending Q-3)
- [ ] Minimal classifier plugin (ADR 0004): prediction connector, run-level AUC with interval, fairness N/A without sensitive attribute; zero changes under `app/core`
- [ ] README, technical doc, architecture diagram, reflection
