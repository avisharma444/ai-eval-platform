# Workstream A notes: review and publication integrity (AUD-001, AUD-002)

**Where:** the worktree `p0-cdd75b63`, branch `fix-review-integrity-cdd75b63`, based on
`6c4d71c`. `.plans/` was already committed there. TASKS §2 names the branch
`remediation/a-review-integrity`; the coordinator renames it or merges it from this one.

**What was found when the work started.** The uncommitted A implementation described in
`.plans/workspaces/A-review-integrity.md` was **not** in this worktree: it lives in the
coordinator checkout, which this session did not touch. A was implemented again here,
from the spec and contract C-1.

## 1. The failures, reproduced before any change

| Probe | Command | Outcome on `6c4d71c` |
|---|---|---|
| AUD-001 | `backend/.venv/bin/python -W ignore .plans/audit/repro/review.py --expect baseline` | `{"probe": "AUD-001", "expect": "baseline", "stale_review_status": 200, "publish_after_valid_approval": "PUBLISHED"}`: the stale approval was stamped on the edited case, which then published |
| AUD-001, fixed mode | the same, with `--expect fixed --revision-field content_sha256` | `KeyError: 'content_sha256'`: cases had no revision |
| AUD-002 | `LC_ALL=C backend/.venv/bin/python -W ignore .plans/audit/repro/postgres_publication.py --expect baseline --pg-bin /opt/homebrew/opt/postgresql@16/bin` (PostgreSQL 16.16) | `{"probe": "AUD-002", "state": "PUBLISHED", "case_review": "UNREVIEWED", "checksums_match": false}` |

**Baseline suites on `6c4d71c`:**
- backend: 360 passed, 9 skipped, and 1 failed, the pre-existing CLI test in §6;
- dashboard: 16 passed;
- lint: clean.

The new tests were written first. With only the interface present (a `content_digest`
that existed, and a `content_sha256` that `review_case` ignored), 24 of the lifecycle
tests failed on behaviour.

## 2. What changed

- **The contract is C-1, unchanged.** Every case read and every write reply carries
  `content_sha256`, computed from the stored row. A route re-reads the case in its own
  transaction, before the commit and with the lock still held: JSONB stores `1e20` as
  `100000000000000000000`, so a digest of the request body would differ.
- **Case content must use finite numbers.** NaN and ±infinity give 422, from the service
  (`_require_finite`). The digest's JSON form reads them as `null`, so on SQLite an
  approval of `{"x": null}` would also have covered `{"x": inf}`.
- **`POST /cases/{id}/review` takes `content_sha256`:**
  - an unknown case gives 404;
  - a published version gives 409;
  - a missing or blank digest gives 428;
  - a stale digest gives 409 with `{detail, content_sha256}`;
  - the comparison is exact.
- **The lock protocol:**
  - add, edit, delete, review and publish each start with `_lock_version`: a
    `SELECT … FOR UPDATE` with `populate_existing`, after which the version's `cases`
    collection is expired;
  - `_stored_cases` and `_locked_case` then re-read the rows, again with
    `populate_existing`;
  - publish judges and hashes the rows it re-read under the lock.
- **`API_VERSION` is 0.2.0.**
- **`ReviewIn.content_sha256` has no length cap,** so every digest that does not match
  gets the contracted 409, never a 422.
- **The dashboard:**
  - the review sends the digest of the case on screen;
  - on a 409 or 404 it reloads, then says why:
    - changed: "What you reviewed" is shown beside "Current content";
    - deleted meanwhile;
    - published meanwhile;
  - the reviewer's note is kept, and a new click is required;
  - a "Full content" section shows input, expected and metadata, with the digest.
- **The files changed:** only A's files (§3 of TASKS). Nothing under `backend/app/core`,
  `plugins`, `persistence` or `migrations` was touched. No migration.

## 3. Results after the change (final tree, 2026-11-29)

