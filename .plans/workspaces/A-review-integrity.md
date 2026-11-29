# Workspace A: review and publication integrity

You are continuing one workstream of the audit remediation of `ai-eval-platform`. That
project is a deployed, pattern-agnostic AI evaluation and release-certification service:
- FastAPI backend, React dashboard, CLI;
- RAG plugin as Option A, plus a minimal classifier plugin.

You start without earlier context. Read these first, in this order:
1. `.plans/TASKS.md`: the rules (§1), file ownership (§3), shared contracts (§4) and
   plan (§5).
2. `.plans/audit-remediation-spec.md` §1 (decisions D1–D6) and §3.1.
3. `.plans/audit/FINDINGS.md`, AUD-001 and AUD-002.
4. `AGENTS.md`: the invariants and the definition of done.
5. `docs/REQUIREMENTS.md`: R-03, R-04 and R-15.

## Findings and goal

**AUD-001.** An approval sent from a stale view of a case marked edited content
APPROVED, and it then published.

**AUD-002.** On PostgreSQL, a publish raced a committed edit and produced a PUBLISHED
version with an UNREVIEWED case and a mismatched checksum.

**Goal:**
- a review applies only to the content the reviewer saw;
- publication and draft changes are serialised;
- a fresh reader never sees an invalid published version.

## Where you work and the branch

**The implementation already exists, uncommitted,** in the coordinator checkout
`~/Desktop/github_projects/ai-eval-platform`. That checkout is on the integration branch
`submission/hardening`, whose head `6c4d71c` holds the plan (`.plans/`) and the committed
plugin entry in `.claude/settings.json`. Work there, not in a new worktree, or the
uncommitted changes are lost.

1. **Check the starting point.**
   - `git branch --show-current` prints `submission/hardening`.
   - `git log --oneline -1` shows `6c4d71c`.
   - `git status --short` shows only the A files listed below as modified. Nothing under
     `.plans/` or `.claude/` should appear.
2. **Leave the plugin entry alone.** The `jmo-workflow@jmo-skills` entry in
   `.claude/settings.json` was committed in `6c4d71c` by the owner's choice, which
   supersedes spec D26. Do not move it or edit the file.
3. **Only with the owner's explicit approval (OD-4),** run
   `git switch -c remediation/a-review-integrity`. This branches from
   `submission/hardening` and keeps the working-tree changes.

## What is already implemented (verify it; don't rewrite it)

**Service** (`backend/app/services/datasets.py`):
- `content_digest(record)` is the SHA-256 of `to_core_case(record).model_dump(mode="json")`.
- `_lock_version` runs `SELECT … FOR UPDATE` with `populate_existing`, then expires the
  cached `cases` collection. `_stored_cases` and `_locked_case` support it.
- Add, edit, delete, review and publish all lock the version row first.
- Publish judges and hashes the cases it re-reads under the lock.
- `review_case(..., content_sha256)`:
  - 404 for an unknown case;
  - 409 for a published version;
  - `PreconditionRequiredError` for a missing or blank digest;
  - `StaleReviewError` with `current_sha256` for a mismatch, compared exactly.

**Errors and API:**
- `services/errors.py` defines `PreconditionRequiredError` and
  `StaleReviewError(ConflictError)`.
- `api/datasets.py`:
  - every case reply carries `content_sha256`, computed after `session.refresh`, so it
    matches the stored JSONB;
  - `ReviewIn.content_sha256` is the review's field.
- `api/main.py`:
  - a 428 handler, and the stale-409 handler that returns `{detail, content_sha256}`;
  - `API_VERSION = "0.2.0"`.

**Dashboard** (`frontend/src/pages/VersionPage.tsx`, plus `types.ts` `Case.content_sha256`,
`styles.css` and the review part of `test/pages.test.tsx` and `test/fixtures.ts`):
- the review sends the digest;
- on 409 the page reloads and shows "What you reviewed" beside "Current content";
- on 404 it reloads;
- each case has a "Full content" section showing what an approval covers.

**Tests:**
- `tests/integration/test_dataset_lifecycle.py`:
  - the digest, 428, the stale review, exact match, 404 and 409 ordering;
  - two-session stale-publisher tests on a file SQLite, which hold the loaded cases;
  - the lock-statement check.
- `tests/api/test_api.py`: the digest on reads, 428, the stale review, the API version.
- `tests/data/test_rag_testset.py`: pins the v1 checksum.
- `tests/postgres/test_postgres.py`:
  - three interleavings × four kinds of change, waiting on `pg_stat_activity`, not on a
    sleep;
  - the JSONB digest round trip.
- Updated call sites: `tests/cli/test_cli.py`, `tests/integration/test_classifier_plugin.py`,
  `tests/integration/test_runs.py`.
- `frontend/src/test/pages.test.tsx`: the stale review, published meanwhile, the full
  content.

