# Open questions

Questions the brief leaves open. Kept out of `docs/REQUIREMENTS.md` (which is
protected) so they can be updated as they are answered.

| ID | Question | Status |
|----|----------|--------|
| Q-1 | Scope: all three options, or the core plus one? | **Decided:** Option A in full plus a minimal classifier plugin. See `decisions/0004-scope-option-a-plus-minimal-plugin.md`. |
| Q-2 | Option A's document set is "provided" by the reviewers. Do we have it? If not, we generate a synthetic stand-in and say so. | Open |
| Q-3 | Hosting target for backend, frontend and database. | Open |
| Q-4 | LLM provider and pinned model for the RAG bot and for test-case generation. | Open |
| Q-5 | No local PostgreSQL (Docker daemon not running). Tests use SQLite; Postgres-specific behaviour is unverified until Docker or a hosted database is available. | Open |
