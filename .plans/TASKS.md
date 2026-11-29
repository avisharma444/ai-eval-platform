# Submission-hardening tasks

**What this is.** The execution plan for the audit remediation, split into four
workstreams (A to D) that can run in separate workspaces.
- **Sources:** `.plans/audit-remediation-spec.md` (the approved spec, decisions D1–D30),
  `.plans/PROJECT_HANDOFF.md` (project state) and `.plans/audit/FINDINGS.md` (the
  findings).
- **Each workspace's own prompt** is in `.plans/workspaces/`.
- **Parallel workspaces replace spec D21** ("one session, in order"), at the owner's
  request on 29 November 2026. Every other spec decision stands.

**Current checkpoint (29 November 2026).** A, B and C are integrated and
Workspace D is unblocked. See §9 for the verified commit history, test outcomes
and remaining release verification. The plan started at `6c4d71c` above
`a9ea4c7`, the audited main revision. The owner kept the
`jmo-workflow@jmo-skills` entry in `.claude/settings.json` in `6c4d71c`,
superseding spec D26.

---

## 1. Rules for every workspace

These are not negotiable. They repeat `AGENTS.md`, `CLAUDE.md` and the owner's
guardrails.

1. **Nothing leaves the machine.**
   - Never push, merge into `main`, deploy, or open a PR.
   - Never call the deployed services: `ai-eval-api-y9jf.onrender.com`,
     `clef-rag-bot.onrender.com`, `ai-eval-dashboard.onrender.com`.
   - Never call OpenRouter or Neon.
   - The only network use allowed is the dependency installs in `make setup` and
     `npm ci`.
2. **Never touch production data or history:**
   - no write to any deployed database;
   - no rewriting of stored runs, manifests or decisions;
   - no edit to the published dataset: `data/testsets/rag-policy-v1.jsonl`, or v1 in
     any database.
3. **No secrets.**
   - Do not read the macOS keychain.
   - Do not create, copy or read `.env` files.
   - Unset `DATABASE_URL` and `TEST_DATABASE_URL` unless a step below sets them to a
     throwaway local database.
4. **Local and disposable only:**
   - SQLite in memory or in a temp directory;
   - for PostgreSQL, a throwaway local cluster on a Unix socket (§7.3);
   - targets mocked with `httpx.MockTransport` or in-process FastAPI apps;
   - any deploy revision in a test is a synthetic value set with `monkeypatch`.
5. **Stay inside your file ownership** (§3).
   - If you need a change outside it, stop and write the request in your notes file
     (§4, C-11) for the coordinator. Do not make it yourself.
   - Never edit `docs/REQUIREMENTS.md`, `.env*` or the published test set; the
     protect-files hook blocks these. If a hook blocks you, stop and ask.
6. **Never decide on the owner's behalf.** That rules out:
   - changing a threshold;
   - approving a test case;
   - choosing the D-5 concept;
   - writing an AI_LOG "Human review" line;
   - choosing policy scope wording that §6 lists as an owner decision.
7. **Commits:** only on your own branch, at the boundaries your prompt lists.
   - Stage files by path, never with `git add -A` or `git add .`.
   - Never commit `.claude/settings.local.json`, `.env*`, `dist/`, `build/`, `*.db` or
     scratch files.
   - End each commit message with the attribution line the session instructs.
8. **Definition of done (`AGENTS.md`):**
   - tests first;
   - `make test` and `make lint` run and quoted;
   - the independent reviewer for any change to `backend/app/core`, the dataset
     lifecycle, aggregation or certification;
   - the limitations stated.
   Never say a test passed unless you saw it pass.

## 2. The workstreams at a glance

