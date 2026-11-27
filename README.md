# AI evaluation and release-certification service

A pattern-agnostic service that runs frozen test sets against an AI application,
scores them with honest verdicts (pass / fail / not applicable / error), and
decides certified or not certified.

**Status:** Phase 1 (evaluation core) and Phase 2 (dataset lifecycle: review, immutable checksummed versions, migrations) are done. Scope: Option A (RAG) in full plus a minimal classifier plugin. Run persistence, the
first application option, the dashboard, the CLI and deployment come next. See
`docs/TASKS.md`.

## Run the tests

```bash
make setup   # Python 3.11+: creates backend/.venv and installs dev dependencies
make test
make lint
backend/.venv/bin/python scripts/mutation_check.py   # proves the tests catch injected bugs
```

## Where things are

| Path | What |
|------|------|
| `backend/app/core/` | The generic core: contracts, registry, orchestrator, aggregation, certification, hashing |
| `backend/app/plugins/` | Application plugins (connector + checks), one package per pattern |
| `backend/tests/architecture/` | Tests that keep the core free of application knowledge |
| `docs/REQUIREMENTS.md` | The brief as numbered requirements |
| `docs/ARCHITECTURE.md` | Design, flow of a run, verdict and certification semantics |
| `docs/ACCEPTANCE_CRITERIA.md` | Required behaviours mapped to the tests that prove them |
| `AGENTS.md`, `CLAUDE.md`, `.claude/` | Instructions, rules, agents, skills and hooks for AI-assisted development |
| `AI_LOG.md` | How AI was used, including where it was wrong |
