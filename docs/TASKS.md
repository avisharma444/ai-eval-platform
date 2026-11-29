# Tasks

Foundational V1. Research-inspired extensions (metamorphic testing, differential
evaluation, adaptive sampling, regression comparison) start only after Phase 5.

## Phase 0 — Agent harness
- [x] `AGENTS.md`, `CLAUDE.md`, path-scoped rules
- [x] `independent-reviewer` and `test-engineer` agents
- [x] `/implement-feature`, `/review-architecture`, `/verify-assignment` skills
- [x] File-protection and post-edit hooks
- [x] Requirements transcribed with IDs; acceptance criteria mapped to tests
- [x] Mutation check (`scripts/mutation_check.py`): 9 injected core bugs, all caught
- [x] GitHub Actions (`.github/workflows/ci.yml`): lint, import boundary, tests, mutation check; first run green on 2026-11-27

## Phase 1 — Core (in memory)
- [x] Pydantic contracts and verdict enums
- [x] Connector, case-check, run-check and plugin interfaces
- [x] Plugin registry
- [x] Deterministic fixture plugin (test-only)
- [x] Orchestrator with error isolation, timeouts, bounded concurrency
- [x] Aggregation: N/A exclusion, pass/error rates, p50/p95, seeded bootstrap intervals
- [x] Certification engine and policy checksums
- [x] Canonical dataset checksum
- [x] Complete in-memory run → certification test

Phase 1 verification (2026-11-27): `make test` → 70 passed; `make lint` clean;
`scripts/mutation_check.py` → 9/9 injected bugs caught. The `independent-reviewer`
agent has not yet reviewed this code.

## Phase 2 — Persistence and dataset lifecycle
- [x] SQLAlchemy models + Alembic migration for datasets, versions and cases (run tables come with Phase 3)
- [x] Dataset creation and draft versions
- [x] Review workflow (every case starts unreviewed; edits clear review; rejected blocks publish)
- [x] Immutable publication with checksum; edit → new draft (service check + ORM flush guard)
- [x] Runs only against published versions (service refuses drafts; core re-verifies checksum)
- [x] Migration drift test (migrated schema == models) and downgrade test

Phase 2 verification (2026-11-27): `make test` → 100 passed; `make lint` clean;
`scripts/mutation_check.py` → 15/15 injected bugs caught (9 core, 6 lifecycle).
Tested on SQLite only; PostgreSQL unverified (Q-5). The `independent-reviewer`
agent has not yet reviewed Phase 1 or Phase 2.

## Phase 3 — Persistent evaluation pipeline
- [x] Models + migration 0002 for applications, runs, observations, check results, metrics,
  decisions. Policies are YAML config instead of a table (ADR 0009)
- [x] Run service persisting observations, results, metrics, decisions separately
- [x] Background execution (DB-backed status, no queue). On startup, runs left
  QUEUED/RUNNING become INTERRUPTED with no results and no decision (Render may
  restart a free service at any time, ADR 0008)
- [x] Warm a sleeping target before timing starts (`warmup_url`, outcome stored on the run
  and shown in the report; migration 0003)
- [x] Access control on the evaluator API (operator key; target tokens bound to their URL).
  Original note: (anyone who can start runs can point an
  `EVAL_TARGET_*` token at any URL; ADR 0008)
- [x] REST API (`app/api`, table in `ARCHITECTURE.md`): operator key on writes, open reads,
  report with a link from each failure to its observation (R-12)
- [x] `scripts/import_testset.py`: load a JSONL set as GENERATED/UNREVIEWED cases
- [x] Verify against PostgreSQL (Q-5): `tests/postgres` passed 9/9 on Neon (PostgreSQL 18.7,
  2026-11-28); skipped in CI and locally without `TEST_DATABASE_URL`
- [ ] Leases on runs (claimed-by and heartbeat), so overlapping processes do not interrupt
  each other's runs (ADR 0009)
- [x] Bind each `EVAL_TARGET_*` token to an allowed URL prefix (`<name>_URL`), so an operator
  cannot send it elsewhere (review S3)

Phase 3 verification (2026-11-28):
- **Tests and lint:** `make test` gives 222 + 48 passed; lint is clean.
- **Independent reviewer:** found 1 blocking issue for deployment (B1, final status
  not a compare-and-set) and 9 should-fix issues. B1 and S1–S9 are fixed, each with
  a test, and most nits too (ADR 0009 §6).