| WS | Name | Findings | Branch | Base | Depends on | Can run in parallel with |
|---|---|---|---|---|---|---|
| A | Review and publication integrity | AUD-001, AUD-002 (plus OD-1, a follow-up from the review) | `remediation/a-review-integrity` | `submission/hardening` at `6c4d71c` | nothing | nothing: it goes first |
| B | RAG evaluation correctness and policy semantics | AUD-003, AUD-004, AUD-005, AUD-007, AUD-009, AUD-010, AUD-013 | `remediation/b-rag-semantics` | `submission/hardening` after A is merged | A merged; contracts C-2 to C-4 | C, D-early |
| C | Core evidence isolation and deployment provenance | AUD-006, AUD-008, AUD-015 (docs only) | `remediation/c-evidence-provenance` | `submission/hardening` after A is merged | A merged; contracts C-5 to C-7 | B, D-early |
| D | Dashboard usability and submission evidence | AUD-017 (local example), AUD-018, AUD-021, AUD-022 (facts only), AUD-024 (preparation), AUD-027 | `remediation/d-dashboard-evidence` | `submission/hardening` after A is merged; rebased onto it again for D-late | D-early: A merged. D-late: B and C merged | D-early: with B and C. D-late: nothing |

**Out of scope.** These stay disclosed limitations (spec §6):
- AUD-011, AUD-012, AUD-014, AUD-015 (a code timeout), AUD-020 and AUD-023;
- leases;
- passage labels;
- answer scoring;
- a gated unanswerable-only threshold;
- Options B and C;
- the external items AUD-019, AUD-024 (beyond preparation), AUD-025 and AUD-026.

## 3. File ownership

**The rule.** Every file the remediation touches has exactly one owner. The two
exceptions are listed under "Shared, by region" below.
- **"Owner"** means the only workstream allowed to edit the file.
- **Anything not listed** belongs to no workstream: it stays untouched.

