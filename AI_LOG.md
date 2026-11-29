# AI usage log (D-4)

This log draws on the build record, Git history and the independent audit. Owner
decisions and feedback are attributed where recorded. Implementation and
verification are attributed to the agents that performed them.

## Tools and rules

| Tool | Use |
|---|---|
| ChatGPT | Drafted the first system design and agent-harness plan. |
| Claude Code (Claude Opus 5.5) | Checked the drafts against the brief and built the agent harness, evaluator, RAG bot and plugin, dataset workflow, API, dashboard, CLI and initial deployment. Drafted the benchmark and project documentation. |
| Claude Code `independent-reviewer` | Read-only review of the run service and API, the interval and classifier changes, and dataset integrity work. The harness also defines a `test-engineer` agent. The log records no use of it. |
| Codex | Independently audited the deployed prototype and tested the limits of its certification. Later worked on dashboard and demo readiness, helped verify the integrated release, and finalized the written deliverables from the project record at the owner's request. |
| Superset (Paradev) | Ran the remediation workstreams in separate Git worktrees and handed their branches and verification evidence to the integration coordinator. |
| OpenRouter | Served pinned `openai/gpt-4o-mini-2024-07-18` for the RAG bot under test. Evaluation scores were computed in code. |

[AGENTS.md](AGENTS.md) records the invariants, tests-first workflow and security
rules. [CLAUDE.md](CLAUDE.md) adds Claude Code instructions. The
[path-scoped rules](.claude/rules) are `core.md`, `plugins.md` and `testing.md`.
The harness defines `independent-reviewer.md` and `test-engineer.md` in
[agents](.claude/agents), and `implement-feature`, `review-architecture` and
`verify-assignment` in [skills](.claude/skills). The `protect-files.sh` and
`post-edit-check.sh` [hooks](.claude/hooks) run through
[project settings](.claude/settings.json), where the owner enabled
`jmo-workflow@jmo-skills` in `6c4d71c`.

## Ten prompts that shaped the build

The P numbers preserve the original session references. Quotation marks identify
wording kept in the build record.

### P-1 · Review the brief and design drafts

The first input was the assignment PDF and both design drafts. Claude Code mapped
them to the brief, added uncertainty, represented connector failures as error
observations, moved latency timing into the core and clarified how errors affect
aggregates. It proposed a two-agent harness in place of five and built the core
with a fixture plugin. The record establishes the submitted drafts and Claude's
changes. Agent checks found 70 passing tests, caught 9/9 planted defects and
exercised both hooks. The initial tests and implementation were written in the
same pass. See W-1 and W-2.

### P-2 · “Option A + 2nd plugin”

The owner chose Option A with a second plugin to demonstrate extensibility.
Claude proposed a minimal classifier with run-level checks and implemented the
review and immutable-publication workflow first. A lifecycle test exposed the
rollback bug in W-3. After the fix, 100 tests passed and the mutation check
caught 15/15. The full Option C benchmark stayed outside the chosen scope.
[Scope decision](docs/decisions/0004-scope-option-a-plus-minimal-plugin.md) ·
[Review rules](docs/decisions/0005-review-rules.md)

### P-3 · “For data they wont give so find some data online with 40 or so docs and setup the next part”

The owner directed the search for a substitute corpus. Claude compared available
sources, selected 38 public CC0 Clef handbook documents, pinned the upstream
revision and built the bot, RAG plugin and 45-question draft. This public
handbook substitutes for the brief's synthetic corpus. The project has no
recorded recruiter confirmation. Agent verification recorded 128 backend and
10 bot tests, 23/23 mutations caught and a successful local HTTP query. The
plugin added no core changes. [Corpus decision](docs/decisions/0006-option-a-corpus-and-relevance.md)

### P-4 · “Use this OpenRouter key, it has $3, use that max”

