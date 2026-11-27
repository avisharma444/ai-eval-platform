---
name: implement-feature
description: Plan, test first, implement, verify and review one feature of the evaluation platform. Use for any non-trivial change to backend or frontend code.
---

# Implement a feature

Follow these steps in order. Do not skip a step; say so if one does not apply.

1. **Scope.** Restate the feature in one sentence. List the requirement IDs from
   `docs/REQUIREMENTS.md` and the acceptance rows from
   `docs/ACCEPTANCE_CRITERIA.md` it serves. If none, ask whether it is in scope
   (see "Scope control" in `AGENTS.md`).
2. **Plan.** List the files you will touch and the public interface changes.
   Check the plan against the invariants in `AGENTS.md`. If it touches
   `backend/app/core`, explain why the change is generic and not
   application-specific.
3. **Tests first.** Write the tests (or delegate to the `test-engineer` agent).
   Run `make test` and confirm the new tests fail for the expected reason.
4. **Implement** the smallest change that makes them pass.
5. **Verify.** Run `make test` and `make lint`. Quote the summary lines.
6. **Review.** For changes to core, datasets, aggregation or certification,
   run the `independent-reviewer` agent and address every blocking finding.
7. **Document.** Tick the item in `docs/TASKS.md`, update the acceptance row's
   test reference, and update `docs/ARCHITECTURE.md` if an interface changed.
8. **Log.** If the AI proposed something wrong during this feature, or a prompt
   was consequential, add an entry to `AI_LOG.md` using its template.
9. **Report.** What changed, test results, what is not done or not verified.