| Path | Owner | Notes |
|---|---|---|
| `backend/app/services/datasets.py`, `services/errors.py`, `api/datasets.py` | A | Done |
| `backend/app/api/main.py` | A (error handlers, imports, `API_VERSION`); C (the `/health` body only) | C starts from A's commit, so the hunks don't collide |
| `backend/app/core/certification.py`, `backend/app/services/policies.py` | B | A core change, so the reviewer is required |
| `backend/app/plugins/rag/*.py` | B | |
| `backend/app/api/runs.py` | B (`run_json` and `decision_json` policy dicts only) | C needs no change here: revisions go in the manifest JSON, which is already returned |
| `backend/app/cli.py` | B (prints the policy scope) | |
| `configs/policies/**` | B | Adds v2 and moves v1 to `superseded/` |
| `backend/app/core/orchestrator.py`, `backend/app/core/contracts.py` | C | Owns `CORE_VERSION`. A core change, so the reviewer is required |
| `backend/app/services/runs.py` | C | |
| `applications/rag_demo/rag_demo/app.py` | C (`/health` `build` field only) | |
| `backend/app/plugins/classifier/**`, `backend/app/persistence/**`, `backend/migrations/**`, `backend/app/core/{aggregation,hashing,registry,enums,exceptions}.py`, `render.yaml` | **nobody** | A migration or one of these files needing a change stops the work (C-8) |
| `backend/tests/integration/test_dataset_lifecycle.py`, `tests/api/test_api.py`, `tests/postgres/test_postgres.py`, `tests/data/test_rag_testset.py` | A | B and C put new API tests in new files |
| `backend/tests/integration/test_classifier_plugin.py` | A (review call site, done) | |
| `backend/tests/cli/test_cli.py` | A (review call site, done), then B (the scope line) | Sequential |
| `backend/tests/integration/test_runs.py` | A (one review call site, done), then C | Sequential |
| `backend/tests/unit/test_certification.py`, `tests/integration/test_policies.py`, `tests/plugins/test_rag_*.py`, `tests/integration/test_rag_end_to_end.py` | B | |
| New: `tests/api/test_policy_scope.py`, `tests/integration/test_release_policy_examples.py` | B | |
| `backend/tests/unit/test_orchestrator.py` | C | |
| New: `tests/api/test_provenance.py`, `tests/fixtures/mutating_plugin.py` | C | |
| `applications/rag_demo/tests/test_rag_demo.py` | C | |
| `frontend/src/pages/VersionPage.tsx` | A | Done |
| `frontend/src/types.ts`, `styles.css`, `test/fixtures.ts`, `test/pages.test.tsx` | A (the `Case` type and the review styles and tests, done), then D (everything else) | Sequential |
| `frontend/src/pages/RunReportPage.tsx`, `RunsPage.tsx`, `CaseEvidencePage.tsx`, `ui.tsx` | D | |
| `docs/ARCHITECTURE.md` | A ("Dataset lifecycle" section and the review row of the API table, done), then D (all the rest) | |
| `docs/ACCEPTANCE_CRITERIA.md` | A (rows 43–44), then D (all other rows and statuses) | |
| `docs/TASKS.md` | A (the Phase 6 "Step 1" bullet), then D (everything else) | |
| `docs/decisions/0011-review-integrity.md` (new) | A | |
| `docs/decisions/0006-*.md`, `0010-*.md` | B | |
| `docs/decisions/0012-evidence-isolation-and-provenance.md` (new) | C | |
| `README.md`, `docs/TECHNICAL.md`, `docs/ARCHITECTURE_DIAGRAM.md`, `docs/DEPLOYMENT.md`, `docs/OPEN_QUESTIONS.md`, `docs/decisions/0003-agent-harness-scope.md` (a dated factual note only), `docs/decisions/0008-hosting.md`, `AI_LOG.md`, `docs/REFLECTION.md`, `CLAUDE.md`, `.claude/hooks/protect-files.sh` | D | AI_LOG and REFLECTION: facts only (spec D28) |
| `scripts/mutation_check.py` | Shared, by region (C-9) | |
| `.plans/workspaces/notes/<WS>.md` | Each workstream writes its own | |
| `.plans/recruiter-clarification-draft.md`, `.plans/demo-runbook.md` | D | |
| `.plans/audit/**`, `.plans/PROJECT_HANDOFF.md`, `.plans/audit-remediation-spec.md`, `.plans/TASKS.md`, `.plans/workspaces/*.md` | Coordinator only | The audit probes are read-only. Adapt a probe only in a scratch copy |
| `data/**`, `docs/REQUIREMENTS.md`, `.env*` | **nobody** | |
| `.claude/settings.json`, `.claude/settings.local.json`, `.claude/agents/**` | **nobody** | The plugin entry was committed in `6c4d71c` |

## 4. Shared contracts

These are frozen before Stage 1. Workstreams B, C and D build against these exact names.
A change to any of them is a coordinator decision, recorded here, before anyone
depends on it.

- **C-1: the review API (A, done; API 0.2.0).**
  - Every case read (`GET /versions/{id}`, the POST and PATCH replies) carries
    `content_sha256: "sha256:<hex>"`. It is the SHA-256 of canonical
    `{id, input, expected, metadata}`, the same per-case object the dataset checksum
    hashes, computed from the stored row.
  - `POST /cases/{id}/review` takes `{reviewer, decision, note?, content_sha256}`:
    - an unknown case gives 404;
    - a published version gives 409;
    - a missing or blank digest gives 428;
    - a mismatch gives 409 with `{detail, content_sha256: <current>}`.
  - The match is exact.
  - **This contract changes only if the owner's OD-1 answer requires it, inside A.**
- **C-2: policy model and checksum (B).**
  - `CertificationPolicy` gains `scope: str | None = None`.
  - `CertificationPolicy.checksum` omits `scope` when it is `None`. So these stay
    byte-identical, and tests pin them:
    - `rag-release` v1 `sha256:ebd7156c…5d1f`;
    - `rag-illustrative` v0 `sha256:770e4868…d6bf`;
    - every stored run's `policy_checksum`.
  - `Gate.min` and `Gate.max` reject NaN and ±inf. Loading a policy file with one fails
    with `PolicyConfigError`, naming the file and the gate.
  - **Served policy:** `rag-release` v2 in `configs/policies/rag-release-v2.yaml`. Its
    gates and `max_error_rate: 0` are v1's, and it adds a scope text (OD-2).
  - **Superseded:** v1 moves to `configs/policies/superseded/rag-release-v1.yaml`.