**Docs:**
- `docs/ARCHITECTURE.md`: the dataset lifecycle section and the review row of the API
  table.
- `docs/ACCEPTANCE_CRITERIA.md`: rows 43–44.
- `docs/TASKS.md`: the Phase 6 Step 1 bullet.

**Mutations:** `scripts/mutation_check.py` has 5 new entries in the dataset-lifecycle
block, 84 in total.

## Remaining work

1. **The PostgreSQL verification. Done on 2026-11-29,** on a local 16.16:
   - `tests/postgres` 22 passed;
   - the adapted AUD-002 probe printed the fixed-mode result;
   - with the row lock removed in a disposable copy, all 8 waiting tests failed;
   - acceptance row 44 is updated.

   **Re-run it only if A's code changes,** for example for OD-1. Use the throwaway local
   cluster recipe in `.plans/TASKS.md` §7.3 (it needs `LC_ALL=C` and a short socket
   path), never Neon.
   - Run `tests/postgres` and quote the summary.
   - All 22 tests must pass: the earlier 9 plus 13 new.
   - Then copy `.plans/audit/repro/postgres_publication.py` to a scratch directory.
     Change only its `datasets.review_case(...)` call to pass
     `content_sha256=datasets.content_digest(case)`, and run it with
     `--expect fixed --pg-bin /opt/homebrew/opt/postgresql@16/bin`. It must print
     `{"state": "DRAFT", "case_review": "UNREVIEWED", "checksums_match": null}`.
   - Update ACCEPTANCE row 44's status from "pending" only after both pass.