- **Mutation check:** 52/52 caught, 18 of them new in Phase 3 (10 for the review
  fixes).
- **End to end, on scratch SQLite:** the real RAG plugin and the extractive bot gave
  the same scores and dataset checksum as the script path, and the report linked
  each failure to its observation.
- **Not verified:** PostgreSQL.

## Phase 4 — Option A (ADR 0004, ADR 0006, ADR 0007)
- [x] Corpus: Clef handbook, 38 CC0 docs, pinned commit, per-file checksums (`data/corpus/clef-handbook`)
- [x] RAG demo application: BM25 retrieval, coverage-based refusal, `/query` returns answer + ranked chunks
- [x] LLM answer generation: OpenRouter, pinned `openai/gpt-4o-mini-2024-07-18`; extractive generator kept as the no-LLM baseline (ADR 0007)
- [x] RAG plugin: HTTP connector + precision@k, context recall, MRR, refusal correctness (zero `app/core` changes)
- [x] Question set drafted: 45 questions, 11 unanswerable (3 near-miss), one multi-document case (q23) (`data/testsets/rag-policy-v1.jsonl`)
- [x] Human review of all 45 questions, then publish: reviewed by Avi Sharma in chat and
  recorded through the deployed API (39 approved, 6 corrected then approved; AI_LOG W-14).
  Published v1, checksum `sha256:21cd360ef3b076d4…`, identical to the repo file (2026-11-28)
- [x] Release thresholds (Q-6): `rag-release` v1, the owner's values; the illustrative
  policy moved to `configs/policies/superseded/` (ADR 0010)
- [ ] Split refusal into over-refusal and answered-unanswerable metrics, so hallucination
  can be gated on its own (ADR 0010: at 0.95, 2 of the 11 unanswerable may be answered)
- [x] One certified and one not-certified run. Both are on the deployed service, with
  the same bot and set.
  - Run `667702c8faaf4db086d2b493b79526cd` on the deployed service, reviewed set, live bot,
    `rag-illustrative`. Precision@5 0.524, recall 0.985 (q23 misses the vacation
    policy), MRR 0.971, refusal 45/45, p95 3,143 ms. Not certified on latency;
    exit code 1.
  - **Certified:** run `dc34a04b41244332a42cdb8f71e2ccc6`, under `rag-release` v1
    (ADR 0010), started with `ai-eval run`.
    - Precision@5 0.524, recall 0.985, MRR 0.971, refusal 45/45, p95 3,336 ms
      (p50 2,297 ms).
    - No gate was borderline; exit code 0. q23 still fails recall.
  - **Certified again under core 0.2.0:** run `494a64248c5b43db9866cc42e75431c1` (2026-11-29).
    - Same scores; p95 2,732 ms.
    - Refusal now 1.000 [0.921, 1.000], borderline against 0.95; still exit 0.
  - **Not certified under `rag-release`: none yet.** The not-certified run above was
    judged by the superseded policy.
  - The run before it, `689d8c89128a4730bdc53fa8e8d68371`, recorded 180 ERROR results: Render answered
    502 while the bot was booting and the warm-up made only one request. The
    warm-up now retries (AI_LOG W-15)

Phase 4 progress (2026-11-27): `make test` → 128 + 10 passed; lint clean;
`scripts/mutation_check.py` → 23/23 injected bugs caught. Baseline run of the
extractive bot (k = 5): precision@5 0.52, recall 0.97, MRR 1.00, refusal
correctness 0.89 (5 over-refusals, 0 under-refusals), p95 15 ms.

LLM generator (2026-11-27): `make test` → 128 + 30 passed; lint clean;
`scripts/mutation_check.py` → 30/30 caught (after adding a test the check showed
was missing, see AI_LOG W-6). Two live runs (`scripts/run_rag_eval.py`): retrieval
unchanged, refusal correctness 1.00 (45/45), p95 2.4 s and 2.7 s, identical verdicts
across runs while 7/45 answers changed wording; $0.013 spent of the $3 key limit.