- **C-3: the policy scope in API output (B).**
  - `run_json(...)["policy"]` gains `scope`, taken from the run's frozen policy copy
    (`run.policy.get("scope")`). It is `null` for historical runs.
  - The report's `run.policy.scope` follows, and `GET /policies` items carry `scope`
    automatically.
  - `decision_json` is unchanged. There is no new database column.
  - The CLI prints `  scope: <text>` under the policy line when present.
- **C-4: RAG checks and versions (B).**
  - **New case checks**, both `PASS_RATE`, version 1.0.0, and ungated in v2:
    - `refusal_on_answerable` (N/A for unanswerable cases);
    - `refusal_on_unanswerable` (N/A for answerable cases).
  - **Registration order:** precision, recall, mrr, refusal_correctness,
    refusal_on_answerable, refusal_on_unanswerable.
  - **Versions:** the RAG plugin, `HttpRagConnector` and `context_precision_at_k` go to
    1.1.0. Recall, mrr and refusal_correctness stay 1.0.0, because only their reason
    wording changes.
- **C-5: manifest provenance (C).**
  - `RunSpec` gains `evaluator_revision: str | None = None` and
    `target_revision: str | None = None`.
  - `RunManifest` copies both. The core never reads the environment.
  - **The run service supplies them:**
    - `evaluator_revision` is `RENDER_GIT_COMMIT` stripped, or `None`;
    - `target_revision` is the warm-up response's JSON `build.revision`, when it is a
      string matching `^[0-9A-Za-z._-]{1,64}$`; otherwise `None`.
  - **In stored manifests,** a missing key means "not recorded" (a historical run), and
    `null` means "not reported".
- **C-6: build identity on `/health` (C).**
  - Both the evaluator and the bot `/health` gain
    `"build": {"revision": <RENDER_GIT_COMMIT or "unknown">}`.
  - No other field changes.
- **C-7: version numbers.**
  - **`CORE_VERSION`:** C changes it, once, to `0.3.0`. The comment lists AUD-006,
    AUD-007, the policy scope (C-2) and the manifest revisions.
  - **`API_VERSION`:** stays `0.2.0` for the whole remediation, because B's and C's
    additions are additive.
  - **RAG versions:** B owns them (C-4).
- **C-8: no migrations.** None of A–D needs one: the scope lives in the run's policy
  copy, and the revisions in the manifest JSON. A workstream that finds it needs a
  migration, or an edit to `backend/app/persistence/**`, stops and asks the coordinator.
- **C-9: `scripts/mutation_check.py` regions.**
  - **A:** entries inside the existing "dataset lifecycle" block (done; 84 entries in
    total).
  - **B:** a new block headed `# -- remediation B: RAG semantics and policy`, inserted
    immediately before `# -- deployment auth`.
  - **C:** a new block headed `# -- remediation C: evidence isolation and provenance`,
    inserted immediately before `# -- classifier plugin`.
  - **D:** edits only the runner code below the closing `]`.
  - **Anchors:** every anchor must stay unique. Re-run the anchor check (§7.4) after
    editing source that an existing anchor points at.
- **C-10: test files.** New behaviour gets new test files where §3 says so. Never
  weaken, skip or delete an existing test. If one must change because a contract
  changed, say why in the commit message.
