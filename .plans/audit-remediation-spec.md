# Audit remediation spec

**What this is.** The agreed plan for fixing the independent audit's findings
(`.plans/audit/FINDINGS.md`) before submission. It was written from an interview with the
owner on 29 November 2026. Context, the current state and the full finding list are in
`.plans/PROJECT_HANDOFF.md`. Read that first.

**Baseline.** Commit `a9ea4c7`. All 27 findings are open there and reproduce (handoff §8).

**Rules that apply throughout:**
- `AGENTS.md` (invariants, tests first, definition of done) and the guardrails in handoff
  §13.
- **Nothing is committed, pushed or deployed without the owner's go-ahead at that
  moment.** The approval checkpoints are listed in §5.

---

## 1. Decisions

**Who decided what.** Answers marked *owner* came from the interview. Rows marked
*default* are Claude's design choices, made to carry out the owner's answers. Each
default stands unless the owner vetoes it.

| # | Topic | Decision | Source |
|---|---|---|---|
| D1 | How a review proves what was reviewed (AUD-001) | **Content digest.** The server returns a per-case `content_sha256` with every case it reads out. A review must echo it back. The server recomputes it from the current row, in the same transaction, before applying the review. | owner |
| D2 | Digest missing from a review request | **Rejected with 428 Precondition Required.** | owner |
| D3 | Digest does not match the current content | **409 Conflict.** The body carries the current `content_sha256` and says the case changed; the case keeps its status. | default |
| D4 | Serialising publication against edits (AUD-002) | **A row lock.** Every draft mutation (add, edit, delete, review) and publish first takes `SELECT … FOR UPDATE` on the `dataset_versions` row, then re-reads the cases from the database. Nothing is trusted from a cached relationship. | owner |
| D5 | PostgreSQL for testing | **Install PostgreSQL locally with Homebrew.** The owner approves the install when it happens. The audit's probe then runs offline. Neon is not used for tests. | owner |
| D6 | What the dashboard does on a stale review | **Reload, and show the old and new content side by side.** A fresh approve click is required. | owner |
| D7 | Blank non-refusal (AUD-003) | **ERROR at connector validation.** The zero-error gate then fails the release. | owner |
| D8 | Repeated chunk IDs (AUD-004) | **Each ID counts once.** The first occurrence keeps its rank; later repeats are non-relevant slots. The raw ranked list is kept as evidence. **A repeated ID with different text is an ERROR** at validation. | owner |
| D9 | Relevance semantics (AUD-005 and AUD-013) | **Qualify the existing metrics; keep their IDs.** Check IDs, gates and the denominator ("returned, at most k") stay. The reasons, report labels, README, ARCHITECTURE and ADR 0006 describe them as **document-label** measures, and document the 0, 1 and ≥ k return cases. No passage labels. | owner |
| D10 | Pooled refusal (AUD-010) | **Disclose the subgroups; gate nothing new.** Add two ungated RAG case checks, `refusal_on_answerable` and `refusal_on_unanswerable`. Each is a pass rate, N/A for the other group, and gets a Wilson interval from the unchanged core. | owner |
| D11 | Enabling the subgroup checks on the deployed bot | **Register the bot again under a new name,** `clef-rag-bot-v2`, with the extended check list. There is no PATCH endpoint; the old registration and its runs are untouched. | owner |
| D12 | Scope of "CERTIFIED" (AUD-009) | **A scope field in the policy.** The generic `Policy` model gains an optional scope text. The report, CLI and dashboard show it beside the decision. | owner |
| D13 | The scope text and policy identity | **The scope text is hashed, and the policy becomes `rag-release` v2** with the same thresholds. The checksum must omit the new field when it is empty, so **existing checksums stay byte-identical**: `ebd7156c…` (v1) and `770e4868…` (illustrative). v1 moves to `configs/policies/superseded/`. | owner |
| D14 | Plugin mutation of evidence (AUD-006) | **A deep copy per check.** Each case check and run check gets deep copies of the case and the observation. Persistence serialises the canonical observation captured right after the connector call. Plugins see no change. | owner |
| D15 | Check timeout (AUD-015) | **Document the assumption; no code.** Checks are trusted, fast, in-process code, and `timeout_s` bounds only the connector call. | owner |
| D16 | Build provenance (AUD-008) | **Include it.** Details in §3.6. | owner |
| D17 | Non-finite gate bounds (AUD-007) | **Reject at model validation,** so policy loading fails and names the file and gate. | default (the audit's criterion) |
| D18 | Fixing the hook path (AUD-027) | **Protect published files by name:** `data/testsets/rag-policy-v1.jsonl`, and any file later recorded as published. A new dataset version goes in a new file. | owner |
| D19 | The stale live dataset description | **A one-off edit of that single record, with no new endpoint.** See §3.9. | owner ("dont add a complete patch, just edit this case") |
| D20 | Cut-line | **The must-fix items plus the extras chosen here:** D8, D10–D13 and D16. Every other optional item stays a disclosed limitation (§6). | owner |
| D21 | How the work runs | **One session, in dependency order,** with the `independent-reviewer` agent after every core or dataset change. | owner |
| D22 | Verification | **The reviewer agent, plus the audit probes** turned into permanent tests in fixed mode, **plus a fresh Codex pass** over the remediation diff at the end. | owner |
| D23 | Live service afterwards | **Push, redeploy, register `clef-rag-bot-v2`,** and make **one live run under `rag-release` v2** for a fresh certified example with provenance. The same-policy not-certified example comes from the local stress fixtures. No live failing run. | owner |
| D24 | Recording this in AI_LOG | **One consolidated entry, W-19,** and Codex is added to the Tools table. | owner |
| D25 | `.plans/` | **Committed together with the remediation,** when the owner says so. | owner |
| D26 | The `jmo-workflow` plugin entry | ~~Moved to `.claude/settings.local.json`~~. **Superseded on 29 November 2026:** the owner committed the entry in `.claude/settings.json` (commit `6c4d71c`); D records it as a fact in AI_LOG and ADR 0003 (`.plans/TASKS.md` §6). | owner |
| D27 | Recruiter clarification | **Claude drafts a short note; the owner decides whether to send it.** The documented assumptions stay either way. | owner |
| D28 | The owner's drafts (REFLECTION, AI_LOG) | **Facts only.** Claude corrects numbers and statuses and adds W-19. It never chooses the D-5 concept, rewrites the owner's wording, or fills a "Human review" line. | owner |
| D29 | Demo preparation | **A rehearsal runbook in `.plans/`** (§3.11). | owner |
| D30 | Which checkout to work in | **The Desktop checkout,** where `.plans/` and the plugin live. Run `make setup` there first, so the hooks and tests use its own venv. The other checkout is left alone. | default |

## 2. Version and compatibility rules

These apply to every workstream.

**Bump each version whose output changes:**

| Version | Today | After | Why |
|---|---|---|---|
| `CORE_VERSION` | 0.2.0 | **0.3.0** | One bump for all core changes: D14, D17, the D12 policy field, and the D16 manifest fields |
| API | 0.1.0 | **0.2.0** | The review contract changes (D1, D2) |
| RAG plugin | 1.0.0 | **1.1.0** | |
| RAG connector | 1.0.0 | **1.1.0** | D7, and D8's conflicting-text rule |
| `context_precision_at_k` | 1.0.0 | **1.1.0** | D8 changes its scores on repeats |
| `context_recall`, `mrr`, `refusal_correctness` | 1.0.0 | unchanged | Only their reason wording changes (D9). If a reason's wording is pinned in tests, the wording is the only change. |
| `refusal_on_answerable`, `refusal_on_unanswerable` | — | **1.0.0** | New checks (D10) |

**Pinned values that must stay byte-identical:**
- the dataset checksum
  `sha256:21cd360ef3b076d45c5124fc945fcd975d7f6a01b22da5582abbb9b9c78e0a61`;
- the policy checksums of `rag-release` v1 and `rag-illustrative` v0.

**Expected new checksum:** only `rag-release` v2's. Pin it in `test_policies.py`.

**Historical runs:**
- stored runs, manifests and decisions load and display unchanged;
- a missing new field, such as a revision or the policy scope, shows as "unknown" or
  "not recorded", never as a guessed value.

**Migrations:** none are expected. The digest is computed on read, the lock needs no
column, and the provenance goes in the manifest JSON. If one turns out to be needed, it
is `0004`, and the migration drift test must pass.

**The live bot's numbers:**
- **They should not change.** It returns distinct chunks and non-empty answers, so D7
  and D8 leave its scores alone.
- **If a re-run moves any score, investigate before calling it a fix.**

## 3. Workstreams

**The order is fixed (D21).** Each step ends with:
- `make test` and `make lint`, with the summary lines quoted;
- the matching audit probe in fixed mode;
- the `independent-reviewer` where §3 says so;
- the doc updates for that step.

### 3.1 Dataset integrity: AUD-001 and AUD-002

**Files:**
- `backend/app/services/datasets.py`
- `backend/app/api/datasets.py`
- `backend/app/core/hashing.py`: a generic per-case digest helper
- `frontend/src/pages/VersionPage.tsx`, `frontend/src/api.ts`, `frontend/src/types.ts`
- the tests

**Behaviour:**
1. **Every case the API returns has a top-level `content_sha256`.** It is the SHA-256 of
   that case's canonical content (case key, input, expected, metadata), computed by a
   core hashing helper.
   - `dataset_checksum` must give exactly the same value as today for the same cases.
2. **`POST /cases/{id}/review` requires `content_sha256`:**
   - missing gives 428 (D2);
   - a mismatch gives 409 (D3);
   - this applies to APPROVED and REJECTED alike.
3. **The lock.** Review, edit, add, delete and publish each start by locking the
   version row (D4).
4. **Publish re-reads the cases under the lock, then checks everything again:**
   - every case APPROVED;
   - the version still DRAFT;
   - the checksum computed from the rows it just read.

   It then commits.
5. **Both interleavings, after the fix:**
   - **Edit first:** the publish sees the UNREVIEWED case and is refused (409). The
     version stays a draft.
   - **Publish first:** the edit waits, then sees PUBLISHED, and is refused (409). The
     frozen bytes and their checksum are unchanged.
6. **Kept as they are:**
   - edit invalidation;
   - REJECTED blocking publication;
   - forks inheriting approvals;
   - the ORM immutability guard;
   - the absence of "approve all".
7. **Dashboard (D6):**
   - the review sends the digest of the case it is displaying;
   - on a 409 it refetches the case, shows the previous and current content side by
     side, and requires a new click;
   - with no operator key, the current behaviour stays.

**Tests:**
- `backend/tests/api/test_api.py`: a stale review, a missing digest, a stale rejection,
  and a fresh review that then publishes.
- `backend/tests/integration/test_dataset_lifecycle.py`: the same at service level, plus
  forks keeping approvals.
- `backend/tests/postgres/`: a two-session test of both orders, after installing
  Homebrew PostgreSQL (D5). It covers edit, add, delete and review against publish, and
  at the end a fresh reader must never see a PUBLISHED version with an UNREVIEWED case
  or a checksum mismatch.
- `frontend/src/test/pages.test.tsx`: the 409 reload path, and the diff view.

**Probes, which must pass:**

```bash
backend/.venv/bin/python .plans/audit/repro/review.py --expect fixed --revision-field content_sha256
```

```bash
backend/.venv/bin/python .plans/audit/repro/postgres_publication.py --expect fixed --pg-bin "$(brew --prefix postgresql@16)/bin"
```

Adapt the second probe to the lock boundary if it blocks earlier, as its documentation
allows.

**Review:** `independent-reviewer` (the dataset lifecycle and the core hashing helper).

### 3.2 Core integrity: AUD-006, AUD-007 and the core half of D12 and D16

**Files:**
- `backend/app/core/orchestrator.py`, `certification.py`, `contracts.py`
- `backend/app/services/runs.py`
- `backend/app/services/policies.py`

**Behaviour:**
1. **Deep copies (D14).** Every `CaseCheck.evaluate` and `RunCheck.evaluate` call
   receives a deep copy of the case and observation data. The observation that is
   persisted and referenced as evidence is the one captured right after the connector
   call, never one a check has touched.
   - The manifest's dataset checksum is computed once, from the canonical cases, and
     cannot be affected by checks.
2. **Finite gate bounds (D17).** `Gate` rejects NaN and ±inf in `min` and `max`.
   - Loading a policy file with one fails startup, naming the file and the gate.
   - Valid policies keep their checksums.
3. **Policy scope (D12, D13).** `Policy` gains an optional `scope: str | None`.
   - The checksum serialisation omits it when it is `None`, so every existing checksum
     is unchanged.
   - Decision objects carry the scope text, so stored runs and reports can show it.
4. **Manifest provenance (D16).** The manifest gains `evaluator_revision` and
   `target_revision`, both optional strings. The values are supplied by the run service,
   never discovered by the core.
5. **`CORE_VERSION` becomes 0.3.0** (§2).
6. **Document D15** in ARCHITECTURE and TECHNICAL: the trusted-check assumption, and what
   `timeout_s` covers.

**Tests:**
- `backend/tests/unit/test_orchestrator.py`: a fixture plugin whose case check and run
  check mutate nested dicts and lists. A sentinel check must give the same verdict with
  and without the mutator. The persisted observation and the manifest checksum must stay
  unchanged.
- `test_certification.py` and `test_policies.py`: NaN, `.inf` and `-.inf` in either
  bound, both through the model and through a YAML file. Also: an empty scope keeps the
  old checksum, and a set scope changes it.

**Probes:**

```bash
backend/.venv/bin/python .plans/audit/repro/core.py --probe mutation --expect fixed
```

```bash
backend/.venv/bin/python .plans/audit/repro/core.py --probe policy --expect fixed
```

The timeout probe keeps its baseline result: D15 is documented, not built.

**Review:** `independent-reviewer`, required for any core change. Also run
`/review-architecture`.

### 3.3 RAG shape and repeats: AUD-003 and AUD-004

**Files:**
- `backend/app/plugins/rag/schemas.py`, `connector.py`, `checks.py`
- `backend/tests/plugins/test_rag_*.py`

**Behaviour:**
1. **Blank answers (D7).** A response that is not a refusal must have an answer
   containing non-whitespace characters, or the connector raises and the core records
   ERROR.
   - "Not a refusal" means `refused: false`, or no flag and no refusal phrase.
   - An explicit `refused: true` with an empty answer stays valid.
2. **Repeats (D8):**
   - **Conflicting text:** a response that repeats a `chunk_id` with different text is
     invalid, so ERROR.
   - **Exact repeats** are valid. In `context_precision_at_k` each `chunk_id` counts
     as relevant at most once; later repeats are non-relevant slots.
   - **Recall and MRR are unchanged.** Recall already counts documents once, and MRR
     uses the first hit.
   - **Ranks** are the raw slot positions, recorded in evidence.
   - **The reasons** say how many repeats there were.
3. **Versions as in §2.**

**Tests:**
- empty and whitespace non-refusals become ERROR;
- refused-with-empty stays valid;
- five exact repeats give precision 0.2;
- a repeat before the cutoff, a repeat after the first hit, and the same ID with
  different text (ERROR);
- distinct chunks from distinct documents behave exactly as today.

**Stress check:**
- `rag_stress.py --scenario blank_answers_good_retrieval` and
  `--scenario repeat_one_relevant_chunk` must now be **not certified** under the
  release policy;
- the other twelve scenarios keep their decisions.

The audit script asserts the old baseline, so compare by hand, or add a
`--expect-fixed` table in a copy under `backend/tests/`.

### 3.4 Subgroup refusal checks: AUD-010 (D10, D11)

**Files:** `backend/app/plugins/rag/checks.py` and `plugin.py`, and the tests.

**Behaviour:**
- **`refusal_on_answerable`:** PASS when an answerable case is not refused, FAIL when it
  is, N/A for unanswerable cases.
- **`refusal_on_unanswerable`:** the mirror image.
- **Both are pass rates,** so the core gives them Wilson intervals unchanged.
- **Neither is gated** in `rag-release` v2.
- **The existing `refusal_correctness`** stays as the gated, pooled metric. Its reason
  and report label say "pooled".

**Tests:**
- 34/34 and 11/11 on the published set with the oracle fixture;
- 9/11 in the two-unanswerables scenario, while the pooled value is 43/45;
- N/A and ERROR behaviour.

**Live part, deferred to §3.10:** register `clef-rag-bot-v2` with the six checks.

### 3.5 Policy v2: D12 and D13

- **New file** `configs/policies/rag-release-v2.yaml` (the file name is a default):
  - name `rag-release`, version "2";
  - the same gates and `max_error_rate: 0`;
  - a scope text.
- **Original proposed scope text.** The owner’s final wording is in
  `configs/policies/rag-release-v2.yaml`. See the
  [final release checklist](FINAL_RELEASE_CHECKLIST.md) for OD-2:
  > Certifies document-label retrieval (precision@5, recall, MRR, with relevance judged by
  > whether a returned chunk comes from a labelled document), pooled refusal correctness,
  > warm-call p95 latency and zero errors, on the 45-case `rag-policy-v1` set. It does not
  > score whether the answer text is correct or supported by the retrieved passages.
- **Move `rag-release.yaml` (v1) to `configs/policies/superseded/`.**
- **Update `test_policies.py`:**
  - the service offers only v2;
  - v1's and v2's checksums are pinned;
  - v2 certifies the stored metrics of run `494a6424`, with refusal borderline;
  - v2 fails a run just past each threshold;
  - the two-miss behaviour is unchanged.
- **The report, CLI output and dashboard show the scope** beside the decision.

### 3.6 Build provenance: AUD-008 (D16)

- **Evaluator.** `/health` gains `build: {"revision": <RENDER_GIT_COMMIT or "unknown">}`.
  The run service writes the same value to the manifest's `evaluator_revision`.
- **Bot.** `applications/rag_demo` `/health` gains the same `build.revision`.
- **Target.** The run service reads `build.revision` from the warm-up response JSON when
  it is present, and stores it as `target_revision`. Otherwise it records "not reported".
  - This is a convention of the run service, not the core: a target that reports no
    revision is never guessed.
- **The report and dashboard show both revisions.** Historical runs show "not recorded".
- **Tests:**
  - with a synthetic `RENDER_GIT_COMMIT`, both healths and a persisted run record it;
  - without one, "unknown";
  - an old manifest still loads.
- **Probe:** `.plans/audit/repro/provenance.py` without `--expect-baseline` must show both
  fields present. Add the integration test that the audit describes.

### 3.7 Harness and the mutation check: AUD-027

- **`.claude/hooks/protect-files.sh`:**
  - replace the `data/datasets/published/*` rule with an explicit list of published
    test-set files, starting with `data/testsets/rag-policy-v1.jsonl` (D18);
  - update `CLAUDE.md` to say so.
- **`scripts/mutation_check.py`:**
  - report a mutation whose pytest run fails at collection separately ("caught by
    collection error") from one caught by a named failing test;
  - add mutation anchors for every fix in §3.1 to §3.6;
  - keep the existing 79, updating any anchor the fixes move.
- **Settings (D26, superseded):** the `jmo-workflow` entry stays committed in
  `.claude/settings.json` (`6c4d71c`), by the owner's choice.

### 3.8 Documentation corrections: AUD-005, 009, 010, 013, 018 and 021

| File | Change |
|---|---|
| `docs/TASKS.md` | One multi-document case (q23), not three. Tick each remediation item, with a dated verification line. |
| `docs/ARCHITECTURE.md` | Warm-up stores the final status, error, duration and attempt count, not every attempt. The metric table uses document-label wording, the denominator rules and the repeat rule. Review digest and lock. Check isolation. Policy scope. Provenance. D15. |
| `docs/decisions/0008-hosting.md` | The "unfinished cases become ERROR" passage is marked superseded: an interrupted run keeps no results and no decision (ADR 0009). |
| `docs/decisions/0006-option-a-corpus-and-relevance.md` | Name the estimands: document-label precision among returned chunks, document recall at k, MRR at k by document label. Cover the 0, 1 and ≥ k cases and the repeat rule. |
| `docs/decisions/0010-release-policy.md` | Scope "a real regression fails" to the measured dimensions. Add v2 (scope only, same thresholds) and the subgroup checks. |
| A new ADR, `0011-review-concurrency-and-evidence-isolation.md` | D1–D4, D14 and D16, with the reasons. |
| `README.md` | "Certified" scoped as in the v2 scope text. The metric wording. The subgroup counts. The new certified run (§3.10) beside the historical examples. A same-policy not-certified example from the local stress fixture, clearly labelled as local. Warm-latency labelling (AUD-018). |
| `docs/TECHNICAL.md` | The same scope and metric wording. The known-limitations list updated from handoff §10. |
| `docs/ACCEPTANCE_CRITERIA.md` | The rows in handoff §5 are restated. New rows for stale review, the publish race, blank answers, repeats, mutation isolation, finite bounds, subgroups, policy scope and provenance, each with its test. A status changes only after its evidence has run. |
| `AI_LOG.md` (D24, D28) | **W-19:** the Codex audit found defects in code Claude wrote and had marked verified, which the suite, the mutation check and Claude's own reviewer all missed: the stale approval, the publish race, blank answers and evidence mutation. Then how each was fixed. Add Codex to the Tools table. Correct the stale counts. Touch nothing the owner writes. |
| `docs/REFLECTION.md` (D28) | Facts only: "63 planted bugs" becomes the new mutation count, and update statuses. Leave §1's three candidates and every owner line. |

### 3.9 One-off fix to the dataset description (D19)

**The record.** Dataset `50b8b539167c44d9a605cb64c6510239` still describes itself as
"awaiting human review".
- The description lives on the `datasets` table. It is not part of any version's
  content, checksum or ORM guard, so changing it cannot affect integrity.

**How:**
- one targeted `UPDATE datasets SET description = … WHERE id = '50b8b539…'`;
- against production;
- executed once, with the owner's approval at that moment;
- the connection string comes from the keychain and is never printed;
- the before and after values are recorded in TASKS.

**No endpoint is added.**

**Proposed text,** for the owner to approve:
> Option A questions over the Clef handbook; drafted by Claude, reviewed and corrected by a
> person, published as v1 (data/testsets/README.md).

### 3.10 Release and deployment (D23)

These run after §3.1 to §3.9 are green and reviewed. **Each step needs the owner's
go-ahead.**
1. **Commit** in logical commits (dataset integrity, core, RAG, policy v2, provenance,
   harness, docs), with `.plans/` included (D25).
2. **Push to `main`.** Render redeploys the bot, the API and the dashboard. Then check
   both `/health` endpoints show `build.revision` equal to the pushed commit.
3. **Register `clef-rag-bot-v2`** (D11): the same URL, warm-up URL and `auth_token_env`
   as `clef-rag-bot`, with the six checks.
4. **One live run** under `rag-release` v2, against dataset v1 (about $0.008). Expect:
   - CERTIFIED, exit 0;
   - unchanged retrieval scores;
   - refusal borderline;
   - answerable 34/34 and unanswerable 11/11, with Wilson intervals;
   - both revisions in the manifest.
5. **The §3.9 description fix.**
6. **Update the README and TASKS** with the run ID.
7. **A manual browser walkthrough** of the two-click path on the live dashboard. It is
   recorded for AUD-024 only when actually done.

### 3.11 Owner-facing drafts

Two drafts in `.plans/`. Neither is ever sent or published by Claude.
- **`.plans/recruiter-clarification-draft.md` (D27).** A short note asking:
  - whether "core plus one option" is the intended reading;
  - whether the CC0 Clef handbook is an acceptable substitute for the promised corpus.
- **`.plans/demo-runbook.md` (D29).** A rehearsal script:
  - open the live dashboard, find q23's failure in two clicks, and trace it from the test
    case through the raw response, its checks, the aggregate and the gate;
  - work out the 45/45 Wilson bound (0.921) and the 11/11 bound (0.741) by hand;
  - show the stale-review regression test failing on the old code and passing now;
  - show the local same-policy pass and fail (the oracle and always-answering fixtures);
  - a plugin-only change that could be made live, for example a new ungated check;
  - pre-demo wake-ups: open both `/health` endpoints a few minutes early.

## 4. Done criteria for the remediation

The remediation is done when every one of these holds:
- [ ] **The audit probes,** run in fixed mode or by the stated comparison, are:
  - AUD-001 `review.py`: 409 or 428 as specified;
  - AUD-002 `postgres_publication.py`: on local PostgreSQL;
  - AUD-006 and AUD-007 `core.py`;
  - AUD-003 and AUD-004 in the stress scenarios;
  - AUD-008 `provenance.py`.
- [ ] **Each probe is also a permanent test** under `backend/tests/` or
  `frontend/src/test/`.
- [ ] **`make test`, `make lint`, `make frontend-test` and the PostgreSQL suite pass.**
  Quote their summary lines.
- [ ] **The mutation check** reports every mutation, with collection errors listed
  separately, and no survivors.
- [ ] **Pinned checksums are unchanged:** the dataset, and policies v1 and v0. v2 is
  pinned.
- [ ] **`independent-reviewer`** has found no blocking issue in §3.1 and §3.2, and every
  should-fix is either fixed or recorded.
- [ ] **`/review-architecture`** is clean, and the import-boundary tests pass.
- [ ] **The docs in §3.8 match the code.** `/verify-assignment` gives no row
  contradicting handoff §5's corrected statuses.
- [ ] **A fresh Codex pass** over `git diff a9ea4c7..HEAD` raises no new high finding
  (D22).
- [ ] **CI is green** on the pushed commit, and the live run in §3.10 is recorded, only
  if the owner approved the deploy.

## 5. Approval checkpoints

Claude stops at each of these and asks the owner:

| When | Approval needed for |
|---|---|
| Before §3.1's PostgreSQL tests | Installing PostgreSQL with Homebrew |
| Before §3.5 is final | The v2 scope wording |
| Before §3.9 | The description text, and the one production `UPDATE` |
| §3.10 | Commit, push (which redeploys), registering `clef-rag-bot-v2`, the paid live run |
| Before the Codex re-audit | Sharing the diff with Codex (no secrets in it) |

## 6. Out of scope

These stay as disclosed limitations, per D20:
- **AUD-011:** authenticated reviewer identity and a review ledger.
- **AUD-012:** a privileged database writer.
- **AUD-014:** chunk identity across chunker builds.
- **AUD-015:** a check timeout (documented only).
- **AUD-020:** run-level evidence links.
- **AUD-023:** access control for private targets.
- **Leases** for overlapping processes.
- **Passage labels and answer-grounding or correctness scoring.**
- **A gated unanswerable-only threshold.**
- **A live not-certified run** (the local fixture instead).
- **Options B and C.**
- **Owner and external items:** AUD-019, AUD-024 (beyond the walkthrough in §3.10),
  AUD-025 and AUD-026, and the owner's D-4 and D-5 text (AUD-022).

## 7. Risks to watch

- **Changing the checksum serialisation is the riskiest edit.** Any change to how
  `Policy` or the cases are dumped can change pinned checksums. Run the checksum pins
  first and often.
- **`SELECT … FOR UPDATE` does nothing on SQLite.** The race is proven only by the
  PostgreSQL tests, so §3.1 is not done without them.
- **Deep copies must not change the evidence shape.** The persisted observation JSON for
  an unchanged plugin must be byte-identical to today's. Compare a stored fixture.
- **The dashboard must take the digest from the server,** never compute canonical JSON
  in the browser. A JavaScript re-implementation would drift from Python's.
- **The release depends on several things lining up:**
  - Render redeploys all three services on one push;
  - a cold bot can 502 the first live run (W-15 and W-16);
  - so wake it from the client first, as `ai-eval run` already does.
