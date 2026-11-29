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

The owner decisions are committed in `ca40f5c`. Merge `c032abe` includes
Workspace D `8e804f8da32e5f691a51c16c8a5064b5c9a8ae04` and preserves both
AI log entries. The final verification commit is the local
`submission/hardening` tip at handoff.

| Gate | Evidence |
|---|---|
| Ordinary backend and bot | Independent rerun: `493 passed, 25 skipped, 1 warning in 11.26s` and `58 passed, 1 warning in 0.68s`. |
| PostgreSQL 16 | `518 passed, 1 warning in 12.12s` including all 25 PostgreSQL tests, migration drift and review/publication races. The adapted scratch audit leaves the version DRAFT and case UNREVIEWED. |
| Frontend and lint | Clean npm install, `Tests 26 passed (26)`, TypeScript and Vite build. The suite and build also passed after the case-key validation fix. Ruff reported `All checks passed!`. |
| Architecture, policy and historical compatibility | `55 passed, 1 warning in 1.50s`, including nine architecture checks. The API uses frozen policy scope and checksum, historical keys can be absent, and old checksums stay pinned. No application names or imports enter the generic core or services. A new plugin adds its own module and registration. |
| API contracts, audit and controlled examples | `31/31 contract checks passed`. Stale review returns 409. Check isolation, finite bounds and both health revisions pass. The 14 RAG scenarios match expected decisions. The oracle certifies and the always-answering target fails the pooled refusal gate under the same v2 policy and frozen dataset. |
| Hook and mutation coverage | Fresh `7/7 hook checks passed`. Reused Workspace D's `98/98 caught` with 97 failing tests, one known collection/import error and no survivors. The runner, target files and all 98 unique anchors match D. Policy test changes repin the expected scope identity and retain the historical checksum assertions. |
| Browser and demo | Reused D's Chromium rehearsal. The targeted tests for the two-click report path and stale-review reload passed. The release reran all frontend tests after aligning draft key validation with the API. The report and evidence pages match D. |
| Review and assignment | The independent reviewer found no blocking runtime issue. The reported scope documentation drift and draft case-key mismatch were fixed. The runner follows the approved pytest exit classification, which can count a usage or no-tests exit as collection evidence. D's recorded collection case is the known core/plugin import error. The local re-audit found no new blocking issue. Full status is in [requirements status](../docs/COMPLIANCE.md). |

The local candidate is ready for owner review. Production release requires
OD-5, the preflight checks below, and CI on the pushed SHA. The owner still needs
to fill the AI_LOG human-review entries and select and finalize one reflection
concept. Reviewer access and recruiter scope/corpus confirmations are pending.
The approved review model keeps the latest valid decision on identical
content. Scope remains limited to the measured checks. Refusal subgroups are
diagnostic, and fresh LLM responses and timing can vary.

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