The owner supplied access and set the spending cap. Claude selected the pinned
model and provider, used the macOS keychain for the key and kept the bot's
`/query` contract. A provider failure returns HTTP 502 and becomes an evaluator
error. Mock-provider tests produced 128 backend and 30 bot passes. Two early
runs with live provider calls agreed on verdicts, while 7 of 45 answers were
reworded despite the fixed settings. The coverage-gate default was selected
after seeing results on the same questions.
[Generator decision](docs/decisions/0007-llm-generator.md)

### P-5 · “U tell me where to host”, then “Yes, Render + Neon”

Claude proposed Render for the services and Neon for PostgreSQL. The owner
accepted and created the Render account and Blueprint. Claude added bot
authentication and passed the server token by environment-variable name.
Local rehearsal exercised the Render build and unauthorized query rejection.
The hosted bot later returned 401 for an unauthenticated query and a full
authorized run matched the earlier scores with p95 of 3.0 seconds. The
deployment work exposed the cold-start and restart risks in W-9 and P-7.
[Hosting decision](docs/decisions/0008-hosting.md)

### P-6 · “yes, please start phase 3 now”

The owner authorized the stored runs and API phase. Claude chose YAML policies,
in-process background runs, all-or-nothing result storage, open reads and an
operator key for writes. The read-only reviewer found that late completion
could overwrite an interrupted run and found gaps in report links, input
validation and error handling. Claude added a conditional update and regression
tests. The final local run passed 222 backend and 48 bot tests and caught
52/52 mutations. Dataset approvals for the scratch run were entered by a
smoke-test agent. [Run design and reviewer findings](docs/decisions/0009-runs-and-api.md)

### P-8 · “present what to review to me here itself and I'll review it here only”

