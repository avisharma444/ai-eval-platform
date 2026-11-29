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
AI log entries. The verified code candidate is `be92682f02bdbc46f984433ec00b428c20ee0ee0`.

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

The approved review model keeps the latest valid decision on identical
content. Scope remains limited to the measured checks. Refusal subgroups are
diagnostic, and fresh LLM responses and timing can vary.

## Stage 5 · Production release

- [x] Preflight confirmed Alembic `0003`, no active evaluations and known-good
  prior deployments. The read-only backup restored in disposable PostgreSQL
  with matching hashes for all 10 tables.
- [x] Fast-forwarded `main` and deployed the API, bot and dashboard at
  `be92682f02bdbc46f984433ec00b428c20ee0ee0`. [GitHub Actions](https://github.com/avisharma444/ai-eval-platform/actions/runs/46257377171)
  passed both jobs, with 98 mutations caught, one of them by a known collection
  error, and no survivors.
- [x] Verified both health revisions, dashboard/API compatibility, the published
  test set, historical reports and evidence, and the current v2 policy. Exact
  review revision tests used disposable cases. The live authenticated review
  route was checked without writing to an existing case.
- [x] Ran one [live v2 demonstration](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb)
  on published dataset v1. Run `3c4f37297a1e4da2a7c72473d057ecdb` certified
  with exit 0, both revisions at `be92682`, zero errors and 2,621 ms warm-call
  p95. Pooled refusal was 45/45 (95% Wilson interval 0.921–1.000, borderline).
  Answerable was 34/34 (0.898–1.000) and unanswerable was 11/11 (0.741–1.000).
  q23 failed document recall at 0.50 and remains visible in the report.
- [x] Completed the deployed two-click walkthrough and verified every
  pre-release table snapshot still matched after the run. No migration or
  backfill was required. The separate OD-3 description edit was left alone.
- [x] Integrated the completed AI log and reflection from
  `12fc9bd86d2a8d9387bc4f2227e76b5c57191462` locally. This production record,
  README and TASKS carry live v2 evidence separately from the AI log checkpoint.

## Stage 6 · Documentation publication

The documentation above follows the deployed revision on `main`. The final
publication diff includes only Markdown documentation and release records.
The existing v2 report, both case observations and the published case labels
were verified with read-only requests. Reviewer repository access, the live
reviewer session and recruiter scope and corpus confirmations remain open.

## Preserved stash

`cc58b8956f42a70325670da00b491b4e8568e83f` holds 27 tracked-file changes
against `6c4d71c`. Its index matches the base and it has no untracked-files
parent. The seven planning files were incorporated by `631dee1` and the
handoff and task status were subsequently advanced. The remaining changes are
earlier versions of A's review integrity, digest callers, checksum pin, tests,
UI and mutation anchors. The integrated tree carries equivalent or expanded
coverage, including the PostgreSQL ordering and JSONB digest tests. No unique
release work was identified for recovery. Keep the stash available as a record.

## Stage 7 · All-three-options live evidence

- [x] Avi Sharma explicitly approved the exact audited manifest. The evaluator
  recorded all 224 digest-bound human decisions. Both version 1 checksums match
  the approved content.
- [x] Exactly four new runs completed. The paired FAQ runs both returned exit 1
  on the 75% goal-completion result. The logistic and forest runs both returned
  exit 0 under the same classifier policy.
- [x] The paired behavior comparison reproduced all 72 scores and verdicts.
  Reply text and TTFT varied. The verifier recomputed both classifiers'
  reported metrics and uncertainty from persisted evidence.
- [x] Publish the release evidence and keep the original Option A report
  available. Prepare the five-minute walkthrough and submission email draft.

[Checksums, metrics and report links](../docs/RELEASE_RESULTS.md) ·
[Machine evidence](release-review/live-evidence.json) ·
[Run ledger](release-review/run-ledger.json)
