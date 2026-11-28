# Open questions

Questions the brief leaves open. Kept out of `docs/REQUIREMENTS.md` (which is
protected) so they can be updated as they are answered.

| ID | Question | Status |
|----|----------|--------|
| Q-1 | Scope: all three options, or the core plus one? | **Decided:** Option A in full plus a minimal classifier plugin. See `decisions/0004-scope-option-a-plus-minimal-plugin.md`. |
| Q-2 | Option A's document set is "provided" by the reviewers. Do we have it? | **Decided:** they will not provide it; using the public CC0 Clef employee handbook (38 docs). See `decisions/0006-option-a-corpus-and-relevance.md`. |
| Q-3 | Hosting target for backend, frontend and database. | **Decided (owner, 2026-11-27):** Render free plan for the bot, backend and frontend; Neon free Postgres. See `decisions/0008-hosting.md` and `DEPLOYMENT.md`. |
| Q-4 | LLM provider and pinned model for the RAG bot and for test-case generation. | **Decided for the bot:** OpenRouter, `openai/gpt-4o-mini-2024-07-18`, provider and decoding pinned, $3 key limit. See `decisions/0007-llm-generator.md`. Test-case generation and any LLM judge: not yet decided. |
| Q-5 | No local PostgreSQL (Docker daemon not running). Tests use SQLite; Postgres-specific behaviour is unverified until Docker or a hosted database is available. | **Resolved (2026-11-28).** `backend/tests/postgres` passed 9/9 on the owner's Neon database (PostgreSQL 18.7, us-west-2): migrations match the models and downgrade cleanly, partial unique index, JSONB round trip, immutability guard, raw-SQL tampering caught, a full run through the API, `INSUFFICIENT_EVIDENCE` stored, largest seed, restart recovery. Throwaway schema dropped afterwards. |
| Q-6 | Release thresholds for the RAG bot, in particular p95 latency. The runs so far use an illustrative policy (p95 ≤ 2,000 ms), which the LLM bot fails at about 2.4–2.7 s. | **Decided (owner, 2026-11-28):** `rag-release` v1. p95 ≤ 5,000 ms; precision@5 ≥ 0.4, recall ≥ 0.9, MRR ≥ 0.85; refusal ≥ 0.95; no errors. See `decisions/0010-release-policy.md`. |
