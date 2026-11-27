---
name: verify-assignment
description: Audit the whole repository against every requirement in docs/REQUIREMENTS.md and produce a compliance table with evidence. Use before a milestone, before the demo, and before submission.
---

# Verify assignment compliance

Produce a table with one row per requirement ID in `docs/REQUIREMENTS.md`.

For each requirement:

1. Find the evidence: the test that proves it (preferred), the code location
   that implements it, or the deployed URL / CLI command that demonstrates it.
2. Run what you cite. Tests: `backend/.venv/bin/pytest <path>::<test> -q`.
   CLI: run the command and record the exit code. Deployed URLs: fetch them.
3. Assign a status:
   - **Verified**: you ran the evidence in this session and it passed.
   - **Implemented, unverified**: code exists but no test or run proves it.
   - **Partial**: some of the requirement is met; say which part is missing.
   - **Missing**: nothing implements it.

Rules:

- Never mark a row Verified from reading code alone.
- Quote the test summary line or command output for each Verified row.
- A requirement with several parts (for example R-A3: precision@k, recall, MRR,
  refusal) is Verified only when every part is.
- End with the list of Missing and Partial rows ordered by how much of the grade
  they put at risk, and the single next task you recommend.

Write the result to `docs/COMPLIANCE.md` (overwrite) and summarise it in chat.