| Check | Result |
|---|---|
| `make test`, backend | `1 failed, 406 passed, 25 skipped`. The failure is the pre-existing flaky CLI test (§6.1). With it deselected: `406 passed, 25 skipped, 1 deselected` |
| `applications/rag_demo` | `55 passed` |
| `make lint` | `All checks passed!` |
| `make frontend-test` | `Tests 21 passed (21)`; the build succeeds |
| `tests/postgres` on a local PostgreSQL 16.16 (§7.3 recipe, a socket under `/tmp`) | `25 passed`: the earlier 9 plus 16 new |
| The same, with only the row lock removed (disposable copy) | the 11 waiting tests fail; the other 14 pass |
| The same, against the base commit's service logic (disposable copy; given only the new parameter, ignored, and `content_digest`) | all 16 new tests fail. Each change kind fails for the real defect: for example `[add]` publishes an unreviewed case, `[delete]` publishes a mismatched checksum, and the edit-during-review race ends APPROVED on edited content |
| `review.py --expect fixed --revision-field content_sha256` | `{"probe": "AUD-001", "expect": "fixed", "stale_review_status": 409, "publish_after_valid_approval": "PUBLISHED"}` |
| `postgres_publication.py --expect fixed`, in a scratch copy with its `review_case` call given `content_sha256=datasets.content_digest(case)` | `{"probe": "AUD-002", "state": "DRAFT", "case_review": "UNREVIEWED", "checksums_match": null}` |
| Mutation check, 87 entries, in a disposable copy with the flaky CLI test deselected | `87/87 caught; survivors: none`. 86 were caught by a named failing test; "core imports a plugin" was caught by a collection error (the known circular import). All 8 new entries were caught by named tests (§3 below) |
| Mutation anchors (§7.4) | `87 mutations; bad anchors: none` |
| Pinned values | dataset `sha256:21cd360e…0a61`, now pinned in `tests/data/test_rag_testset.py`. The policy checksums are untouched, and so is `CORE_VERSION` (core unchanged) |

**Mutation entries added,** in the "dataset lifecycle" block:
1. review ignores the content digest;
2. review accepts a missing digest;
3. stale review hides the current digest;
4. draft changes take no version lock;
5. a change trusts a cached draft status;
6. publish trusts its session's cached cases;
7. review trusts its session's cached case;
8. cases accept NaN and infinity.

**The one change the mutation check cannot catch:** moving the digest in replies back
to memory instead of storage. SQLite stores JSON as text and reads it back unchanged,
so only the PostgreSQL JSONB test guards it, and there is no entry for it.

## 4. Test names for acceptance rows 43–44

They are listed in `docs/ACCEPTANCE_CRITERIA.md` rows 43 and 44. The new and changed
tests:

- **`tests/integration/test_dataset_lifecycle.py`:**
  - `test_the_case_digest_is_the_per_case_object_the_dataset_checksum_hashes`
  - `test_review_metadata_is_not_part_of_the_digest`
  - `test_a_review_without_the_content_digest_is_refused_as_a_missing_precondition[missing|empty|blank]`
  - `test_a_review_from_a_stale_view_is_refused_and_the_edited_case_stays_unreviewed[APPROVED|REJECTED]`
  - `test_a_stale_approval_after_an_edit_is_refused_and_a_fresh_one_publishes`
  - `test_the_digest_must_match_exactly[5 variants]`
  - `test_content_with_a_non_finite_number_is_refused[nan|inf|-inf]`
  - `test_each_edit_changes_the_digest_and_only_the_latest_content_can_be_reviewed`
  - `test_a_review_binds_content_not_edit_history`
  - `test_an_unknown_case_is_not_found_whatever_digest_is_sent`
  - `test_a_published_case_refuses_review_before_any_digest_check`
  - `test_a_forked_draft_inherits_approvals_for_identical_content`
  - `test_an_edit_in_a_fork_clears_the_inherited_approval_and_old_views_go_stale`
  - `test_publish_judges_the_stored_cases_not_the_ones_its_session_loaded[edit|add|delete|reject]`,
    on a SQLite file with two sessions
  - `test_a_review_compares_the_digest_with_the_stored_case_not_a_cached_copy`
  - `test_an_edit_judges_the_stored_version_status_not_a_cached_draft`
  - `test_every_draft_change_and_publish_locks_the_version_row_before_writing[add|edit|delete|review|publish]`
