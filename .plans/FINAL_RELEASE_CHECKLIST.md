# Final release checklist

## Owner decisions

- **OD-1 · Review integrity (R-03, R-04, R-15).** Approved spec D1–D4 binds
  each review to stored case content. A matching digest on an unchanged draft
  remains valid and the last valid review serialized by the PostgreSQL version
  lock supplies the current decision and note. Content edits clear approval.
  A mismatched digest is refused and published versions reject reviews.
  Publication re-reads cases under the same lock and requires every case to be
  approved. Existing code satisfies this decision.
- **OD-2 · Certification scope (R-06, R-10, R-12, R-A2, R-A3).** V2 covers
  configured document-label retrieval, pooled refusal correctness, response
  validation through the zero-error gate, and warm-call p95 latency. Subgroup
  refusal results are diagnostic. Semantic answer correctness,
  hallucination-free generation and complete passage-level grounding fall
  outside the gates. Show the actual dataset and settings alongside the scope.
  Thresholds retain their v1 values. The finalized v2 checksum is
  `sha256:401d24b185f79e47c84214d5b89ae02006df4e1c81b7bbff3194ee5e535f9333`.
  Stored runs retain their original snapshots, checksums, verdicts and manifest
  fields, including any earlier locally recorded v2 snapshots.

## Stage 4 · Local release candidate

- [ ] Integrate Workspace D and the owner-decision changes into local
  `submission/hardening`. Record the exact candidate SHA.
- [ ] Run `LC_ALL=C make test lint` and `make frontend-test`. Run the entire
  backend against disposable PostgreSQL 16 using TASKS §7.3, including migration
  drift and the review/edit/publication races. Record exact summaries.
- [ ] Run the TASKS §8 audit probes, the architecture and policy suites, and
  D's API and dashboard checks. Verify the two-click failure-to-evidence path,
  stored historical scope and provenance, both health revisions, the unchanged
  dataset and v0/v1 checksums, and the finalized v2 checksum and gates.
- [ ] Run the full mutation catalog on a disposable copy of the candidate.
  Record assertion failures, collection errors and survivors separately.
  Complete the architecture review, assignment check, independent review,
  and Codex re-audit specified in TASKS §8.
- [ ] Finish D's documentation, harness, demo rehearsal and local same-policy
  failing example. Obtain the owner's AI_LOG human-review entries and reflection
  concept choice. Record the outstanding recruiter clarifications on assignment
  scope and corpus substitution, and confirm reviewer repository access.

## Stage 5 · Owner-gated deployment

- [ ] Obtain release authorization (OD-5). Confirm Render service settings
  and credentials, database backup or restore point, expected Alembic head (`0003`)
  and a known-good deployment SHA. The candidate adds no schema migration or
  backfill. The API still runs `alembic upgrade head` on startup. Check for
  database revision drift before release, and rehearse rollback on disposable
  infrastructure. OD-3 is a separately authorized dataset-description edit.
- [ ] After authorization, merge to main, push, and verify CI and Render build
  status for the release SHA. Confirm both health endpoints report that SHA.
  Check dashboard/API compatibility once all three services converge. During a
  staggered rollout, an older dashboard can send reviews without the digest and
  receive HTTP 428. Schedule around in-flight runs, which a restart can interrupt.
- [ ] Smoke-test read access, historical reports, the dashboard origin and API
  URL, and the configured target URL and token binding. Check for cold starts,
  provider/model availability and database connectivity before the paid run.
  If a rollout fails, coordinate redeployment of compatible known-good service
  versions and retain the run records.
- [ ] With approval, register `clef-rag-bot-v2` with all six checks and run the
  single approved live evaluation against published dataset v1. Record the
  actual decision, CLI exit code, intervals, subgroup counts, revisions and
  policy checksum. Investigate unexpected outcomes before using the run as
  submission evidence. Complete the approved OD-3 description edit separately.
- [ ] Record the live run and evidence in README and TASKS, complete the
  manual two-click walkthrough, and rehearse the demo with both services warmed.

## Preserved stash

`cc58b8956f42a70325670da00b491b4e8568e83f` holds 27 tracked-file changes
against `6c4d71c`. Its index matches the base and it has no untracked-files
parent. The seven planning files were incorporated by `631dee1` and the
handoff and task status were subsequently advanced. The remaining changes are
earlier versions of A's review integrity, digest callers, checksum pin, tests,
UI and mutation anchors. The integrated tree carries equivalent or expanded
coverage, including the PostgreSQL ordering and JSONB digest tests. No unique
release work was identified for recovery. Keep the stash available as a record.
