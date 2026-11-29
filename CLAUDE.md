@AGENTS.md

## Claude Code specifics

- Path-scoped rules live in `.claude/rules/` and load when you touch matching files.
- Hooks in `.claude/settings.json`:
  - `protect-files.sh` blocks edits to `.env*`, published dataset snapshots
    (`data/testsets/rag-policy-v1.jsonl`) and `docs/REQUIREMENTS.md`. If one blocks you,
    stop and ask the human; do not work around it.
  - `post-edit-check.sh` runs ruff on edited Python files and the import-boundary
    test after any edit under `backend/app/core/`. Fix what it reports before
    moving on.
- Subagents in `.claude/agents/`:
  - `independent-reviewer` (read-only): run it on every change to `app/core`,
    dataset lifecycle or certification before calling the work done.
  - `test-engineer`: writes adversarial tests from the requirements, never
    implementation code.
- Skills in `.claude/skills/`: `/implement-feature`, `/review-architecture`,
  `/verify-assignment`.
- Keep `AI_LOG.md` current as you go. Record real mistakes only, with how they
  were caught. Never invent incidents.