- **C-11: notes for D.**
  - B and C do not edit the shared docs (README, TECHNICAL, ARCHITECTURE outside A's
    section, ACCEPTANCE, docs/TASKS, AI_LOG).
  - Instead, each writes `.plans/workspaces/notes/<WS>.md` with:
    - the behaviour changes;
    - new and changed test names, for the acceptance rows;
    - the doc text that needs changing;
    - any AI mistakes worth recording, for W-19;
    - any request for files outside its ownership.
  - D turns these into the shared docs.

## 5. Execution plan

```
integration branch: submission/hardening  (6c4d71c = the plan; main untouched until Stage 5)

Stage 0  coordinator, sequential ──────────────────────────────────────────────┐
  0.1 finish A: PostgreSQL suite + AUD-002 probe ✓, full mutation run ✓,
      OD-1, ADR 0011
  0.2 plugin entry: committed in 6c4d71c (owner's decision; supersedes D26) ✓
  0.3 plan committed on submission/hardening (6c4d71c) ✓
  0.4 OWNER OK → git switch -c remediation/a-review-integrity (from
      submission/hardening, carrying A's uncommitted work); commit A1–A4 (+A5)
  0.5 OWNER OK → coordinator merges A into submission/hardening; verify (§8)
  0.6 coordinator creates worktrees for B, C, D from submission/hardening
                                                                                 │
Stage 1  parallel ───────────────────────────────────────────────────────────── ┤
  B  remediation/b-rag-semantics          (core certification.py + RAG plugin)   │
  C  remediation/c-evidence-provenance    (core orchestrator.py + runs service)  │
  D-early  remediation/d-dashboard-evidence  (harness, AUD-021 docs, drafts)     │
                                                                                 │
Stage 2  coordinator, sequential (OWNER OK to merge locally) ────────────────── ┤
  into submission/hardening:
    merge B  → verify (§8)
    merge C  → verify (§8)   (C rebased onto submission/hardening first if needed)
                                                                                 │
Stage 3  D-late, alone: rebase D onto submission/hardening; dashboard + docs ── ┤
  merge D into submission/hardening → verify (§8)                                │
                                                                                 │
Stage 4  whole-remediation verification (§8, full) + Codex re-audit (owner) ─── ┤
                                                                                 │
Stage 5  OWNER-GATED release (not a workstream) ─────────────────────────────── ┘
  merge submission/hardening into main, push (redeploys), check /health
  build.revision, register clef-rag-bot-v2, one live run under rag-release v2,
  the one-off dataset description update (spec §3.9), record the run in
  README/TASKS, CI green
```

**Why this order.**
1. **A goes first.** It is nearly done, and it changes `api/main.py`, `types.ts`,
   `styles.css`, `pages.test.tsx`, `test_runs.py` and `test_cli.py`, which C, D and B
   then edit. Merging A into `submission/hardening` before the other worktrees are cut
   removes those overlaps.
2. **B and C can run in parallel.** Their files are disjoint (§3), and contracts
   C-2 to C-7 fix every name they share.
   - Both change `backend/app/core`, in different files.
   - The single `CORE_VERSION` bump belongs to C.
   - Each needs its own independent review of its core diff, and Stage 4 reviews the
     combined core.
3. **B merges before C.** C's bump then lands with every core change already in
   place, and C's persisted-run provenance test runs against B's policy model.
   - The opposite order works too: the integrator fixes the `CORE_VERSION` comment.
   - If C finishes first, it waits. It does not merge first.
4. **D is split.**
   - **D-early's files** (harness, AUD-021 docs, drafts) overlap nobody's.
   - **D-late's dashboard and shared docs** need B's and C's merged API fields and their
     notes, so D-late runs alone after Stage 2.
5. **Release is never a workstream.** Pushing, deploying, live writes and paid runs
   happen only in Stage 5, each with the owner's explicit approval.

**Gates between stages:**
- **Stage 0 to Stage 1:** OD-1 answered; A committed and merged into
  `submission/hardening`; §8 green there, with the PostgreSQL suite; worktrees created.