Claude presented the questions, expected answers and source passages in chat.
The owner accepted 39, requested six source-backed corrections and then
approved the revisions with “Approve the corrections — reviewer: Avi Sharma”.
Claude applied the edits and recorded the 45 decisions through the deployed
API. The published checksum matched the tracked content, and an edit to a
published case returned 409. The approval state and Git changes corroborate
the documented exchange. See W-14. [Benchmark record](data/testsets/README.md) ·
[Audit evidence](.plans/audit/EVIDENCE.md#historical-evidence)

### P-10 · “The CLI”

The owner selected the CLI as the next feature. Claude implemented an API
client with exit 0 for certification, 1 for non-certification and 2 when it
cannot obtain a verdict. Nineteen in-process API tests exercised the client.
The first hosted run showed that backend retries alone could fail to wake the
target. Claude added client-side warm-up to the CLI and dashboard. A subsequent
hosted run completed and exited 1 on latency with p95 of 3,628 ms, with the
target already awake. Cold wake-up through the CLI was exercised with fixtures.
See W-15 and W-16.

### P-11 · “Set thresholds first”

Claude proposed gates based on observed runs. The owner chose minimums of
0.40 for precision, 0.90 for recall, 0.85 for MRR and 0.95 for pooled refusal,
and a 5,000 ms p95 ceiling. The earlier policy moved out of the served directory.
Tests checked each gate just beyond its bound. The deployed v1 run
`dc34a04b` certified with exit 0. The same benchmark informed the thresholds,
so this is a calibrated release example. See W-17.
[Threshold decision](docs/decisions/0010-release-policy.md)

### P-12 · “Plugin and Wilson fix”

The owner authorized the classifier and the core interval change before the
audit. Claude added Wilson intervals for pass rates and suppressed zero-width
score intervals. Independent review caught a missing core version bump and
several test and validation gaps. The classifier commit `aa71020` left the
core untouched. The subsequent hosted run `494a6424` certified under
`rag-release` v1 with core 0.2.0 and a borderline refusal gate at 45/45
(95% Wilson interval 0.921–1.000). See W-7 and W-18.

### Other recorded prompts

- **P-7 · “lets go ahead and do that step if we are sure that the rest is properly completed”.**
  The owner made backend deployment conditional on checking the earlier work
  and created the Neon database. Claude disclosed the open interval issue,
  pending benchmark review and earlier review coverage. It added PostgreSQL
  support, URL-bound target tokens and warm-up. The build log records a local
  rehearsal, 58/58 mutations caught and 9/9 PostgreSQL tests reported against
  Neon. The hosted backend subsequently migrated. Token delivery was checked
  in a later deployment. See W-12 and W-13.
- **P-9 · “The dashboard”.** The owner chose the dashboard as the next step.
  Claude built the runs, report, case evidence and dataset review screens,
  including individual review and a note for rejection. Fifteen frontend
  tests and a local browser rehearsal covered the two-click path to q23.
  A later deployment record shows the historical dashboard serving the live
  report for `667702c8`. The agent performed the browser verification.
  [Deployment record](docs/TASKS.md)
- **P-13 · “Set up ai-eval-platform for local Superset/Paradev worktree development”.**
  The owner requested isolated dependencies and ports, disposable PostgreSQL,
  fixture targets and no production credentials, paid calls or deployments.
  Claude implemented and rehearsed the setup on a separate branch
  (`8f8e687`). Two stacks ran simultaneously and writes stayed isolated.
  The setup used the extractive bot for local rehearsal. One timing-dependent
  CLI test failed, and integration later made its fixture deterministic
  (`97dab26`).

## Two AI mistakes and how they were caught

**W-3 · The published-dataset guard trusted stale ORM state.** Claude used
SQLAlchemy attribute history to decide whether a version was already published.
Rollback expired that state. A test that tried to forge a published checksum
after rollback exposed the gap. The guard now reads the stored status inside
the flush. Regression tests cover changing the checksum, reverting to draft
and moving a case out of a published version. The mutation catalog includes
the original guard logic. [Guard](backend/app/persistence/guards.py) ·
[Lifecycle tests](backend/tests/integration/test_dataset_lifecycle.py)

**W-14 · Claude's source check passed six benchmark cases that needed changes.**
The owner's review caught missing qualifications and over-broad document
labels. For q19, the reduced learning budget applied in the program's first
year of implementation. For q27, the draft required both document labels even
though either document sufficed for the original question. The owner approved
the revised wording and labels before publication. Commit `6f392c7` records the
six edits. [Benchmark record](data/testsets/README.md)

### Other corrections from the build

| Record | What verification changed |
|---|---|
| W-1, W-2 | Requirements traceability caught missing uncertainty. Walking a connector crash through the draft contract exposed the missing error observation and inconsistent timing ownership. The core took responsibility for both. |
| W-4, W-5, W-6 | Diff review caught a Ruff suppression accidentally inserted into the BM25 stopwords. Corpus inspection corrected two overstated cleanup assertions. Splitting a coarse refusal mutation exposed the untested coverage gate. |
| W-7, W-18 | Live output exposed a point interval at 45/45. Independent review of the fix found stale manifest versioning, a policy fixture using old intervals, a lost exact-bound borderline flag, a weak small-sample assertion, JSON numeric overflow and a classifier configuration typo. Tests now exercise those paths and the exact Wilson endpoint. |
| W-8, W-9 | Claude recovered existing connector tests after an overwrite. Render's own documentation corrected the assumption that a warmed free service could keep background work alive. |
| W-10, W-11 | Manual inspection showed that a claimed PostgreSQL-specific enum bug failed at import on either database. A repeat-run mutation showed that counting rows missed a rerun that replaced them. The test now compares timestamps and record IDs. |
| W-12, W-13 | Claude sent an empty POST to a Render hostname it had inferred. The reply showed it belonged to another service. The deployment record now requires confirming the dashboard URL and inspecting read-only health first. A separate suite failure exposed empty Makefile exports that broke startup without a local environment file. |
| W-15, W-16 | The first hosted evaluation exposed a warm-up 502. The first live CLI run showed that the backend retries still failed to wake the bot. The earlier follow-up had tested a target warmed by a diagnostic request. |
| W-17 | Claude initially counted 8 unanswerable questions. The tracked set showed 11, including three near misses. The 0.95 pooled gate can tolerate two misses among all 45 questions. |

A migration test also caught a missing import in Alembic's generated JSONB
migration.

## W-19 · Independent audit and remediation

Codex audited `a9ea4c7`. It independently recomputed the stored historical
verdicts and used controlled local targets, a disposable PostgreSQL cluster and
a synthetic invoice plugin to test assumptions the earlier suites had missed.
The invoice plugin exercised the existing API, storage and CLI with only a new
plugin and its registration in application code.
[Audit](.plans/audit/AUDIT.md) · [Evidence](.plans/audit/EVIDENCE.md)

| Finding | Reproduction and correction |
|---|---|
| AUD-001, AUD-002 | A stale form approved edited content. A separate PostgreSQL interleaving published an unreviewed row with a mismatched checksum. Reviews now echo the displayed `content_sha256`. Stale requests get 409 and missing digests get 428. Draft writes and publication lock the version row and re-read current data. PostgreSQL tests exercise competing operations and JSONB round trips. |
| AUD-003, AUD-004 | Blank non-refusals could certify, and identical chunk IDs earned credit repeatedly. The connector now rejects blank non-refusals and conflicting duplicate IDs. A repeated ID only earns precision credit in its first slot. The ranked evidence retains all slots. |
| AUD-006, AUD-007, AUD-008 | A check mutated nested evidence and changed a later verdict, non-finite gate bounds failed late, and manifests lacked build revisions. Checks now receive isolated copies, canonical observations are normalized before checks, bounds are validated on load, and new manifests can record evaluator and target revisions. A follow-up test closed a custom-copy aliasing path. |
| AUD-005, AUD-009, AUD-010, AUD-013 | Matched documents could supply the wrong passages, precision used the number of returned slots up to k, and pooled refusal hid subgroup failures. The project names the document-label estimands, displays both refusal subgroups and freezes the measured scope in `rag-release` v2. |

The owner chose content-bound approval, a fresh review click after a stale
decision, and the last valid review serialized on unchanged draft content.
The owner kept v1 thresholds, retained document labels and made subgroup
refusal rates diagnostic. The finalized v2 scope covers configured
document-label retrieval, pooled refusal, response validation through the
zero-error gate, and warm-call p95. Semantic answer correctness and complete
passage-level grounding remain outside those gates. Stored reports retain
their original policy snapshots, checksums and verdicts.
[Remediation decisions](.plans/audit-remediation-spec.md#1-decisions) ·
[Release checklist](.plans/FINAL_RELEASE_CHECKLIST.md)

Workstream A established review integrity. B and C handled RAG/policy and
evidence/provenance in parallel Superset worktrees. The coordinator integrated
A, B and C, wired policy scope into the run response, made the CLI fixture
deterministic and brought a test caller onto the digest contract. D finished
the dashboard and reviewer rehearsal on the integrated base. The final merge
preserved W-19 and the owner's release decisions. Independent review then
found that the draft form accepted leading punctuation rejected by the API.
A regression test captured the unexpected draft write, and the form now
validates the key before writing. [Integration handoff](.plans/PROJECT_HANDOFF.md) ·
[Workstream notes](.plans/workspaces/notes)

## Release evidence

- **Local candidate at `be92682`.** The release checklist records 493 backend
  tests passed with 25 PostgreSQL-only skips in the ordinary run, 518 passed
  with disposable PostgreSQL 16, 58 bot tests, 26 frontend tests, a production
  build and clean lint. The API probe passed 31/31 contract checks. The 14 RAG
  stress scenarios matched expected decisions. The v2 oracle certified and the
  always-answering fixture failed pooled refusal on the same frozen set.
- **Reused local evidence.** The checklist carries forward D's Chromium rehearsal
  and the disposable mutation run. The catalog had 98 catches, comprising 97
  named test failures and one known collection/import error. D's test targets
  were synthetic. [Verification details](.plans/FINAL_RELEASE_CHECKLIST.md)
- **Historical live evidence.** `494a6424` certified on `rag-release` v1, core
  0.2.0. `667702c8` failed the latency gate on `rag-illustrative` v0, core
  0.1.0. The audit replayed those stored observations. At the local
  verification checkpoint, a fresh hosted v2 evaluation with build revisions
  remained a separate release step. [Recorded runs](README.md#historical-deployed-runs) ·
  [Release checklist](.plans/FINAL_RELEASE_CHECKLIST.md)
- **Final publication.** Codex verified the documentation-only diff from the
  deployed build and checked the existing v2 report, published case labels and
  both stored observations with read-only requests. That run certified with
  exit 0. `u01` correctly refused and `q23` failed document recall at 0.50.
  [Live v2 evidence](README.md#live-v2-certification)

## Scope clarification and all-three-options integration

The project owner relayed StatusNeo HR's clarification that all three application
patterns are mandatory. Codex checked the original PDF against the requirements.
The brief asks for depth across three applications and describes a prototype
minimum of one. The new decision records HR's direction and retains ADR 0004
as the historical scope record. [ADR 0013](docs/decisions/0013-require-all-three-options.md)

The deadline prompt assigned the coordinator the shared contracts, production
integration and cross-pattern verification. Codex froze the contracts in
`1de0f98` and used Paradev to dispatch four Codex terminals from that commit.
The workers received disjoint ownership for the FAQ target, conversation
plugin, German Credit target and classifier metrics. The coordinator staged
the generated conversation and imported credit cases as unreviewed drafts.

The first local smoke test with the deployed provider failed after valid text
deltas. A direct probe captured two empty terminal stop frames, the second with
usage, before `[DONE]`. The original parser rejected the second frame. B1
reproduced the wire format in a test and normalized the pair to one terminal
frame. Conflicting terminal reasons, new content and stream errors still fail.

The first Linux CI run found that refitting the forest on amd64 under the pinned
libraries produced a different model from the original ARM64 fit. CI had
compared the original validation probabilities with that new fit. C1 retained
the exact packaged artifact and separated three assertions. A fresh export
matches the local estimator, the served artifact matches the frozen validation
reference, and rebuilding in the recorded training environment reproduces the
original bytes. The artifact hashes on the live service were checked directly.

After the Linux suite passed, CI reached four mutation definitions whose source
anchors still pointed to the old classifier implementation. The coordinator
updated the anchors, verified that each injected fault still fails its existing
test, and added a preflight for all 98 anchors before any mutation is applied.

## Dataset approval evidence for Options B and C

The owner requested independent exhaustive audits and a single exact-content
human checkpoint. Three Codex subagents inspected the two datasets, with the
third independently reconstructing the classifier data and challenging the
conversation findings. The independent review caught a Freeze/Unfreeze
substring collision and reversed Saturday hours that the first rubric pass
missed. The coordinator reconciled findings against the FAQ, ran offline
counterexamples and staged 13 conversation corrections as unreviewed draft
edits. Both auditors reproduced the 200 live classifier content digests from
the official source. The approval manifest checks all 224 production digests.
[Dataset review packet](.plans/release-review/REVIEW.md)

## Human approval and final live evaluation

Avi Sharma explicitly approved manifest
`sha256:9fc9c62e28c5728c8748dfe4de193a490b109bfe7e41d9b6cac8eeff3b136809`.
Codex recorded the human review through the per-case digest API and verified
both publication checksums. It submitted exactly four runs under the frozen
policies. The polling client lost its last connection after submitting the
forest run. The saved run ID recovered the completed report by read requests,
so all four submissions and their decisions could be verified.

The paired FAQ runs matched all 72 behavioral verdicts and scores. The literal
rubric flagged a correct $2 monthly-fee answer because its wording missed the
anchors. Codex recorded the false negative alongside the refusal-prefix
findings and the benchmark's negative verdict. The two classifier reports
certified. A separate check recomputed the stored scores, all performance
intervals, calibration, fairness and PSI from the published cases and frozen
artifacts. [Live release evidence](docs/RELEASE_RESULTS.md)