Found by the live run, fixed 2026-11-28 with the owner's go-ahead (core 0.2.0):
- [x] **Core:** bootstrap intervals collapsed to a point when every value was identical
  (refusal 45/45 reported as [1.000, 1.000]). Fixed:
  - pass rates now carry a Wilson interval (45/45 gives 0.921–1.0);
  - a zero-width interval is not reported, and the metric is flagged low-confidence;
  - a value on its bound with no interval is borderline;
  - `CORE_VERSION` is 0.2.0.
  The independent reviewer's findings were fixed (AI_LOG W-18).

## Phase 5 — Product and delivery
- [x] Dashboard, dataset review UI, two-click failure drill-down (`frontend/`, 15 tests,
  checked in a browser against a local API: the two-click path, the review screen with and
  without the key, phone width)
- [x] CLI with exit codes 0 / 1 (and 2 = no verdict): `ai-eval run|result`, 19 tests, used live on
  the deployed service
- [x] Hosting decided: Render free + Neon (ADR 0008, Q-3)
- [x] Bot deployable: `render.yaml`, `.python-version`, bearer token on `/query`,
  connector sends it by reference (`auth_token_env`); build and start rehearsed locally
- [x] Bot deployed on Render: <https://clef-rag-bot.onrender.com> (2026-11-28, commit `3bc5395`)
- [x] Backend deployable: `ai-eval-api` in `render.yaml` (migrations at start, generated
  operator key, bot token via `fromService`, no SQLite fallback on Render); the build and
  start were rehearsed locally, including a live run against the deployed bot
- [x] Backend deployed with Neon: <https://ai-eval-api-y9jf.onrender.com> (2026-11-28). Bot registered; the 45
  questions are loaded as GENERATED/UNREVIEWED
- [x] Bot token reached the backend through `fromService`: the live `/health` reports
  `EVAL_TARGET_RAG_BOT_TOKEN` set, allowed URL `https://clef-rag-bot.onrender.com/`
  (2026-11-28). That it equals the bot's token is proven by the first real run

Deployment prep, backend (2026-11-28): `make test` → 245 passed (+ 9 PostgreSQL tests
skipped) + 52 passed; lint clean; `scripts/mutation_check.py` → 58/58 caught.
- [x] Dashboard deployed: <https://ai-eval-dashboard.onrender.com> (2026-11-28). It is the same build as local (matching
  bundle hash), loads the live runs, and the two-click path works on the real run 667702c8