- **Stage 2, each merge:** §8 green on `submission/hardening`, before the next merge.
- **Stage 3 to Stage 4:** D merged; §8 green; the docs reconciled with the notes.
- **Stage 4 to Stage 5:**
  - the full §8 green, including the PostgreSQL suite, all audit probes in fixed mode,
    and the mutation check;
  - no blocking finding from the independent reviewer or the Codex re-audit;
  - the owner approves.

## 6. Owner decisions outstanding

| ID | Decision | Blocks | Recommendation |
|---|---|---|---|
| OD-1 | Today, a stale approval of **unchanged** content silently overwrites a concurrent rejection, and its note is lost (an independent-review finding). Either bind the review state the reviewer saw (a second precondition field, `review_status`), or record it under AUD-011's "latest decision wins" model. | Finishing A (Stage 0) | Bind the state: a small change inside A's files |
| OD-2 | The `rag-release` v2 scope wording (spec §3.5 has a proposal) | B's commit B5 | Approve the proposal or edit it |
| OD-3 | The new dataset description text, and the one production `UPDATE` (spec §3.9) | Stage 5 only | — |
| OD-4 | Approval to create `remediation/a-review-integrity` and commit A1–A4 (+A5), and to merge each workstream locally into `submission/hardening` | Stage 0.4–0.5 and Stages 2–3 | — |
| OD-5 | Stage 5 as a whole: merge into `main`, push, deploy, register `clef-rag-bot-v2`, and one paid live run | Stage 5 | — |