- **`tests/api/test_api.py`:**
  - `test_every_case_read_carries_the_digest_of_its_stored_content`
  - `test_a_review_without_the_digest_is_428_and_records_nothing[4]`
  - `test_a_stale_review_is_409_with_the_current_digest_and_a_fresh_one_is_recorded[APPROVED|REJECTED]`
  - `test_the_audit_sequence_a_replayed_approval_does_not_cover_an_edit`
  - `test_a_case_with_a_non_finite_number_is_422`
  - `test_review_refusals_come_in_order_unknown_then_published_then_missing_digest`
  - `test_the_api_version_says_the_review_contract_changed`
- **`tests/postgres/test_postgres.py`:**
  - `test_a_change_committed_before_the_publish_is_seen_by_a_publisher_that_loaded_earlier[4]`
  - `test_a_change_during_a_publish_waits_and_is_then_refused[4]`
  - `test_a_publish_during_a_change_waits_and_then_judges_the_stored_cases[4]`
  - `test_a_review_during_an_edit_waits_and_is_then_refused_as_stale`
  - `test_an_edit_during_a_review_waits_and_then_clears_the_approval`
  - `test_a_review_during_a_delete_waits_and_then_finds_no_case`
  - `test_the_case_digest_survives_the_jsonb_round_trip`
- **`tests/data/test_rag_testset.py`:**
  - `test_the_published_question_set_keeps_its_checksum`, which pins `sha256:21cd360e…0a61`
  - `test_reviewing_and_publishing_the_question_set_reproduces_its_published_checksum`
- **`frontend/src/test/pages.test.tsx`,** the "dataset review (R-04)" block:
  - the existing approval test now expects `content_sha256` in the body, because the
    contract changed;
  - new: a stale review, a stale rejection, published meanwhile, deleted meanwhile,
    full content.
- **Call sites updated to send the digest** (the contract changed; no assertion was
  weakened):
  - `tests/cli/test_cli.py`, `tests/integration/test_classifier_plugin.py` and
    `tests/integration/test_runs.py`;
  - the `published_version` helper in `tests/postgres/test_postgres.py`.

## 5. For D: shared-doc text

- **README and TECHNICAL, the dataset lifecycle.** Suggested text: "A review names the
  content it covers. Every case carries `content_sha256`, and an approval or rejection
  must send it back: missing gives 428, stale gives 409, and nothing is recorded. Every
  change and publish locks the version row on PostgreSQL, so a published version always
  holds approved cases and the checksum of exactly those cases (ADR 0011)."
- **The API version is 0.2.0.** It is a breaking change for review clients.
  - Deploy order: the API and the dashboard go together. The old dashboard gets 428 on
    review, so the API fails closed.
  - Any script or curl that reviews must send the digest. `scripts/import_testset.py`
    does not review, so it is unaffected.
- **Limitations to disclose:**
  - SQLite has no row locks (tests and one-person use only);
  - OD-1;
  - AUD-011 (self-declared reviewer names);
  - AUD-012 (a privileged database writer).

**W-19 facts for AI_LOG:**
1. **From the coordinator's handoff:** the stale-view approval and the publish race were
   missed by the suite, by the mutation check and by Claude's earlier reviews. The Codex
   audit found them.
2. **This session, a real mistake.** The first version of the stale-publisher tests (on
   SQLite and on PostgreSQL) could not detect the removal of the `populate_existing`
   re-read in `_stored_cases`.
   - **Why:** the test held no reference to the cases it had loaded. Once the lock reset
     the version's `cases` collection, SQLAlchemy's weakly referencing identity map let
     them be collected, so the next query happened to build fresh objects.
   - **How it was caught:** the mutation was applied deliberately in a disposable copy
     and run against PostgreSQL; all 24 tests stayed green, which prompted the
     investigation.
   - **The fix:** the tests now hold the loaded cases, as a caller that showed them would.
     With that, the removal fails `[edit]` and `[reject]` on both databases.
