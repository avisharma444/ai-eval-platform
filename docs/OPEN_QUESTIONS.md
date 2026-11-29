# Open questions

Questions the brief leaves open. Kept out of `docs/REQUIREMENTS.md` (which is
protected) so they can be updated as they are answered.

| ID | Question | Status |
|----|----------|--------|
| Q-1 | Scope: all three options, or the core plus one? | **Project assumption:** Option A plus a minimal classifier plugin. Recruiter confirmation is pending. See ADR 0004 and the [clarification draft](../.plans/recruiter-clarification-draft.md). |
| Q-2 | Is a substitute corpus acceptable for Option A? | **Project assumption:** use the 38 public CC0 Clef handbook documents. Recruiter confirmation is pending. See ADR 0006 and the [clarification draft](../.plans/recruiter-clarification-draft.md). |
| Q-3 | Hosting target for backend, frontend and database. | **Decided (owner, 2026-11-27):** Render free plan for the bot, backend and frontend; Neon free Postgres. See `decisions/0008-hosting.md` and `DEPLOYMENT.md`. |
| Q-4 | LLM provider and pinned model for the RAG bot and for test-case generation. | **Decided for the bot:** OpenRouter, `openai/gpt-4o-mini-2024-07-18`, provider and decoding pinned, $3 key limit. See `decisions/0007-llm-generator.md`. Test-case generation and any LLM judge: not yet decided. |
| Q-5 | No local PostgreSQL (Docker daemon not running). Tests use SQLite; Postgres-specific behaviour is unverified until Docker or a hosted database is available. | **Resolved (2026-11-28).** `backend/tests/postgres` passed 9/9 on the owner's Neon database (PostgreSQL 18.7, us-west-2): migrations match the models and downgrade cleanly, partial unique index, JSONB round trip, immutability guard, raw-SQL tampering caught, a full run through the API, `INSUFFICIENT_EVIDENCE` stored, largest seed, restart recovery. Throwaway schema dropped afterwards. |
| Q-6 | Release thresholds for the RAG bot. | **Decided (owner, 2026-11-28):** p95 of successful calls after warm-up ≤ 5,000 ms, document-label precision@5 ≥ 0.4, recall ≥ 0.9, MRR ≥ 0.85, pooled refusal ≥ 0.95, and zero errors. v2 keeps the thresholds and adds scope. See ADR 0010. |
