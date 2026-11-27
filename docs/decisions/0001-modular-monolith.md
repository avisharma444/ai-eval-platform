# 0001 — Modular monolith

**Status:** accepted

**Context.** 72-hour build, one developer with AI assistance, needs to be deployed
and demoed live. Evaluation runs are small (tens to low hundreds of cases).

**Decision.** One FastAPI backend with internal modules (`core`, `plugins`,
`services`, `persistence`, `api`), one PostgreSQL database, one React frontend, one
CLI. Background runs use a database-backed status plus an in-process task, not a
queue.

**Consequences.** Simple to deploy and reason about. Module boundaries are
enforced by tests rather than by process boundaries. If runs grow large, the
orchestrator can move behind a worker without changing contracts, because it
already takes a `RunSpec` and returns a `RunResult` with no web or database types.

**Rejected.** Kafka, Redis, Celery, Kubernetes, per-pattern microservices: none
is required by the brief and each costs hours to deploy.