3. **This session: the first fix was incomplete, and a doc claim went too far.** The
   tests held the cases but not the version.
   - **Why it mattered:** against the pre-fix `publish`, which reads `version.cases`, the
     dropped version meant `[add]` and `[delete]` still could not discriminate.
   - **The overclaim:** ADR 0011 had already said that all 15 new PostgreSQL tests fail
     against the pre-fix logic.
   - **How it was caught:** the `independent-reviewer` agent, which replayed the old
     `publish` body.
   - **The fix:** the tests now hold the version as well. Re-run against the base
     commit's logic, all 16 new PostgreSQL tests fail, and the ADR states exactly what
     was run.

## 5a. The independent review and what was done

The `independent-reviewer` agent ran over the full uncommitted diff. **It found nothing
blocking.**

**Should-fix items, all done:**
1. **The stale-publisher tests did not hold the version.** Fixed; see W-19 item 3.
2. **Replies re-read the case after the commit, in a new transaction.** A concurrent
   delete could turn a committed write into a 500, and a concurrent edit could show the
   other writer's digest. Fixed: the re-read is now before the commit, with the lock
   held.
3. **The recorded numbers did not match the final tree.** Every number in the docs and
   in §3 was re-measured on the final tree.

**Nits, done:**
- a PostgreSQL test for the "deleted while waiting" branch
  (`test_a_review_during_a_delete_waits_and_then_finds_no_case`);
- no length cap on the digest, so every mismatch gets 409;
- NaN and infinity are refused;
- the dashboard buttons stay disabled while the version reloads;
- the import-line edit outside the dashboard review block was removed: the test now
  uses an inferred type.

**Nits recorded in ADR 0011 but not changed:**
- **The lock stays `FOR UPDATE`, as D4 says.** It briefly blocks inserts that reference
  the version row (a run, a new draft's parent link). `FOR NO KEY UPDATE` would avoid
  that, but it would let a case insert bypass the lock.
- **Some no-op edits on PostgreSQL clear an approval.** The comparison is with the
  values sent, so re-sending a number JSONB rewrote clears it. This fails safe and
  predates the change.
- **The comparison view can look identical for a real change:** JavaScript numbers show
  `1` and `1.0` alike, and lose integers above 2^53.
- **A concurrent `create_draft` gets 500, not 409.** This predates the change.
- **Validation runs before the lookup.** A blank reviewer name on an unknown case gives
  422, not 404. This is the usual order, and C-1 does not say otherwise.

**Unrelated to the code:** the reviewer said it had written one scratch file under
`/tmp`, outside the repo. It was deleted.

## 6. Requests for the coordinator (outside A's files)

1. **A pre-existing flaky test:**
   `tests/cli/test_cli.py::test_a_target_that_never_wakes_is_reported_and_the_run_still_starts`.
   - **When it fails:** consistently when run alone or with `tests/cli` on this machine,
     both on `6c4d71c` and after the change. It sometimes passes inside the full run.
   - **Why:** with `WAKE_RETRY_S = 0` and `--wake-timeout 0.05`, the wake loop makes more
     than 1000 requests in 50 ms, and the `iter([503] * 1000)` in the test runs out
     (`StopIteration`).
   - **Not changed here:** the wake loop is `cli.py`, and A owns only the review call
     site in `test_cli.py`.
   - **Suggestion:** an endless reply source (for example `itertools.repeat(503)`), in
     whichever workstream owns that test.
   - **Effect on the mutation run:** it was deselected through `PYTEST_ADDOPTS`, so that
     its random failures could not count a mutation as caught.
2. **The C-1 text in TASKS §4 needs no change:** the implementation matches it.
3. **OD-1 is still the owner's to decide.** It is recorded in ADR 0011 and is not
   implemented.
4. **The `jmo-workflow` entry in `.claude/settings.json` (Stage 0.2)** was not touched.