Deployment prep (2026-11-27): `make test` → 137 + 48 passed; lint clean;
`scripts/mutation_check.py` → 34/34 caught. Render's build (`pip install
./applications/rag_demo`) and start command were rehearsed in a fresh Python 3.11
environment: 401 without the token; a full 45-question run through the token gave
the same scores as before (p95 2.6 s); token and key absent from every output.
Live on Render (2026-11-28): the Blueprint built unchanged. `/health` matched the
local corpus checksum and LLM pins; `/query` returned 401 without the token. A full
45-question run against the deployed bot (`scripts/run_rag_eval.py`, from the
owner's Mac):
- retrieval and refusal scores were identical to the local runs, with no errors;
- p50 / p95 latency was 2.3 / 3.0 s;
- the run cost $0.0077, and the key had $0.028 spent in total.
- [x] Minimal classifier plugin (ADR 0004), in its own commit with zero changes under
  `app/core`:
  - the `http-prediction` connector;
  - `accuracy` (per case), `auc` with a seeded stratified bootstrap, and
    `selection_rate_ratio`, which is N/A without a declared sensitive attribute;
  - 56 tests, including certification end to end through the API and CLI.
  It has no deployed target or policy.
- [x] Written deliverables (2026-11-28):
  - README (S-1): option chosen, live URLs, local setup, real example inputs and outputs,
    the certified and not-certified runs, dependencies, tests, future work
  - `docs/TECHNICAL.md` (D-2)
  - `docs/ARCHITECTURE_DIAGRAM.md` (D-3): two Mermaid diagrams, both parsed with
    Mermaid 11.4.1
  - AI_LOG (D-4): leads with W-3 and W-14 and the nine prompts that mattered most
  - `docs/REFLECTION.md` (D-5)
- [ ] **Owner:** keep one of the three concepts in `docs/REFLECTION.md` §1, and fill in the
  AI_LOG "Human review" lines in your own words
- [ ] (gap, seen on the live dashboard) No check scores the answer itself: on q23 the LLM bot
  stated the vacation notice from a remote-work passage it retrieved. Candidates: a grounding
  check computed in code (answer claims must come from retrieved text) or a pinned LLM judge
  (R-18); not built

## Phase 6 — Submission hardening (independent audit remediation)

- [x] **Step 1, review and publication integrity (AUD-001, AUD-002; ADR 0011; API
  0.2.0), 2026-11-29:**
  - a review names the content it reviewed (`content_sha256`): 428 if it is missing,
    409 with the current digest if it is stale;
  - every draft change and publish locks the version row, then re-reads what it judges;
  - the dashboard reloads a refused review and shows what was reviewed beside the
    current content;
  - case content must use finite numbers (NaN and infinity get 422).

  Verified on 2026-11-29:
  - backend: 406 passed, 25 skipped, with the pre-existing timing-dependent
    `test_cli.py::test_a_target_that_never_wakes_is_reported_and_the_run_still_starts`
    deselected. It fails in some `make test` runs and passes in others, and it is not
    related to this change;
  - `applications/rag_demo`: 55 passed;
  - dashboard: 21 passed, and the build succeeds;
  - local PostgreSQL 16.16: `tests/postgres` 25 passed;
  - both audit probes pass in fixed mode;
  - the mutation check, run in a disposable copy: 87/87 caught, 8 of them new.

  OD-1 resolved for final release. A matching digest on an unchanged draft
  allows a later valid review to replace the current decision (ADR 0011).

- [x] **Step 2, RAG semantics and policy scope, 2026-11-29:** reject blank
  non-refusals and conflicting chunk IDs, credit each ID once, keep the raw
  ranked list, show both refusal subgroups, refuse non-finite thresholds, and
  freeze the scope under `rag-release` v2. The local oracle pass and
  always-answering fail use the same policy and dataset.
- [x] **Step 3, canonical evidence and provenance, 2026-11-29:** snapshot cases,
  normalize connector output before retaining it, copy each check context,
  and record the evaluator and warm-up target revisions in the run manifest.
  The A–C integration checkpoint passed 518 backend tests with PostgreSQL,
  58 bot tests and 31/31 contract probes.
- [x] **Step 4, dashboard and submission evidence, 2026-11-29:** create and
  review a test set in the browser, publish and evaluate it, show the frozen
  scope beside the evaluated dataset, inspect gates and uncertainty, and
  drill into both case and run-level evidence. Local Chromium used the
  integrated API and synthetic RAG and classifier targets.
- [x] **Harness and rehearsal, 2026-11-29:** 7/7 hook checks passed.
  A disposable mutation run caught 98/98, with 97 named test failures and
  one collection/import error. The [demo runbook](../.plans/demo-runbook.md)
  records the local controls and deployed walkthrough.
- [x] **Final local verification:** all four workstreams integrated with the
  approved scope and checksum. See the [release checklist](../.plans/FINAL_RELEASE_CHECKLIST.md)
  and [requirements status](COMPLIANCE.md).
- [x] **Stage 5 production release, 2026-11-29:** all three services deployed
  `be92682` and CI passed. The [single live v2 run](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb)
  certified with exit 0. The deployed two-click walkthrough passed and Neon
  remained at Alembic `0003`. The optional description edit remains under OD-3.

## Phase 7 — All three application patterns (ADR 0013)

- [x] Freeze workstream ownership and connector, case and metric contracts.
- [x] Stage 24 generated conversation cases and 200 imported German Credit cases
  as unreviewed production drafts.
- [x] Verify and integrate B1, B2, C1 and C2 through the shared evaluator.
- [x] Deploy the combined target and verify the evaluator, dashboard and existing
  RAG release evidence.
- [x] Audit all 224 cases with independent review and stage 13 supported FAQ
  corrections. [Exact-content review packet](../.plans/release-review/REVIEW.md)
- [x] Record explicit human approval and publish both versions with the approved
  checksums. Complete the conversation pair and both classifier runs.
- [x] Independently verify the stored metrics and intervals. Record the two
  FAQ failures and two classifier certifications. [Release results](RELEASE_RESULTS.md)
- [x] Prepare the five-minute walkthrough and submission email draft.
