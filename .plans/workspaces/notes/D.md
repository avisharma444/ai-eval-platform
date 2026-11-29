# Workspace D verification

Base `0713369179b24fe2f8493f14592055d71555e66e`
on `fix/dashboard-readiness`. The integration checkpoint already covered the
backend contracts and PostgreSQL. The dashboard uses the existing review, dataset,
run, results, observation and policy endpoints.

## Dashboard decisions

- Create a draft from the selected application's plugin on Runs. The existing
  dataset endpoint creates an empty first draft. If adding cases fails after
  that, the form offers a retry on the same draft and links to it.
- Run report scope is the frozen policy text. The rendered dataset identifies
  the actual run, including when v2's scope describes the separate 45-case
  benchmark. Pooled and subgroup rates retain the stored denominators and
  intervals. Both subgroups are ungated under v2.
- A case failure links to its reviewed case revision and raw observation.
  Run-level failures disclose their structured evidence directly in the report.
  The on-demand check list filters the existing results response by null case
  key. A run-level observation reference identifies the observation set. The
  API has individual observation reads, without a bulk observation endpoint.
- Reviewer identity is self-declared, and the review controls come from the
  integrated workstream A. The server remains authoritative for publication,
  including the rejection of empty or unapproved drafts.

## Evidence

- Chromium rehearsal against the integrated local API and disposable SQLite
  used synthetic RAG and classifier targets. It covered application selection,
  missing-key recovery, draft creation, stale 409 and comparison of revisions,
  re-approval with the new digest, publication and checksum, execution,
  certification, scope, actual dataset, revisions, gates and confidence
  intervals, the two-click failure path, raw stored evidence, and generic
  run-level checks. The browser recorded no uncaught JavaScript exception.
- Frontend: `Tests 26 passed (26)`. TypeScript and the production build passed.
- `make test`: `493 passed, 25 skipped, 1 warning` (no PostgreSQL configured
  for this run). Demo bot: `58 passed, 1 warning`. `make lint`: `All checks passed!`.
- Hook: `7/7 hook checks passed`. Published JSONL writes, `.env.local` edits
  and the requirements edit returned 2. Scratch JSONL, `.env.example` and a
  published JSONL read returned 0.
- Disposable mutation run: `98/98 caught (97 by failing tests, 1 by collection/import errors); survivors: none`.
  The known collection error is `core imports a plugin`.
- Both architecture diagrams parsed with Mermaid 11.4.1.

## Pending release evidence

Stage 5 needs the owner's approved deployment and live v2 run. Reviewer
access and the owner's D-4 and D-5 text remain open. The paragraph above about
the benchmark-specific scope describes D's original rehearsal. Final
integration resolved OD-1 and replaced that scope under OD-2. See the
[final release checklist](../../FINAL_RELEASE_CHECKLIST.md).