2. **OD-1** (an owner decision; ask, don't assume). A stale approval of **unchanged**
   content currently overwrites a concurrent rejection and loses its note.
   - **Option A, if the owner chooses "bind the state":**
     - Case reads already return `review.status`. Add a required
       `review_status_seen` to `ReviewIn`.
     - `review_case` refuses with `StaleReviewError` when the stored status differs.
       That gives 409 with `{detail, content_sha256, review_status}`.
     - The dashboard sends `c.review.status` and, on 409, shows the current status and
       note.
     - Tests: a rejection is not overwritten by an approval from an older view, at
       service and API level and in the dashboard. Add a mutation entry for it.
     - Update the C-1 contract text in `.plans/TASKS.md` §4 through the coordinator,
       not yourself.
   - **Option B, if the owner chooses "document":** record it as a limitation in ADR 0011
     and in your notes, under AUD-011's "latest decision wins" model.
3. **ADR 0011,** `docs/decisions/0011-review-integrity.md`. It records:
   - D1–D4 (digest, 428, 409, row lock) and D6;
   - why the digest is computed in `services`, not in `core/hashing.py`, which keeps the
     core unchanged in this step;
   - the SQLite limit: no row locks, so racing requests are not serialised; SQLite is
     for tests and one-person local use;
   - the deploy-order note: API 0.2.0 needs the new dashboard, deployed together;
   - OD-1's outcome.
4. **The full mutation check, in a disposable copy** (`.plans/TASKS.md` §7.4). **Done
   on 2026-11-29:** `84/84 caught; survivors: none`. 83 were caught by a named test;
   "core imports a plugin" was caught by a collection error. Re-run it only if A's code
   changes (OD-1), and record the summary line in your notes. Never run it in place.
5. **The independent review.** Run the `independent-reviewer` agent
   (`.claude/agents/independent-reviewer.md`) over the final A diff, including any OD-1
   change. Address every blocking item. The first review found nothing blocking in the
   code; its should-fix items are done, except OD-1.
6. **The notes file,** `.plans/workspaces/notes/A.md`. It lists:
   - the final test names for acceptance rows 43–44;
   - the commands and outcomes from steps 1 and 4;
   - the reviewer's remaining nits and what was done about them;
   - text for D (README, TECHNICAL, AI_LOG W-19). The W-19 facts: the stale-view
     approval and the publish race were missed by the suite, the mutation check and
     Claude's earlier reviews, and found by the Codex audit.

## File ownership

**You may edit only:**
- `backend/app/services/datasets.py`, `backend/app/services/errors.py`,
  `backend/app/api/datasets.py`;
- in `backend/app/api/main.py`: the error-handler registration, its imports and
  `API_VERSION` (not `/health`);
- `backend/tests/integration/test_dataset_lifecycle.py`, `backend/tests/api/test_api.py`,
  `backend/tests/postgres/test_postgres.py`, `backend/tests/data/test_rag_testset.py`;
- the review call sites in `backend/tests/cli/test_cli.py`,
  `backend/tests/integration/test_classifier_plugin.py` and
  `backend/tests/integration/test_runs.py`;
- `frontend/src/pages/VersionPage.tsx`;
- in `frontend/src/types.ts`: the `Case` and `Review` types only;
- in `frontend/src/styles.css`: the review and `changed` and `full-content` classes only;
- in `frontend/src/test/fixtures.ts`: `caseRecord` only;
- in `frontend/src/test/pages.test.tsx`: the "dataset review (R-04)" block only;
- in `docs/ARCHITECTURE.md`: the "Dataset lifecycle" section and the review row of the
  API table;
- in `docs/ACCEPTANCE_CRITERIA.md`: rows 43–44;
- in `docs/TASKS.md`: the Phase 6 "Step 1" bullet;
- `docs/decisions/0011-review-integrity.md` (new);
- in `scripts/mutation_check.py`: entries inside the "dataset lifecycle" block;
- `.plans/workspaces/notes/A.md`.

**Must remain untouched:**
- everything under `backend/app/core/`, `backend/app/plugins/` and
  `backend/app/persistence/`;
- `backend/migrations/`;
- `backend/app/services/runs.py`, `services/policies.py`, `api/runs.py`, `cli.py`;
- `applications/`, `configs/`, `data/`;
- the other frontend pages;
- `README.md`, `docs/TECHNICAL.md`, `AI_LOG.md`, `docs/REFLECTION.md`, other ADRs;
- `.claude/hooks/`;
- `docs/REQUIREMENTS.md`, `.env*`;
- `.plans/audit/**`. The probes are read-only; adapt them only in scratch copies.
- `.claude/settings.json` and `.claude/settings.local.json`. The plugin entry was
  committed in `6c4d71c`.

## Contracts

- **You provide C-1** (`.plans/TASKS.md` §4), which B, C and D rely on.
- **Do not add a migration.** If OD-1 or anything else seems to need one, stop and ask
  the coordinator.

## Acceptance criteria

- **Stale review:** a review from a stale view gets 409, the case stays UNREVIEWED,
  and publishing is refused. A fresh review then succeeds. This holds for APPROVED and
  REJECTED, at service and API level, and in the dashboard.
- **Missing digest:** 428 for a draft case, 404 for an unknown case, 409 for a
  published version.
- **The digest** is the per-case object the dataset checksum hashes. Every reply
  computes it from stored values, and it survives a JSONB round trip on PostgreSQL.
- **Every draft change and publish locks the version row.**
- **On PostgreSQL,** in all three orders × four changes, a fresh reader never sees a
  PUBLISHED version with an unapproved case or a mismatched checksum:
  - a committed change before the publish;
  - a change during a publish, which waits and is then refused;
  - a publish during a change, which waits and then judges the stored cases.
- **The audit probes pass in fixed mode:** `review.py`, and the adapted
  `postgres_publication.py`.
- **OD-1 is resolved** as the owner chose.
- **Pinned checksums are unchanged:** the dataset `21cd360e…0a61`, policies
  `ebd7156c…` and `770e4868…`.
- **The full mutation check** catches every entry. The independent reviewer finds
  nothing blocking.

## Local verification

Run these from the checkout root, after `.plans/TASKS.md` §7.2 hygiene:

```bash
make test && make lint
```

```bash
make frontend-test
```

```bash
backend/.venv/bin/python -W ignore .plans/audit/repro/review.py --expect fixed --revision-field content_sha256
```

Then run the PostgreSQL suite with the recipe in `.plans/TASKS.md` §7.3, and the full
mutation check in a disposable copy as §7.4 describes.

## Commit boundaries

Only after the owner approves (OD-4). Stage by path; each commit must pass
`make test`.

The plan itself is already committed: `6c4d71c` on `submission/hardening`.

1. **A1, "Reviews name the content they reviewed; publication is serialised (AUD-001,
   AUD-002)":** the backend files and backend tests above.
2. **A2, "Dashboard: stale reviews reload and show what changed":** the frontend files
   above.
3. **A3, "Mutation check: review integrity":** `scripts/mutation_check.py`.
4. **A4, "Docs: review integrity (ADR 0011, acceptance 43–44)":** the docs above.
5. **A5 (only if OD-1 binds the state), "Reviews also name the review state they
   saw":** its backend, frontend and tests together, plus the matching docs touch-up.

**Never push or merge.** The coordinator merges A into `submission/hardening` locally,
with the owner's OK. The owner decides on `main` (Stage 5).

## Integration

**A is merged first, and it is the base of everything else.** The coordinator merges
`remediation/a-review-integrity` into `submission/hardening` with `--no-ff`, and then
cuts B, C and D from `submission/hardening`. When you finish, report:
- the final commit hash;
- the test summary lines;
- the PostgreSQL and probe outcomes;
- OD-1's outcome;
- anything you left undone.

## Stop and ask when

- a hook blocks you;
- you need a migration, or a file outside your ownership;
- a PostgreSQL test fails in a way you cannot explain;
- the owner has not answered OD-1 or OD-4.