**Decided since the spec:**
- **The `jmo-workflow@jmo-skills` plugin entry stays in the committed
  `.claude/settings.json`** (commit `6c4d71c`, the owner's choice, 29 November 2026).
  This supersedes spec D26. D records it as a fact in AI_LOG's rules-files list and in
  ADR 0003.
- **The integration branch is `submission/hardening`,** not the `remediation/integration`
  an earlier draft of this plan named.

## 7. Local environment recipes

### 7.1 Create a workspace (coordinator, Stage 0.6)

Run this only after A is merged into `submission/hardening` (Stage 0.5):

```bash
cd ~/Desktop/github_projects/ai-eval-platform
```

```bash
git worktree add ../ai-eval-ws-b -b remediation/b-rag-semantics submission/hardening
```

```bash
git worktree add ../ai-eval-ws-c -b remediation/c-evidence-provenance submission/hardening
```

```bash
git worktree add ../ai-eval-ws-d -b remediation/d-dashboard-evidence submission/hardening
```

Each worktree gets its own venv: run `make setup` in it, and for D also
`cd frontend && npm ci`. `.plans/` is committed (`6c4d71c`), so every worktree has it.

### 7.1a Merge a workstream (coordinator only, with the owner's OK)

Use one `--no-ff` merge per workstream, so each stays visible in the history:

```bash
git switch submission/hardening
```

```bash
git merge --no-ff remediation/b-rag-semantics
```

Then run §8 before the next merge. Never merge into `main` outside Stage 5.

### 7.2 Environment hygiene, in every shell

```bash
unset DATABASE_URL TEST_DATABASE_URL EVAL_API_KEY OPENROUTER_API_KEY RENDER_GIT_COMMIT
```

Check that no `.env` exists in the worktree: `ls -a | grep -x .env` must print nothing.
`make` would otherwise load it.

### 7.3 A throwaway PostgreSQL 16 (A and Stage 4 only)

PostgreSQL 16.16 is installed with Homebrew. The binaries are in
`/opt/homebrew/opt/postgresql@16/bin`; they are keg-only, so they are not on the PATH.
This recipe was verified on 2026-11-29. Two macOS details matter:
- **`LC_ALL=C`** is required. Without it the server stops with "postmaster became
  multithreaded during startup".
- **The socket directory needs a short path.** macOS limits a socket path to 103 bytes,
  so put the socket under `/tmp`. The data directory can live anywhere.

```bash
export LC_ALL=C; PGBIN=/opt/homebrew/opt/postgresql@16/bin
PGTMP="$(mktemp -d)"; SOCK="$(mktemp -d /tmp/aeppg.XXXX)"
"$PGBIN/initdb" -D "$PGTMP/data" --auth=trust --username=postgres -E UTF8 --locale=C >/dev/null
"$PGBIN/pg_ctl" -D "$PGTMP/data" -l "$PGTMP/log" -o "-c listen_addresses= -k $SOCK" -w start
export TEST_DATABASE_URL="postgresql://postgres@/postgres?host=$SOCK"
(cd backend && .venv/bin/python -m pytest -q -p no:cacheprovider tests/postgres)
"$PGBIN/pg_ctl" -D "$PGTMP/data" -m fast -w stop; unset TEST_DATABASE_URL; rm -rf "$SOCK" "$PGTMP"
```

The audit's `postgres_publication.py` creates its own cluster under `/tmp`. Run it with
`LC_ALL=C` as well.

### 7.4 Mutation-anchor check, which is fast and changes no files

```bash
backend/.venv/bin/python -c "
from pathlib import Path; s=Path('scripts/mutation_check.py').read_text(); ns={'__file__':str(Path('scripts/mutation_check.py').resolve())}
exec(s.split('survivors = []')[0], ns); r=Path('.').resolve(); a=r/'backend/app'
bad=[n for n,f,o,_ in ns['MUTATIONS'] if ((r/f) if f.startswith('applications/') else (a/f)).read_text().count(o)!=1]
print(len(ns['MUTATIONS']),'mutations; bad anchors:',bad or 'none')"
```

**The full mutation check rewrites source files while it runs.** Run it only in a
disposable copy:
- `rsync` the worktree, excluding `.git`, `node_modules` and `backend/.venv`;
- symlink the venv into the copy;
- run `backend/.venv/bin/python scripts/mutation_check.py <copy>` from the copy.

## 8. Verification at each merge (the integration checklist)

Run these on the integration head after each merge:

```bash
make test && make lint
```

```bash
make frontend-test
```

Then the audit probes, from the repo root, with `backend/.venv/bin/python -W ignore`:
- `.plans/audit/repro/review.py --expect fixed --revision-field content_sha256`
  (after A);
- `.plans/audit/repro/rag_stress.py` with no flag, to compare decisions (after B):
  - `blank_answers_good_retrieval` and `repeat_one_relevant_chunk` must now be
    NOT_CERTIFIED;
  - the other twelve decisions are unchanged;
- `.plans/audit/repro/core.py --probe mutation --expect fixed` and
  `--probe policy --expect fixed` (after B and C);
- `.plans/audit/repro/provenance.py` (after C):
  - both health surfaces show the revision;
  - `run_manifest` stays false by design, because the probe calls the core directly
    and the core never reads the environment;
  - the persisted-run test in C covers the manifest.

**The full set, in Stage 4,** adds:
- the PostgreSQL suite (§7.3);
- a scratch copy of `postgres_publication.py --expect fixed`. The probe's own
  `review_case` call needs `content_sha256=ds.content_digest(case)` under the C-1
  contract, so adapt it in the copy only;
- the full mutation check in a disposable copy: all entries caught, with collection
  errors reported separately;
- `/review-architecture`;
- `/verify-assignment`;
- the `independent-reviewer` agent on `git diff 6c4d71c..submission/hardening` (the code since the plan commit);
- the owner's Codex re-audit of the same diff.

**Pinned values that must hold at every merge:**
- the dataset checksum `sha256:21cd360e…0a61`, in `tests/data/test_rag_testset.py`;
- the `rag-release` v1 checksum `ebd7156c…`;
- the `rag-illustrative` v0 checksum `770e4868…`;
- after C, `CORE_VERSION == "0.3.0"`;
- `API_VERSION == "0.2.0"`.

## 9. Status

### A+B+C integration checkpoint (29 November 2026)

- A merged in `c3eaedd`, B in `99064c8`, and C in `c4f9a74`. The
  integration-only test fixes are `cd62405` (exact scope assertion),
  `97dab26` (bounded retry fixture), and `3e1c3d2` (required review digest).
  `631dee158b7f67876518e139ab293f01291019bc` carries seven pre-existing
  plan edits. It contains no implementation or test changes.
- **Workspace D is unblocked.** Use the coordinator handoff commit on local
  `submission/hardening` as the D base. The verified runtime tree is the one
  at `631dee1`. API 0.2.0 and core 0.3.0 implement the shared contracts
  in §4. Workstream D remains responsible for its dashboard, harness and
  documentation.
- The focused independent integration review found no blocker for D. Run and
  report scope comes from the stored policy snapshot, and historical runs
  return null for missing scope. The dataset checksum and policy v0/v1 hashes
  match their pins, and the unchanged v1 gates are pinned under a new v2 hash.
  The version-row lock serializes draft writes and publication on PostgreSQL.
  Runs verify the published checksum and use the stored configuration and
  policy. The core normalizes connector JSON while retaining the raw ranked
  RAG chunks, and each check gets its own copy. Health stays additive and
  the 404/409/422/428 handler contracts remain distinct.
- The integration fixes preserve the CLI deadline assertions, retain an exact
  policy-object comparison and require the digest in the scope test. The
  mutation catalog retains all 79 baseline entries and adds 19 (A 8, B 6,
  C 5). All 98 names and source anchors are unique. The completed copy
  predates the test-only tightening in `3e1c3d2`. The named mutation
  failures did not come from that test, and the tightened test passed in both
  full backend runs.

| Check | Result on the combined A+B+C code |
|---|---|
| Ordinary backend via `make test` | `493 passed, 25 skipped, 2 warnings in 10.05s`. The skips require PostgreSQL. |
| All backend tests with a disposable PostgreSQL 16 cluster | `518 passed, 1 warning in 9.42s`. Includes all 25 PostgreSQL tests. |
| Demo bot via `make test` | `58 passed, 2 warnings in 0.56s`. |
| Frontend with the existing installed dependencies | `Tests 21 passed (21)`. TypeScript and Vite production build succeeded. |
| Architecture and lint | `9 passed in 0.29s`. Ruff reported `All checks passed!`. |
| Audit reproduction | Stale review returns 409. The PostgreSQL publication race leaves the version DRAFT and the edited case UNREVIEWED. Evidence isolation and finite bounds pass. Both health endpoints report the synthetic revision, and persisted-run tests verify the manifest. |
| RAG stress | 14 scenarios. Blank non-refusals and repeated relevant chunks now fail certification. The other 12 decisions match the historical probe baseline. |
| Workspace D API probe | `31/31 contract checks passed` using a local API and a synthetic target. |
| Mutation run | `98/98 caught; survivors: none`, `exit=0` in `/tmp/integ_mutation.log`. 97 named failing tests and one known collection error (`core imports a plugin`). |

### Remaining release verification

- A's changes and ADR 0011 are merged. OD-1 remains open for same-content
  review races. A later decision can supersede an earlier one on unchanged
  content. PostgreSQL serializes these writes, and the content digest protects
  against reviews of edited content.
- OD-2 remains open for the frozen v2 scope wording. It describes the 45-case
  reference dataset at k=5. The API also accepts other published RAG datasets
  and check settings. D should display the actual run dataset with the scope.
- D and Stage 4 remain open. Reconcile the shared docs and W-19 after D.
  Run the final suites, assignment verification and whole-remediation review
  on the combined A+B+C+D tree. Update the mutation runner to report
  collection errors separately and rerun it there. Review coverage for the
  merged scope and health surfaces and for PostgreSQL JSONB reply digests,
  which have direct tests outside the current mutation catalog.
- Stage 5 remains owner-gated (OD-3 and OD-5). This checkpoint uses local
  fixtures and a disposable database.
