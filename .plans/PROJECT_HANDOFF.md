# Project handoff: ai-eval-platform


## Final release candidate (29 November 2026)

All four workstreams and the owner decisions are integrated locally. The
[final release checklist](FINAL_RELEASE_CHECKLIST.md) records the combined
verification and owner-gated deployment sequence. Use
[requirements status](../docs/COMPLIANCE.md) for outstanding submission items.

## A+B+C handoff checkpoint (29 November 2026)

**Workspace D is unblocked.** Base D on the coordinator handoff commit at the
tip of local `submission/hardening`. The verified runtime tree is
`631dee158b7f67876518e139ab293f01291019bc`. The workstream merges are A
`c3eaedd`, B `99064c8` and C `c4f9a74`, followed by test fixes
`cd62405`, `97dab26` and `3e1c3d2`. Commit `631dee1` contains seven
pre-existing plan edits. The coordinator fast-forward preserves the merged
history. The Desktop checkout's 27 pre-integration edits are preserved in
the Git stash titled "Pre-A+B+C integration Desktop worktree".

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

The focused integration review checked scope and checksum compatibility, JSON
evidence isolation and RAG scoring, the publication lock and run snapshots,
API health and review errors, mutation coverage, and changes to assertions.
No issue blocks D. D's contract details and open items are in §9 of
`.plans/TASKS.md`. OD-1 and OD-2 are resolved in the final release
follow-up. The [release checklist](FINAL_RELEASE_CHECKLIST.md) records the
approved behavior, v2 scope and outstanding gates.
The Stage 4 verification must account for the collection error and rerun
mutation verification after D changes the runner. Stage 5 is owner-gated.

## Historical audit handoff

The material below describes the morning audit at `a9ea4c7`. Its pre-fix
findings, checkout state and test claims are retained as historical evidence.
Use the current handoff and `.plans/TASKS.md` for active work.


**Purpose.** This document lets a new Claude Code or Codex session continue the project
without the earlier conversation. It reconciles the project's own record (docs, ADRs,
`AI_LOG.md`, tests) with the independent Codex audit in `.plans/audit/`. Where the two
disagree, the audit's reproduced evidence wins over earlier claims of completion.

**State this describes.**
- **Commit:** `a9ea4c72e237a16f88514762f1f8fd70c0807d0d` on `main`. This is the audited
  commit, and also local `HEAD` and `origin/main`.
- **Date:** 29 November 2026.
- **Nothing has been fixed since the audit.** Every finding below is still open. They were
  re-run on this commit (section 8).

**Rules for whoever picks this up.**
- **No commits, pushes or deploys** without the owner's explicit go-ahead. This handoff
  itself is uncommitted.
- **Secrets.** Read secrets only from the macOS keychain, and never print them
  (section 13).

---

## Contents

1. [Read this first](#1-read-this-first)
2. [The assignment and the scope decisions](#2-the-assignment-and-the-scope-decisions)
3. [Architecture and implementation status](#3-architecture-and-implementation-status)
4. [Design decisions and their rationale (ADRs)](#4-design-decisions-and-their-rationale)
5. [Requirements, reconciled with the audit](#5-requirements-reconciled-with-the-audit)
6. [Deployment and database (no secrets)](#6-deployment-and-database)
7. [Dataset, corpus, policy and run versions](#7-dataset-corpus-policy-and-run-versions)
8. [Test infrastructure and the verified baseline](#8-test-infrastructure-and-the-verified-baseline)
9. [Audit findings AUD-001 to AUD-027](#9-audit-findings)
10. [Deliberate scope decisions versus genuine defects](#10-deliberate-scope-decisions-versus-genuine-defects)
11. [Completed versus outstanding work](#11-completed-versus-outstanding-work)
12. [Dependencies and a recommended order](#12-dependencies-and-a-recommended-order)
13. [Agent instructions, skills, commands and guardrails](#13-agent-instructions-skills-commands-and-guardrails)
14. [Earlier claims that no longer hold](#14-earlier-claims-that-no-longer-hold)
15. [Decisions only the owner can make](#15-decisions-only-the-owner-can-make)

---

## 1. Read this first

**Two checkouts.** There are two local checkouts of the same GitHub repo (private:
`avisharma444/ai-eval-platform`). Both are at `a9ea4c7`, and their tracked source is
identical (checked with `diff -rq`).

| Checkout | What is special about it |
|---|---|
| `~/Desktop/github_projects/ai-eval-platform` (this one) | Holds `.plans/audit/` (untracked) and this handoff. **No `backend/.venv`** and no `frontend/node_modules`. One uncommitted change: `.claude/settings.json` gains `"enabledPlugins": {"jmo-workflow@jmo-skills": true}`. This session did not make that change; the owner should decide whether to keep it. |
| `~/ai-eval-platform` | The checkout the build was done in. It has `backend/.venv` (Python 3.11.5) with the backend and `rag_demo` installed editable, `frontend/node_modules`, and a git-ignored `.env`. It has no `.plans/`. |

**Consequences of the two checkouts:**
- **Run `make setup` here before editing code.** The post-edit hook skips its ruff and
  import-boundary checks silently when `backend/.venv` is missing. Separately, the main
  venv's editable `rag_demo` points at the other checkout.
- **`.plans/` is not in `.gitignore`.** A `git add -A` would commit the audit. Ask the
  owner before committing it.

**Read in this order:**
1. This file.
2. `.plans/audit/FINDINGS.md`: 27 findings, each with its acceptance criteria.
3. `.plans/audit/AUDIT.md`: the reasoning and the stress matrix.
4. `.plans/audit/EVIDENCE.md`: how to run the probes.
5. `.plans/audit/INTERVIEW.md`: the claims register and the readiness checklist.
6. `AGENTS.md`: the invariants.
7. `docs/REQUIREMENTS.md`.
8. `docs/ACCEPTANCE_CRITERIA.md`.

**The short version:**
- The deployed Option A prototype works, and the core really is pattern-agnostic.
- **Two review-integrity defects break R-04.** They are mandatory fixes.
- **Several certification claims are broader than the metrics measure:**
  - blank, wrong or unsupported answers can certify;
  - so can wrong passages from the right documents, and repeated chunks.
- **A plugin can mutate evidence after it has been hashed.**
- **The owner's written deliverables are still drafts:** the D-4 human-review lines and
  the D-5 concept choice.

## 2. The assignment and the scope decisions

**Source.** The brief is "FDE Assignment StatusNeo: Build a Pluggable Evaluation Service
for AI Applications". It is a 3-page PDF, held outside the repo in the owner's
Downloads folder, SHA-256
`3fcb0cbc2c2ba9bd3bc98903c564a96493622ffb626ff00d49207866b69bdb5c` (matches the audit).
`docs/REQUIREMENTS.md` transcribes it with IDs. That file is protected by a hook.

**What the brief asks for:**
- **The goal.** A deployed evaluation service that certifies an AI application before
  release, with evidence a reviewer can check.
- **Pluggable.** A new kind of application is added by writing a connector and some
  checks, not a new service.
- **Test sets:**
  - frozen once published, with a checksum;
  - any edit creates a new version;
  - LLM-generated cases start unreviewed, and publishing is refused until a person has
    reviewed every case.
- **Verdicts:**
  - every check returns pass, fail, N/A or error, with a reason and a pointer to the
    evidence;
  - N/A is never 0, and an error counts as a fail;
  - latency is reported as p50/p95, never as a mean.
- **Decision.** Thresholds in config, and a certified / not certified verdict that is
  also a CLI exit code (0/1).
- **Report.** A reviewer finds the failing case and its cause in two clicks.
- **The three options:**
  - **A, RAG:** about 40 provided documents; precision@k, recall, MRR and refusal;
    at least 30 questions, 8 or more of them unanswerable.
  - **B, conversational:** a scoped assistant behind an OpenAI-compatible endpoint.
  - **C, classic ML:** two classifiers; AUC, F1 and accuracy with bootstrap intervals,
    calibration, fairness and PSI.
- **What the system must demonstrate:** a clean core/option split, honest missing data,
  reproducibility and stated uncertainty.
- **Deliverables:**
  - D-1, the deployed prototype (the core plus one option, an LLM for A or B, scores in
    code);
  - D-2, technical documentation;
  - D-3, an architecture diagram;
  - D-4, `AI_LOG.md`;
  - D-5, research and reflection;
  - D-6, a 45-minute live demo;
  - S-1, the README and repo access.
- **Time budget:** 72 hours.

**Scope decisions made, and their status:**

| ID | Question | Decision | Status after the audit |
|---|---|---|---|
| Q-1 | All three options, or the core plus one? | **Option A in full, plus a minimal classifier plugin** as the extensibility proof (ADR 0004). The developer decided this. | **Defensible but unconfirmed.** Page 1 says "Evaluate All 3 Application in Depth"; page 2's mandatory D-1 says "the core, plus one option". The recruiter was never asked (AUD-026). |
| Q-2 | Is the corpus provided? | **The public CC0 Clef handbook** (38 docs) instead of the promised synthetic set (ADR 0006). | The substitution is disclosed. That the reviewers would never supply the set is **claimed only**, and nobody approved the substitution (AUD-019). |
| Q-3 | Hosting? | Render free plan (bot, API, dashboard) plus Neon free PostgreSQL. The owner decided (ADR 0008). | Stands. |
| Q-4 | LLM? | OpenRouter, pinned `openai/gpt-4o-mini-2024-07-18`, provider pinned, temperature 0, seed 7 (ADR 0007). There is no LLM judge. | Stands. |
| Q-5 | PostgreSQL verification? | 9 PostgreSQL tests passed on Neon (PostgreSQL 18.7), 2026-11-28. | The audit reproduced them on a local PostgreSQL 16.2, but found a concurrency race they do not cover (AUD-002). The Neon run is claimed only. |
| Q-6 | Release thresholds? | `rag-release` v1, the owner's values (ADR 0010). | Stands. The pooled-refusal risk is disclosed (AUD-010). |

**Deliberately out of scope** (ADR 0004, `docs/TECHNICAL.md` §7):
- all of Option B;
- most of Option C: trained models, a prediction service, F1, calibration,
  equal-opportunity gap and PSI;
- answer-text scoring, and any LLM judge;
- leases for overlapping workers;
- per-person reviewer accounts;
- partial-result storage.

## 3. Architecture and implementation status

**Shape.** A modular monolith (ADR 0001): one FastAPI backend, PostgreSQL, a React
dashboard and a CLI. The application under test is a separate HTTP service.

```
frontend/ (React 18, Vite 6)  ─┐
ai-eval CLI (backend/app/cli.py) ─┤ HTTPS JSON
                                  ▼
backend/app/api      routes; operator key on writes, reads open
backend/app/services datasets · runs (background task, warm-up, recovery) · policies (YAML)
backend/app/persistence  SQLAlchemy 2 models, before_flush immutability guard, Alembic 0001–0003
backend/app/core     application-agnostic: contracts, registry, orchestrator, aggregation,
                     certification, hashing, enums   (imports stdlib + pydantic only)
backend/app/plugins  rag/ (Option A) · classifier/ (extensibility proof); registered in plugins/__init__.py
applications/rag_demo  the bot under test: BM25 over the corpus, LLM answers via OpenRouter
configs/policies/      rag-release.yaml (served) · superseded/rag-illustrative.yaml (not loaded)
data/corpus/clef-handbook  38 docs + manifest.json (per-file SHA-256)
data/testsets/rag-policy-v1.jsonl  the 45 reviewed questions (identical to the published v1)
```

### The core (`backend/app/core`), at `CORE_VERSION = "0.2.0"`

- **Contracts** (`contracts.py`):
  - the interfaces `Connector`, `CaseCheck`, `RunCheck` and `ApplicationPlugin`;
  - frozen Pydantic models for `TestCase`, `Observation` and `CheckResult`.
  - **The freezing is shallow.** Nested dicts are mutable (AUD-006).
- **Orchestrator** (`orchestrator.py`):
  - verifies the dataset checksum before any target call;
  - runs connector calls with bounded concurrency and an `asyncio.wait_for` timeout.
    Checks themselves have no timeout (AUD-015);
  - a failed call becomes ERROR results without calling that case's checks;
  - a crashing check becomes an isolated ERROR;
  - writes a manifest with the core, plugin, connector and check versions, the config
    checksums, the dataset checksum and the seed. **The manifest has no build
    revision** (AUD-008).
- **Aggregation** (`aggregation.py`):
  - N/A is excluded from every numerator and denominator;
  - ERROR is excluded from means but counts as a failure in pass rates and error rates;
  - pass rates carry a Wilson interval, and mean scores a seeded percentile bootstrap
    (2,000 resamples);
  - a zero-width interval is suppressed, and the metric is flagged low-confidence;
  - latency is p50/p95 over successful calls only, with no interval.
- **Certification** (`certification.py`):
  - gates hold `min`/`max` bounds, plus a `max_error_rate` that defaults to 0;
  - a gated metric with no applicable results is `INSUFFICIENT_EVIDENCE`, which fails;
  - a gate is borderline when its interval straddles the bound, or when its value sits
    exactly on the bound with no interval;
  - the policy checksum is canonical JSON. **The gate model accepts NaN and ±inf
    bounds** (AUD-007).
- **Hashing** (`hashing.py`):
  - SHA-256 over canonical case content: sorted case keys, input, expected and metadata;
  - it excludes review and origin metadata, row IDs and timestamps (by design;
    AUD-012).

### The RAG plugin (`backend/app/plugins/rag`): the Option A plugin, version 1.0.0

- **Connector** (`HttpRagConnector`):
  - POSTs `/query` with the question and `top_k`, then validates the response against
    `RagResponse`;
  - rejects NaN, ±Infinity and overflowing numbers such as `1e999`;
  - sends a bearer token by reference (`auth_token_env` names an `EVAL_TARGET_*`
    variable), and only under the URL prefix in `<name>_URL`.
  - **`answer` is an unconstrained string**, so blank non-refusals pass (AUD-003).
- **Four case checks.** The defaults: k = 5, case minima precision 0.2, recall 1.0,
  MRR 0.5.
  - **`context_precision_at_k`:** the share of returned slots, at most k, whose `doc_id`
    is among the expected documents. The denominator is the number returned, not k
    (AUD-013), and duplicates count (AUD-004).
  - **`context_recall`:** unique expected documents among the top k, divided by the
    expected documents.
  - **`mrr`:** 1 / the rank of the first slot with a matching document.
  - **`refusal_correctness`:** pass when the refusal flag is the opposite of
    `answerable`. An explicit `refused` is authoritative; otherwise a phrase fallback
    applies. It pools answerable and unanswerable cases (AUD-010).
  - **On unanswerable cases**, the three retrieval checks are N/A with a reason.
  - **Relevance is by document label only;** the passage text is ignored (AUD-005).

### The classifier plugin (`backend/app/plugins/classifier`), version 1.0.0

- **Commit `aa71020` changes nothing under `backend/app/core`.**
- **Connector:** `http-prediction` POSTs `{"features"}` and expects a `score` in [0, 1].
- **Checks:**
  - `accuracy` per case (a pass rate, so Wilson);
  - `auc` per run (Mann–Whitney with ties counted as half, and a stratified seeded
    bootstrap);
  - `selection_rate_ratio` per run (N/A when no `sensitive_attribute` is declared).
- **Configs** are per-check Pydantic models with `extra="forbid"`.
- **A failed call makes the run checks ERROR.**
- **Not deployed.** There is no target and no policy; the plugin is tested in process
  (56 tests).

### The rest of the system

- **Runs** (`services/runs.py`, ADR 0009):
  - lifecycle `QUEUED → RUNNING → COMPLETED | FAILED`, and `INTERRUPTED` for a run left
    unfinished at startup;
  - compare-and-set status updates;
  - all results are stored in one transaction;
  - frozen copies of the application config and the policy are kept on the run;
  - a warm-up GET with retries on 5xx for up to 120 s. **It stores the final status,
    error, duration and attempt count, not every attempt** (AUD-021).
- **API:** reads are open; writes need `Authorization: Bearer <EVAL_API_KEY>`.
  - The review body is `{reviewer, decision, note}`, addressed by case ID, with **no
    content revision** (AUD-001).
  - `GET /runs/{id}/report` lists each FAIL and ERROR result with its
    `observation_url`. The URL is null for run-level results (AUD-020).
- **Dashboard** (`frontend/`):
  - the runs list and the report;
  - case evidence, with a RAG-specific view and a raw JSON fallback;
  - dataset review, with no "approve all";
  - the operator key is kept in `sessionStorage` and sent only on writes.
- **CLI** (`ai-eval run|result`):
  - wakes the target from the client side;
  - polls the run;
  - exits 0 for certified, 1 for not certified, interrupted or failed, and 2 for no
    verdict.
- **Demo bot** (`applications/rag_demo`):
  - BM25 retrieval (k1 1.5, b 0.75) over 120-word chunks with a 30-word overlap: 254
    chunks with IDs `doc_id#ordinal`;
  - the LLM decides `answerable` (`RAG_MIN_COVERAGE=0` in LLM mode);
  - strict JSON output `{answerable, answer, cited_chunk_ids}`;
  - a generation failure is a 502, never a refusal;
  - `/query` needs a bearer token; `/health` is open;
  - the extractive generator remains as a no-LLM baseline.

## 4. Design decisions and their rationale

| ADR | Decision | Why | Audit's view; keep or revisit |
|---|---|---|---|
| 0001 | Modular monolith, in-process background task, no queue | Fits 72 hours and one free instance. The orchestrator takes a `RunSpec` and returns a `RunResult`, so it could move to a worker later. | **Keep.** Restart discards in-flight runs, and there are no leases. |
| 0002 | Four verdicts. ERROR is excluded from means but fails everywhere else. `INSUFFICIENT_EVIDENCE` fails. | Zero-filling N/A or ERROR fabricates scores. | **Keep.** Verified by the intermittent-failure scenario. |
| 0003 | A small harness: an independent reviewer, a test engineer, three skills, three path rules, two hooks | Only what adds a capability the main session lacks. | **Keep.** The hooks are advisory and cover exact paths; one protected path is wrong (AUD-027). |
| 0004 | Option A in full, plus a minimal classifier | One complete option beats three shallow ones. A classifier exercises run-level metrics. | **Keep, and record the assumption.** It is unconfirmed by the reviewers (AUD-026). Never claim it delivers Option C. |
| 0005 | Every case starts UNREVIEWED. REJECTED blocks publishing. A content edit clears the review. Forks keep approvals. The reviewer name is self-declared. | One rule is easy to test, and the shared key is disclosed. | **Keep the rules.** Add version-bound approval and a serialized publish (AUD-001/002). The identity model stays a disclosed limitation (AUD-011). |
| 0006 | The Clef CC0 corpus. **Relevance per document**, not per chunk. Precision divides by the number of chunks returned. | Real, coherent policy text, and labels that survive re-chunking. | **Keep document labels for maintenance, but rename or qualify the metrics** (AUD-005/013). Decide on duplicates (AUD-004). Passage labels are needed only to claim evidence sufficiency. |
| 0007 | Pinned GPT-4o-mini via OpenRouter, provider pinned, the LLM decides refusal, a failure is a 502 and so an ERROR | Pinnability, and honest failures. | **Keep.** Fresh calls vary: 7/45 answers were reworded across runs. |
| 0008 | Render free plan plus Neon. Token bound to its URL. Client-side wake-up. No SQLite on Render. | Free; Neon does not expire. | **Keep.** The "unfinished cases become ERROR" passage is stale: interrupted runs keep no results (AUD-021). |
| 0009 | Separate tables. YAML policies frozen onto each run. Compare-and-set lifecycle. Operator key on writes, open reads, secret-like config keys refused. | Evidence separation (invariant 4), reproducible decisions. | **Keep.** Open reads assume public-safe target data (AUD-023). |
| 0010 | `rag-release` v1: P ≥ .40, R ≥ .90, MRR ≥ .85, refusal ≥ .95, p95 ≤ 5,000 ms, zero errors | Placed below the measured interval lower bounds; the latency limit is the owner's judgement. | **Keep the thresholds** (the owner's decision). The claim that "a real regression fails" must be scoped: see the stress matrix in section 9. |

**Invariants** (`AGENTS.md`, 14 of them) remain the design contract. The ones the audit
shows are not fully enforced:
- **6, immutable and content-addressed:** broken by the PostgreSQL race (AUD-002).
- **7, reviewed before publishing:** broken by the stale approval and the race
  (AUD-001/002).
- **8, evidence points at the observation:** a plugin can mutate the observation
  (AUD-006).
- **14, honest reproducibility claims:** there are no build revisions (AUD-008).

## 5. Requirements, reconciled with the audit

**Status key:**
- **Met:** verified by the project and the audit.
- **Qualified:** met with a stated limit.
- **Defect:** a reproduced failure of a stated requirement.
- **Partial:** only part of it is built.
- **Out of scope:** not built, by an ADR decision.
- **Owner / External:** needs a person outside the codebase.

| Req | Status | Evidence and qualifications |
|---|---|---|
| R-01 deployed, certifies with evidence | **Qualified** | Live and working (section 6). "Certified" covers only document-label retrieval, pooled refusal, p95 and errors (AUD-003/005/009). |
| R-02 pluggable, no core change | **Met** | Classifier `aa71020`; the audit's separate invoice-extraction plugin. The run-level UI link is missing (AUD-020). |
| R-03 locked, checksummed, versioned | **Defect** | The PostgreSQL publish race (AUD-002) and plugin mutation after hashing (AUD-006). Sequential paths and the ORM guard work. |
| R-04 only reviewed cases | **Defect** | Stale approval (AUD-001); the race publishes an UNREVIEWED case (AUD-002). |
| R-05 run and store every result | **Qualified** | All or nothing per run; interrupted runs keep nothing (documented). Stored observations are mutable by checks (AUD-006). |
| R-06 verdict, reason, evidence | **Qualified** | Met for RAG. Blank answers pass validation (AUD-003); run-level evidence has no URL (AUD-020). |
| R-07 N/A, never 0 | **Met** | |
| R-08 crash = error = fail | **Qualified** | A connector crash or timeout and a check exception are handled. A check that hangs is unbounded (AUD-015). |
| R-09 p50/p95 | **Qualified** | Successful warm calls only; needs labelling (AUD-018). |
| R-10 thresholds in config | **Defect (minor)** | Non-finite bounds load, then crash certification (AUD-007). |
| R-11 exit code | **Met** | Both outcomes verified locally and live. |
| R-12 two clicks | **Qualified** | Met at case level. There is no run-level link (AUD-020), and no live browser walkthrough has been verified (AUD-024). |
| R-13 clean split | **Met** | Static import boundary only; no behavioural sandbox (AUD-006/027). |
| R-14 N/A is not zero | **Met** | |
| R-15 reproducibility | **Qualified** | Replay of fixed observations is deterministic. There are no build revisions (AUD-008), chunk IDs are ordinal (AUD-014), checks can mutate evidence (AUD-006), and fresh LLM calls vary. |
| R-16 uncertainty | **Qualified** | Wilson and bootstrap are verified. Pooled refusal hides 9/11 (AUD-010). Gates use point values (AUD-016). |
| R-17 LLM for A | **Met** | |
| R-18 code scoring, pinned judge | **Met** | There is no judge. |
| R-A1 bot over the provided docs | **Qualified** | Substitute CC0 corpus (AUD-019). |
| R-A2 precision@k, recall, MRR | **Qualified** | A document-label proxy, duplicates counted, variable denominator (AUD-004/005/013). |
| R-A3 refusal | **Qualified** | Pooled (AUD-010); blank non-refusals pass (AUD-003). |
| R-A4 ≥30 questions, ≥8 unanswerable | **Met** | 45 questions, 11 unanswerable (3 near-miss), 1 multi-document. |
| R-A5 failure explanations | **Met** | At document level: q23 names the missing vacation document. |
| R-B1–R-B5 | **Out of scope** | ADR 0004. Under the "all three" reading this is a mandatory gap (AUD-026). |
| R-C1–R-C5 | **Partial** (extensibility demo) | Has accuracy (Wilson, not the specified bootstrap), AUC with a bootstrap, and selection-rate ratio. Missing: two trained classifiers on a public dataset, a prediction service, F1, calibration, equal-opportunity gap and PSI. |
| D-1 prototype | **Qualified** | As R-01. |
| D-2 technical doc | **Qualified** | `docs/TECHNICAL.md` covers every item. Stale wording elsewhere (AUD-021); the scope of "certified" needs stating (AUD-009). |
| D-3 diagram | **Met** | `docs/ARCHITECTURE_DIAGRAM.md`: two Mermaid diagrams, parsed with Mermaid 11.4.1. |
| D-4 AI log | **Owner** | Topics, nine prompts and more than two mistakes are present. The "Human review" lines are placeholders and the `P-n` template remains (AUD-022). |
| D-5 reflection | **Owner** | Three candidate concepts in §1; §§2–3 need the owner's wording (AUD-022). |
| D-6 live demo | **External** | Not yet held (AUD-024). |
| S-1 README and repo access | **Qualified** | The README has every section. Reviewer access is unverified (AUD-024). There is no current-policy not-certified example (AUD-017, optional). |

### Acceptance criteria (`docs/ACCEPTANCE_CRITERIA.md`, rows 1–42)

**Rows whose "Verified" status the audit contradicts or narrows:**

| Row | What it claims | What the audit adds |
|---|---|---|
| 1 | Publishing with unreviewed cases is refused | True sequentially. A stale approval or a concurrent edit gets round it (AUD-001/002). |
| 2 | Published versions are immutable | Yes through the service and ORM. A PostgreSQL interleaving produced a PUBLISHED version holding an UNREVIEWED row and a mismatched checksum (AUD-002). |
| 4 | Checksum mismatch is refused | Still true, and it protects target calls from the AUD-002 state. A metadata-only database edit is not detected (AUD-012). |
| 5, 7 | Stored observations; check isolation | Exceptions are isolated. Mutation and hangs are not (AUD-006/015). |
| 14, 22 | Same inputs give the same results | Replay yes. Fresh runs and build identity no (AUD-008). |
| 16 | Two clicks | Case level only (AUD-020); the live browser path is unverified (AUD-024). |
| 21 | Human review recorded | The latest approvals and notes exist. The review itself is attested, not witnessed (AUD-011). |
| 32 | Policies validated at load | NaN and ±inf bounds pass the load (AUD-007). |
| 37 | PostgreSQL behaviour | The 9 tests pass but do not cover the publish race (AUD-002). |
| 38 | Dashboard review | The stale-view approval is accepted (AUD-001). |
| 40 | The release policy "fails a run just past any threshold" | True for the gates it measures. Blank, wrong or unsupported answers, wrong passages and repeats still certify (AUD-003/004/005/009). |
| 41 | Written deliverables | D-4 and D-5 are incomplete (AUD-022). |

Rows 3, 6, 8–13, 15, 17–20, 23–31, 33–36, 39 and 42 are unaffected by the audit.

## 6. Deployment and database

**No secret values appear here. Read them only through the keychain (section 13).**

| Component | Where | Config source | Notes |
|---|---|---|---|
| Demo RAG bot `clef-rag-bot` | Render free web service, Oregon, Python 3.11 (`.python-version`) | `render.yaml`; build `pip install ./applications/rag_demo` | <https://clef-rag-bot.onrender.com>. `/health` is open; `/query` needs a bearer token. `OPENROUTER_API_KEY` is `sync: false`, entered by the owner; `RAG_API_TOKEN` is `generateValue: true`. |
| Evaluation API `ai-eval-api` | Render free web service, Oregon | `render.yaml`; start: `alembic upgrade head && uvicorn ...` | <https://ai-eval-api-y9jf.onrender.com>, with docs at `/docs`. The plain name belonged to another Render user (AI_LOG W-12). `EVAL_API_KEY` is generated. `EVAL_TARGET_RAG_BOT_TOKEN` comes from the bot (`fromService`). `EVAL_TARGET_RAG_BOT_TOKEN_URL` is `https://clef-rag-bot.onrender.com/`. `DATABASE_URL` is set by the owner. It refuses to start on Render without `DATABASE_URL`. |
| Dashboard `ai-eval-dashboard` | Render static site (CDN; no plan or region) | `render.yaml`; `npm ci && npm run build`, Node 20 | <https://ai-eval-dashboard.onrender.com>. Calls the deployed API by default (`frontend/src/config.ts`). |
| Database | Neon free PostgreSQL | Owner's account | The project record says PostgreSQL 18.7 in AWS us-west-2, with the direct (unpooled) connection string. The audit could not attest this (AUD-025). |

**Behaviour to expect:**
- **Deploys follow `main`.** Render auto-deploys on push, with build filters.
- **Sleep.** Free services sleep after 15 minutes idle and take about a minute to wake.
- **Waking must come from outside Render.** A request from inside Render did not wake
  the bot (AI_LOG W-16), so the CLI and the dashboard wake the target first.
- **One 502 fails a release** under the zero-error gate.
- **Migrations:** `backend/migrations/versions/0001_dataset_lifecycle`,
  `0002_runs_and_results`, `0003_warm_up`.
- **One process per database.** There are no leases; an overlapping redeploy interrupts
  in-flight runs.

**Verified today** (read-only GETs, 2026-11-29):
- **API `/health`:** status ok, version `0.1.0` (the API version, not the core version),
  writes "operator key required", plugins `rag` and `classifier`, policies
  `rag-release`, target token set with its allowed URL.
- **Bot `/health`:**
  - 38 documents, 254 chunks, `corpus_sha256 fd8bb1996fb9…b5c7`;
  - BM25 with 120/30 chunks, `min_coverage` 0;
  - the generator pins as in ADR 0007, `prompt_sha256 7c01fd57…500f`;
  - bearer auth on `/query`.
- **Dashboard:** HTTP 200.
- **Not called, and not to be called without the owner's approval:** `/query` (it spends
  the OpenRouter key) and any write endpoint.

**Cost.** About $0.008 per 45-question run, under a key capped at $3. The repo records
spend only up to the 2026-11-28 runs, a few cents. Check the provider dashboard (the
owner's) for the current figure.

## 7. Dataset, corpus, policy and run versions

### Corpus

- **Source:** the Clef handbook at upstream commit
  `a9a576eb7362d76a5435de69b83bdb650bd86e90`, licensed CC0-1.0.
- **Contents:** 38 Markdown docs in six categories: benefits 8, general 3, employment 8,
  hiring 6, onboarding 6, operations 7. The upstream `README.md` index is excluded.
- **Verification:** `data/corpus/clef-handbook/manifest.json` records each file's
  SHA-256, and the bot refuses to start if any file differs. The aggregate digest in
  `/health` is the value the manifest declares, not one the bot computes (AUD-014).
- **Audit check:** all 38 files and the licence are byte-identical to the upstream
  source.

### Dataset

- **Dataset** `rag-policy-v1`, ID `50b8b539167c44d9a605cb64c6510239`.
- **Version 1**, ID `57c56e5f35f446ed9bcf60e120dd7d5b`: **PUBLISHED**
  2026-11-28T10:45:06Z by the owner.
- **Checksum** `sha256:21cd360ef3b076d45c5124fc945fcd975d7f6a01b22da5582abbb9b9c78e0a61`.
  It equals the hash of the repo's `data/testsets/rag-policy-v1.jsonl`.
- **Counts:** 45 cases; 34 answerable and 11 unanswerable (3 of those near-miss); **1
  multi-document case** (q23). `docs/TASKS.md` wrongly says 3 multi-document cases.
- **Review:** 39 approved as written and 6 corrected, then approved (q09, q19, q20, q24,
  q25, q27; AI_LOG W-14). See `git diff 3bc5395 6f392c7 -- data/testsets/rag-policy-v1.jsonl`.
- **Stale live description.** The dataset's description still reads "awaiting human
  review" (handoff observation; not an audit finding).

### Policies

| Policy | File | Checksum | Gates | Served? |
|---|---|---|---|---|
| `rag-release` v1 | `configs/policies/rag-release.yaml` | `sha256:ebd7156cffa1dccc05f6fb62e5d4e1339de3f4c7c2cc48c7ae35d9fd73785d1f` | P ≥ .40, R ≥ .90, MRR ≥ .85, refusal ≥ .95, p95 ≤ 5,000 ms, `max_error_rate` 0 | Yes, the only one |
| `rag-illustrative` v0 | `configs/policies/superseded/rag-illustrative.yaml` | `sha256:770e4868662682c29658dc5e7d1296f87dafa3b2c71cf5d4a7c70b3633c5d6bf` | P ≥ .30, R ≥ .80, MRR ≥ .70, refusal ≥ .85, p95 ≤ 2,000 ms, 0 errors | No. Still used by `scripts/run_rag_eval.py`. |

Both checksums are pinned in `backend/tests/integration/test_policies.py`.

### Code versions

- core `0.2.0` (0.1.0 before commit `d5bd828`);
- API `0.1.0`;
- `rag` plugin, connector and checks `1.0.0`;
- `classifier` `1.0.0`.

Each fixed defect that changes results must bump the relevant version (invariant 14, and
the manifest's purpose).

### Deployed runs

All six use dataset v1 (the checksum above), seed 7 and a 30 s timeout. Read live
2026-11-29.

| Run ID | Created (UTC) | Policy | Core | Decision | What it shows |
|---|---|---|---|---|---|
| `494a64248c5b43db9866cc42e75431c1` | 11-28 22:32 | rag-release v1 | 0.2.0 | **CERTIFIED**, exit 0 | P .5235, R .9853, MRR .9706; refusal 45/45, Wilson [.921, 1], **borderline**; p50/p95 2,024/2,732 ms. **The README's certified example.** |
| `dc34a04b41244332a42cdb8f71e2ccc6` | 11-28 16:24 | rag-release v1 | 0.1.0 | CERTIFIED, exit 0 | Same scores. Refusal bootstrap [1, 1], not borderline (before W-7). p95 3,336 ms. |
| `60a10216385b4decafd04385e509437d` | 11-28 13:11 | rag-illustrative v0 | 0.1.0 | NOT CERTIFIED, exit 1 | p95 3,628 > 2,000. Its metrics are a policy-test fixture. |
| `7e982dac1eb74039a5c86a74e773b7bf` | 11-28 13:07 | rag-illustrative v0 | 0.1.0 | NOT CERTIFIED, exit 1 | All 180 checks ERROR: 502s from the sleeping bot (W-16). |
| `667702c8faaf4db086d2b493b79526cd` | 11-28 10:46 | rag-illustrative v0 | 0.1.0 | NOT CERTIFIED, exit 1 | p95 3,143 > 2,000. **The README's not-certified example** (a different policy and core: AUD-017). |
| `689d8c89128a4730bdc53fa8e8d68371` | 11-28 10:45 | rag-illustrative v0 | 0.1.0 | NOT CERTIFIED, exit 1 | All 180 checks ERROR (W-15). |

**The audit's independent replay.** For both README examples, it recomputed:
- all 360 verdicts and scores;
- the means, intervals and gates;
- the decisions.

Each run had 146 PASS, 1 FAIL (q23 recall) and 33 N/A. All 90 served-model records name
`openai/gpt-4o-mini-2024-07-18` served by OpenAI.

**q23 is the known failing case.** The answer gave 7 days' notice for vacation, which is
correct only because a week is 7 days. It omits the shared-calendar step and the
separate 7-day team notice for extended remote work. All five retrieved passages came
from Working Remotely.

**Open question from the earlier session** (never answered): should the two README
example runs be exported as JSON files into the repo for review?

## 8. Test infrastructure and the verified baseline

| Suite | Command | Location | Baseline |
|---|---|---|---|
| Backend: unit, integration, API, CLI, plugins, architecture, data | `make test` (first half) | `backend/tests/` | **361 passed, 9 skipped, 1 warning**: re-run today on this checkout. The 9 skips are the PostgreSQL suite. |
| Demo bot | `make test` (second half) | `applications/rag_demo/tests/` | **55 passed, 1 warning**: re-run today. |
| Lint | `make lint` (ruff over backend, applications and scripts) | `ruff.toml` | **All checks passed**: re-run today. |
| Dashboard | `cd frontend && npm test` (Vitest), `npm run build` | `frontend/src/test/` | **16 passed**: re-run today in the identical sibling checkout. Not built today. |
| Import boundary | `pytest backend/tests/architecture` | `test_import_boundaries.py` | 9 tests; included in the 361. |
| PostgreSQL | `TEST_DATABASE_URL=… pytest tests/postgres` (throwaway schema) | `backend/tests/postgres/` | **Not re-run today.** No local PostgreSQL binaries are installed (`initdb` and `pg_ctl` are absent). The audit got 9 passed on local 16.2; the project record has 9/9 on Neon 18.7. |
| Mutation check | `backend/.venv/bin/python scripts/mutation_check.py` | 79 planted mutations in 23 files | **Not re-run today.** It edits source files temporarily, so run it in a disposable copy. The audit got 79/79, including one circular-import collection failure counted as "caught" (AUD-027). CI runs it on every push. |
| CI | `.github/workflows/ci.yml` | Jobs: backend (setup, lint, architecture, test, mutation) and frontend (npm ci, test, build) | **Green** at `a9ea4c7` (run 46197275507), `777076a` and `db2d768`. |
| Audit probes | `.plans/audit/repro/*.py` (see `EVIDENCE.md`) | Offline: SQLite, mock transport | **Re-run today on this commit; all reproduce the defects** (below). |

**How the baseline was run here** (this checkout has no venv):

```bash
V=~/ai-eval-platform/backend/.venv/bin/python
export PYTHONPATH="$PWD/backend:$PWD/applications/rag_demo"
(cd backend && $V -m pytest -q -p no:cacheprovider)
$V .plans/audit/repro/review.py
$V .plans/audit/repro/rag_stress.py --expect-baseline
$V .plans/audit/repro/core.py --probe mutation
```

The other `core.py` probes are `--probe policy` and `--probe timeout`; the remaining
scripts are `provenance.py --expect-baseline` and `chunk_identity.py`. After `make setup`
here, use `backend/.venv/bin/python` instead.

**Probe results today, all matching the audit baseline:**

| Probe | Result |
|---|---|
| `review.py` | A stale review returned **200**, and the edited draft published. |
| `rag_stress.py --expect-baseline` | Passed its assertions: all 14 scenarios match their decisions, failed gates and q01/q23 anchors. |
| `core.py --probe mutation` | `checksum_matches_case: false`, `stored_n: 2`; the downstream check got PASS with the mutator and FAIL without it. |
| `core.py --probe policy` | `.nan`, `.inf` and `-.inf` each gave `late-value-error`. |
| `core.py --probe timeout` | `outer-timeout`: the check outlived the connector limit. |
| `provenance.py --expect-baseline` | No revision in the evaluator health, the target health or the manifest. |
| `chunk_identity.py` | 254 chunks. 242 IDs carry different text after re-chunking at 60/10, and `vacation-and-sick-leave#0` is reused for other text. |
| `postgres_publication.py` | **Not run:** it needs a local `initdb` and `pg_ctl`. |

**When a fix lands:**
- run the matching probe with `--expect fixed` where it supports that (`review.py`,
  `postgres_publication.py`, `core.py`);
- turn the probe into a permanent regression test under `backend/tests/`;
- keep the unrelated baseline scenarios unchanged.

**Previous review coverage:**
- **Phase 3:** the independent reviewer found B1 and S1–S9, all fixed (ADR 0009 §6).
- **Core 0.2.0 and the classifier:** ten should-fix items, all fixed (AI_LOG W-18).
- **Phases 1–2:** the core and the dataset lifecycle were **never independently
  reviewed** (`docs/TASKS.md`). AUD-001, AUD-002 and AUD-006 sit in exactly that code.

## 9. Audit findings

All 27 are open at `a9ea4c7`. Full text, sources and acceptance criteria are in
`.plans/audit/FINDINGS.md`.

**Columns:** Sev is High (H), Medium (M) or Low (L). Class is one of:
- **Defect:** a mandatory defect;
- **Metric:** a metric limitation;
- **Opt:** an optional enhancement;
- **Ext:** an external blocker.

| ID | Sev · Class | Req | Finding | Acceptance in brief | Probe |
|---|---|---|---|---|---|
| AUD-001 | H · Defect | R-04 | **A stale approval applies to edited content.** The review is addressed only by row ID; an approval sent from an old view stamps APPROVED on content the reviewer never saw, and it publishes. | The review carries a content revision or digest, compared atomically. A stale one gets 409 or 412, the case stays UNREVIEWED, and publishing is refused. A fresh review succeeds. Covers rejection, a missing precondition, a concurrent edit, and a dashboard reload path. | `review.py` |
| AUD-002 | H · Defect | R-03, R-04, R-15 | **PostgreSQL publishes a stale draft.** The publisher hashes its cached rows while another transaction commits an edit; the result is a PUBLISHED version with an UNREVIEWED row and a mismatched checksum. | Publish serializes with edit, add, delete and review. Edit-first leaves a draft; publish-first freezes the approved bytes and refuses the edit. A fresh reader never sees an invalid published state. Test both orders on PostgreSQL. | `postgres_publication.py` |
| AUD-003 | H · Defect | R-06, R-08, R-A3 | **Blank non-refusals certify.** An empty or whitespace `answer` with `refused: false` scores 1.0 on everything. | Validation rejects them, so the result is ERROR with evidence and `rag-release` refuses to certify. A valid refusal and a non-empty answer keep their current paths. | `rag_stress.py --scenario blank_answers_good_retrieval` |
| AUD-004 | H · Metric | R-A2, R-A5 | **Repeated chunks get full slot precision.** Five copies of one relevant chunk certify. | Define the duplicate policy (reject at validation, or dedupe at scoring). Four extra repeats earn no credit. Test repeats before the cutoff, after the first hit, and conflicting text under one ID. Keep the raw rank evidence. | `repeat_one_relevant_chunk` |
| AUD-005 | H · Metric (conditional R-A2 shortfall) | R-01, R-A2, R-A5 | **The right documents can supply the wrong passages.** q01's payroll passage and q23's wrong passages each score 1.0. | Publish the unit of relevance. Either name the metrics as document-label proxies throughout, or add adjudicated passage labels for a reviewed subset with separate scores. Keep old results interpretable. | `irrelevant_chunks_from_relevant_docs`, `correct_answer_unsupported_same_doc`, `correct_answer_unsupported_wrong_doc` |
| AUD-006 | H · Defect | R-03, R-05, R-06, R-15 | **Plugins can mutate hashed cases and stored observations.** Shallow freezing lets a check change nested data that later checks and persistence consume. | Mutation by a case or run check cannot change the canonical observation, other checks' inputs, the case digest or the persisted evidence. Pass deep copies or deeply frozen data, or report ERROR. A sentinel check gives the same verdict with or without the mutator. | `core.py --probe mutation` |
| AUD-007 | M · Defect | R-10 | **Non-finite gate bounds fail late.** NaN and ±inf pass validation, then certification raises during checksumming. | Model validation and file loading reject them and name the file and gate. A valid policy keeps its hash. | `core.py --probe policy` |
| AUD-008 | M · Opt | R-15, R-01, D-1 | **Deployment revisions are missing.** No build ID is in either health endpoint or the manifest. | Capture the evaluator and target build identity (for example Render's `RENDER_GIT_COMMIT`) in the run. Old manifests still load and report "unknown". Never guess. | `provenance.py` |
| AUD-009 | M · Metric | R-01, R-A2, R-A3 | **Answers are never scored for meaning or grounding.** Wrong non-empty answers certify, and q23 is partly wrong. | State the scope of CERTIFIED in the report and the README. An answer gate is added only if approved. | `incorrect_answers_good_retrieval` |
| AUD-010 | M · Metric | R-A3, R-16 | **Pooled refusal hides unanswerable misses.** 43/45 passes while unanswerable cases score 9/11. | Label the metric as pooled and disclose both denominators. Any split metric or new gate comes with a new policy version. | `two_unanswerables_answered` |
| AUD-011 | L · Opt | R-04, D-4 | **Shared identity, latest-state review.** The reviewer name is self-declared and only the latest decision is kept. | Explain the trust model. Authenticated identity or a ledger only if stronger assurance is asked for. | n/a |
| AUD-012 | L · Opt | R-03–R-05 | **The hash and ORM guard assume a trusted database writer.** A metadata-only SQL edit is not detected. | Document the boundary, and keep hash semantics stable. | baseline only |
| AUD-013 | M · Metric | R-A2 | **Precision uses a variable denominator.** One returned relevant chunk scores 1.0; the same hit plus four noise chunks scores 0.2. | Document and test returns of 0, 1 and at least k. Version any change of denominator. | `rank_k` vs `functioning_oracle` |
| AUD-014 | M · Metric | R-15, R-A2 | **Ordinal chunk IDs; the aggregate digest is unverified.** Re-chunking reuses IDs for different text, and `/health` echoes the manifest's declared digest. | Scope chunk IDs to the content and the chunker build. Compute the aggregate digest at startup if it is claimed as verified. | `chunk_identity.py` |
| AUD-015 | M · Opt | R-05, R-08 | **Checks ignore the connector timeout.** A waiting check holds the run open. | A bounded check budget that produces ERROR, or a documented trusted-check assumption. | `core.py --probe timeout` |
| AUD-016 | L · Metric | R-15, R-16 | **Statistical and fresh-run guarantees are limited:** a curated, tuned, single-corpus set; point gates. | Document units, eligibility, replay versus fresh runs, and the fact that the set was also used for tuning. | n/a |
| AUD-017 | L · Opt | S-1, R-10, D-6 | **The pass and fail examples come from different policy and core eras.** | Keep the historical labels. Optionally show a same-policy pass and fail (a local fixture, or a new live run with authorization). | `functioning_oracle` vs `always_answering` |
| AUD-018 | M · Opt | R-05, R-09, R-10 | **Warm latency excludes startup and interruptions.** | Label p95 as warm successful-call latency. Cover a failed warm-up, an interruption and a warm run in tests. | `intermittent_failures`, `malformed` |
| AUD-019 | M · Ext | R-A1, D-2 | **The supplied corpus's availability and approval are unverified.** | Record the reviewers' clarification if it is obtained. Otherwise keep the documented assumption and the provenance. | n/a |
| AUD-020 | L · Opt | R-02, R-06, R-12 | **Run-level evidence has no clickable link.** `observation_url` is null, and the dashboard shows "whole run". | A failing run check links to its evidence within two clicks, with no plugin-specific code in the core. | classifier integration test |
| AUD-021 | L · Defect (docs) | D-2, R-04, R-05, R-09 | **The docs diverge from the code:** 3 multi-document cases (there is 1); warm-up "stores every attempt" (it stores a summary); ADR 0008 "unfinished cases become ERROR" (an interrupted run keeps no results). | Correct the current wording, and keep the historical rationale labelled as such. | grep |
| AUD-022 | M · Defect (submission) | D-4, D-5 | **The AI log and reflection await the owner:** "Human review" placeholders (P-1–P-7, P-9, P-10, P-12), the `P-n` template, and three D-5 candidate concepts. | **The owner's own words only.** One concept, no template left. Never write these on the owner's behalf. | n/a |
| AUD-023 | M · Opt | R-01, R-05, R-06 | **Open reads assume safe target data and error text.** Raw response extras and some exception text are public. | Document the public-data constraint, and design access control only if private targets come into scope. | n/a |
| AUD-024 | L · Ext | R-12, S-1, D-6 | **The live browser walkthrough and reviewer access are unverified.** | Record a successful reviewer access check and a two-click walkthrough. Mark D-6 done only after it happens. | n/a |
| AUD-025 | L · Ext | R-01, R-15, D-1 | **Historical deployment claims cannot be fully attested:** the Neon version and region, the plan, and historical builds. | Keep configured, observed and claimed facts distinct, each with a timestamp. | n/a |
| AUD-026 | M · Ext | D-1, D-2, R-B*, R-C* | **The scope wording conflicts:** "all 3 in depth" versus "core plus one". | Keep the assumption explicit, ask the recruiter if possible, and never claim Option C. | n/a |
| AUD-027 | L · Opt | R-02, R-13, D-4 | **The harness's assurance has limits.** `protect-files.sh` guards `data/datasets/published/`, which does not exist; the reviewed set is `data/testsets/rag-policy-v1.jsonl`. The architecture tests are static, and the mutation count includes a collection failure. | Fix the hook path. Report collection failures separately in the mutation output. Add behavioural regressions for AUD-001 to AUD-007. | inspect |

### The stress matrix

These are the audit's 14 controlled targets under unchanged `rag-release` v1, re-run
today with identical outcomes. "Should" is what a release reviewer would want.

| Scenario | P / R / MRR / refusal | Decision | Should |
|---|---|---|---|
| functioning_oracle | 1 / 1 / 1 / 1 | Certified | Certify |
| always_refusing | 1 / 1 / 1 / .244 | Not certified (refusal) | Reject |
| always_answering | 1 / 1 / 1 / .756 | Not certified (refusal) | Reject |
| irrelevant_documents | 0 / 0 / 0 / 1 | Not certified (P, R, MRR) | Reject |
| **irrelevant_chunks_from_relevant_docs** | 1 / 1 / 1 / 1 | **Certified** | Reject (AUD-005) |
| **repeat_one_relevant_chunk** | 1 / .985 / 1 / 1 | **Certified** | Reject (AUD-004) |
| **correct_answer_unsupported_same_doc** | 1 / 1 / 1 / 1 | **Certified** | Reject (AUD-005/009) |
| correct_answer_unsupported_wrong_doc | 0 / 0 / 0 / 1 | Not certified | Reject |
| **incorrect_answers_good_retrieval** | 1 / 1 / 1 / 1 | **Certified** | Reject (AUD-009, a declared cut) |
| **blank_answers_good_retrieval** | 1 / 1 / 1 / 1 | **Certified** | Reject (AUD-003, a defect) |
| two_unanswerables_answered | 1 / 1 / 1 / .956 | Certified | Certify under v1 (AUD-010, a policy choice) |
| malformed | — / — / — / 0 | Not certified (all gates; 180 ERROR) | Reject |
| intermittent_failures | 1 / 1 / 1 / .933 | Not certified (12 ERROR) | Reject |
| rank_k | .20 / .985 / .20 / 1 | Not certified (P, MRR) | Reject |

## 10. Deliberate scope decisions versus genuine defects

**Genuine defects.** These violate a stated requirement or invariant and must be fixed
before submission:
- **AUD-001:** a stale approval publishes unseen content (R-04, invariant 7).
- **AUD-002:** the PostgreSQL publish race yields an invalid published version (R-03,
  R-04; invariants 6 and 7).
- **AUD-003:** an empty non-refusal is accepted as an answer. This is shape validation,
  distinct from semantic scoring.
- **AUD-006:** plugin checks can mutate hashed and stored evidence (invariants 4, 6
  and 8).
- **AUD-007:** non-finite thresholds pass config validation.
- **AUD-021:** the docs contradict the code (submission evidence).
- **AUD-022:** unfinished owner deliverables. The owner must complete these;
  submission completeness depends on them.
- **AUD-027 (hook path only):** the protection hook names a path that does not exist.

**Deliberate decisions.** These are disclosed choices that are still valid. Keep them,
but scope the claims:
- **Document-level relevance labels** (ADR 0006). They survive re-chunking. They need
  accurate names and caveats (AUD-005), and passage labels only if evidence sufficiency
  is claimed.
- **Precision dividing by the number returned** (ADR 0006 §3). It is a stated design;
  document the short-list behaviour (AUD-013).
- **No answer-text scoring and no LLM judge** (`docs/TECHNICAL.md` §7, REFLECTION §2).
  "Certified" must say what it covers (AUD-009).
- **Pooled refusal under a 0.95 gate.** It was accepted in ADR 0010, with the risk of 2
  of 11 disclosed. Splitting it is the owner's policy call (AUD-010).
- **The shared operator key and a self-declared reviewer name** (ADR 0005 and 0009);
  latest-state review (AUD-011).
- **A trusted database writer** (AUD-012).
- **A single process with no leases; interrupted runs keep nothing** (ADR 0001 and 0009;
  AUD-018).
- **Open reads** (ADR 0009 §4), for public-safe data only (AUD-023).
- **Warm-only latency;** zero tolerated errors (ADR 0010).
- **Ordinal chunk IDs within one chunker build** (AUD-014). It is valid for document
  labels and only becomes a problem if passage labels are added.
- **Scope:** Option A plus a classifier demo, and the CC0 corpus (ADR 0004 and 0006;
  AUD-019/026).

**Enhancements.** These are optional, not needed for the stated requirements:
- AUD-008, provenance (recommended; cheap and local);
- AUD-015, a check timeout;
- AUD-017, a same-policy fail demo;
- AUD-020, a run-level evidence link;
- AUD-011 and AUD-012 hardening;
- AUD-014 chunk identity;
- leases;
- splitting the refusal metric;
- a grounding check.

**External items.** The codebase cannot close these:
- AUD-019, approval of the substitute corpus;
- AUD-024, reviewer access, the browser walkthrough and the demo;
- AUD-025, attestation of the deployment's history;
- AUD-026, confirmation of the scope reading.

## 11. Completed versus outstanding work

### Completed, and still valid after the audit

- **The harness:** `AGENTS.md`, `CLAUDE.md`, rules, agents, skills, hooks and CI.
- **The core:** contracts, registry, orchestrator, aggregation (Wilson and bootstrap,
  core 0.2.0) and certification.
- **The dataset lifecycle:** drafts, review, publish, forks, the ORM guard, migrations
  and the drift test. **AUD-001 and AUD-002 are holes in it.**
- **Stored runs, background execution, the API, warm-up, restart recovery, token
  binding and secret refusal.**
- **The RAG plugin, the demo bot with a pinned LLM, the corpus and the 45 reviewed and
  published questions.**
- **The dashboard and the CLI.**
- **Deployment** of the bot, API, dashboard and Neon.
- **The owner's release policy, and the certified run** `494a6424`.
- **The classifier plugin** (`aa71020`).
- **Written deliverables:** README, TECHNICAL, the diagram, the AI log (except the
  owner's lines) and the reflection draft.

### Outstanding: must fix before submission

- [ ] **AUD-001 and AUD-002:** a single dataset concurrency protocol, with PostgreSQL
      tests and a dashboard stale-view path.
- [ ] **AUD-003:** reject empty or whitespace non-refusals. Bump the RAG
      connector/plugin version.
- [ ] **AUD-006:** isolate check inputs and persisted evidence. Core change, so run the
      independent reviewer and bump `CORE_VERSION`.
- [ ] **AUD-007:** reject non-finite gate bounds at load. Core change, so the same
      review applies.
- [ ] **AUD-004, AUD-005 and AUD-013:** at minimum, accurate metric names, reasons and
      docs. Also a duplicate-chunk policy (owner decision, section 15).
- [ ] **AUD-009 and AUD-010:** state the scope of "CERTIFIED", and disclose pooled
      refusal with its 34/34 and 11/11 subgroups in the report and README.
- [ ] **AUD-021:** fix `docs/TASKS.md` (1 multi-document case),
      `docs/ARCHITECTURE.md` (the warm-up summary) and ADR 0008 (interruption keeps no
      results).
- [ ] **AUD-027:** fix the `protect-files.sh` path. Report collection failures
      separately in `scripts/mutation_check.py`.
- [ ] **Owner, AUD-022:** one D-5 concept, the §§2–3 wording, the AI_LOG "Human review"
      lines, and removing `P-n`. Also refresh REFLECTION §2's "63 planted bugs": the
      mutation check now has 79 (handoff observation).
- [ ] **Docs and log after each fix:** `docs/ACCEPTANCE_CRITERIA.md` statuses (section
      5), `docs/TASKS.md`, `docs/ARCHITECTURE.md`, and `AI_LOG.md` entries for the
      audit-found mistakes. Only real ones: the audit caught defects that the earlier AI
      reviews and the green suite missed.

### Outstanding: should do

- [ ] **AUD-008:** capture the evaluator and bot build revisions (local first; verifying
      the deployment needs authorization).
- [ ] **AUD-018:** label p95 as warm successful-call latency in the report and docs.
- [ ] **Update the dataset description** that still reads "awaiting human review". This
      is a live write, so it needs the owner's approval.
- [ ] **After any code fix, redeploy and re-run** a fresh certified run, and optionally
      a same-policy not-certified demo (AUD-017). Both need authorization: a push to
      `main` deploys, and each run costs about $0.008.

### Outstanding: owner or external

- [ ] **D-6:** the live demo.
- [ ] **Reviewer repo access** and a browser walkthrough (AUD-024).
- [ ] **Recruiter clarification** on scope and corpus (AUD-019/026).

### Optional, deferred unless approved

- AUD-011, AUD-012, AUD-014, AUD-015, AUD-020 and AUD-023;
- leases;
- the split refusal metric with `rag-release` v2;
- a grounding check;
- passage labels;
- the rest of Options B and C.

## 12. Dependencies and a recommended order

```
Workstream 1  dataset integrity (services/datasets.py, api/datasets.py, VersionPage.tsx, guards.py)
  AUD-001 ─┬─ one protocol: case revision/digest on review + serialized publish (row lock or version check)
  AUD-002 ─┘     └─ needs a PostgreSQL to test (none installed locally; Neon needs owner OK)
                 └─ then AUD-011 / AUD-012 docs (trust model), optional hardening

Workstream 2  RAG shape (plugins/rag/schemas.py, connector.py) — independent
  AUD-003 ──> AUD-010 reporting (refusal signal must be valid first) ──> owner: split + rag-release v2?

Workstream 3  retrieval semantics (plugins/rag/checks.py, ADR 0006, README, ARCHITECTURE)
  AUD-004 ─┬─ one definition of slots, duplicates, cutoff and denominator
  AUD-013 ─┤
  AUD-005 ─┘──> (if passage labels) AUD-014 chunk identity ──> new review round + new dataset version
  then AUD-009 scope statement

Workstream 4  core integrity (core/contracts.py, orchestrator.py, certification.py, services/runs.py)
  AUD-006 ──> AUD-020 (run-level evidence links rely on canonical evidence)
  AUD-007   (independent, but ship in the same core version bump as AUD-006)
  AUD-015   (optional; same file as AUD-006 — do after it to avoid conflicts)
  AUD-008   (manifest + both healths + runs service; touches orchestrator.py → after AUD-006)

Workstream 5  docs and submission
  AUD-021, AUD-027 (anytime; AUD-021 wording coordinates with AUD-018)
  AUD-022 owner (anytime)
  Final: ACCEPTANCE_CRITERIA statuses → /verify-assignment → independent-reviewer → mutation check → CI

Deploy gate (owner authorization): push → Render redeploy → fresh certified run on the new core
  ──> AUD-017 same-policy fail demo (optional) ──> AUD-024 reviewer walkthrough ──> D-6 demo
```

**Parallelism.** Workstreams 1, 2, 3 and 4 touch disjoint files, so they can run in
parallel:
- Workstream 1: `services/datasets.py`, `api/datasets.py`, the frontend review page and
  `persistence/`.
- Workstream 2: the RAG schemas and connector.
- Workstream 3: the RAG checks and their docs.
- Workstream 4: `core/` and `services/runs.py`.

**Conflicts to manage:**
- Workstreams 2 and 3 both bump the RAG plugin or check versions; agree the numbers.
- Workstreams 1 and 4 both add migrations if the fixes add columns, for example a case
  revision; sequence the Alembic revision numbers.
- Workstream 4 owns `CORE_VERSION`; make one bump for all core fixes.
- Everything ends in the same docs, so do the doc updates last, in one place.

**Recommended order**, the shortest path to a defensible submission:
1. AUD-001 and AUD-002.
2. AUD-003.
3. AUD-006 and AUD-007, with the independent reviewer.
4. The doc-only scope corrections: AUD-005, AUD-009, AUD-010, AUD-013, AUD-021 and
   AUD-027.
5. The AUD-004 duplicate policy.
6. AUD-008.
7. Acceptance and status updates, `/verify-assignment`, and the mutation check.
8. Owner deliverables (AUD-022).
9. With authorization: push, redeploy, a fresh run, and the walkthrough.

## 13. Agent instructions, skills, commands and guardrails

### Instruction files

- **`AGENTS.md`:** the objective, the 14 invariants, the workflow (tests first, run
  `make test`, review the diff, update the docs and the AI log), code quality, security,
  the definition of done, and scope control: no optional features without approval.
- **`CLAUDE.md`:** imports `AGENTS.md`, and lists the hooks, agents and skills.
- **`.claude/rules/`** (path-scoped):
  - **`core.md`** (`backend/app/core/**`): no application vocabulary; stdlib, pydantic
    and `app.core` imports only.
  - **`plugins.md`** (`backend/app/plugins/**`): no imports between plugins; validate
    responses with Pydantic; N/A with reasons.
  - **`testing.md`** (`backend/tests/**`): name tests after behaviour; never weaken,
    skip or delete a test; no network or real LLM in unit tests.

### Hooks (`.claude/settings.json`)

- **`protect-files.sh`** (before Edit, Write, MultiEdit, NotebookEdit and Bash):
  - it blocks `.env*` (except `.env.example`), `data/datasets/published/**` (a wrong
    path: AUD-027) and `docs/REQUIREMENTS.md`;
  - **if it blocks you, stop and ask the human; do not work around it.**
- **`post-edit-check.sh`** (after Edit, Write and MultiEdit): ruff on edited Python
  files, plus the architecture tests after any edit under `backend/app/core/`. It is
  skipped silently without `backend/.venv`.

### Agents (`.claude/agents/`)

- **`independent-reviewer`:** read-only. Required for every change to the core, the
  dataset lifecycle, aggregation or certification. All of AUD-001, AUD-002, AUD-006 and
  AUD-007 qualify.
- **`test-engineer`:** writes tests under `backend/tests/` only, never implementation
  code. No use of it is recorded (AI_LOG, Tools).

### Skills (`.claude/skills/`)

- **`/implement-feature`:** scope with requirement IDs, plan, tests first, implement,
  verify, review, document, log, report.
- **`/review-architecture`:** the architecture tests, plus a grep of the core for
  application vocabulary.
- **`/verify-assignment`:** a compliance table per requirement, with evidence. Run it
  before submission.

### Commands

| Command | What it does |
|---|---|
| `make setup` | Creates `backend/.venv` and installs `backend[dev]` and `applications/rag_demo[dev]` editable |
| `make test` | Backend tests, then bot tests |
| `make lint` | ruff over backend, applications and scripts |
| `make api` | Local API on :8000 (SQLite `backend/dev.db` unless `DATABASE_URL` is set) |
| `make dashboard` | Vite dev server on :5173 against the local API |
| `make frontend-test` | `npm ci`, the tests and the build |
| `make rag-demo` | Extractive bot on :8001 |
| `make rag-demo-llm` | LLM bot on :8002 (needs `OPENROUTER_API_KEY`) |
| `make rag-eval` | Runs `scripts/run_rag_eval.py` against a bot URL |
| `make rag-eval-render` | The same against the deployed bot. **Costs money, and reads the bot token from the keychain.** |

**Scripts:**
- `scripts/import_testset.py` loads JSONL as GENERATED/UNREVIEWED cases. It never
  reviews or publishes.
- `scripts/import_clef_corpus.py` imports the corpus.
- `scripts/mutation_check.py` runs the mutation check.
- `scripts/run_rag_eval.py` is the local evaluation.
- **The CLI:** `ai-eval run --api <url> …` and `ai-eval result <run-id>`.

### Guardrails from the owner

These carry over from the earlier sessions and are not negotiable:
- **Commit or push only when the owner asks.** Pushes go straight to `main`, and a push
  to `main` redeploys on Render. The repo stays **private**.
- **Never commit credentials, API keys or `.env` files.** Never put secrets in logs,
  observations, evidence, docs or chat.
- **Secrets live only in the macOS keychain.** The item names are
  `ai-eval-platform-openrouter`, `ai-eval-platform-bot-token`,
  `ai-eval-platform-neon-url` and `ai-eval-platform-api-key`.
  - Read one with `security find-generic-password -s <item> -w` inside a command
    substitution.
  - **Never echo a value.** Hand one to the owner only through `| pbcopy`.
- **Raw Claude Code transcripts contain all four secrets.** Never share, export or
  quote them as they are.
- **Never approve test cases, change thresholds or choose the D-5 concept for the
  owner.** Never write the owner's "Human review" lines.
- **Ask the owner first for any of these:**
  - a live write to the deployed API;
  - a call to the bot's `/query`;
  - a new paid run;
  - any use of the Neon database;
  - installing PostgreSQL locally.
- **Do not share the owner's personal details** with external services.
- **AI_LOG:** record real mistakes only, with how each was caught. Never invent
  incidents.

## 14. Earlier claims that no longer hold

These statements in the repo or the earlier sessions are contradicted or narrowed by
reproduced evidence. **Do not repeat them without the qualification.**

| Earlier claim | Where | Correction |
|---|---|---|
| R-04 "verified": publishing is refused until every case is reviewed | ACCEPTANCE row 1, TASKS Phase 2 | True only without stale views or concurrency (AUD-001/002). |
| "Published versions are immutable", "verified on PostgreSQL" | ACCEPTANCE rows 2 and 37, Q-5 | A valid service interleaving on PostgreSQL produced an invalid published version (AUD-002). |
| The orchestrator's evidence is immutable (frozen contracts) | `contracts.py` docstrings, invariant 8 | Freezing is shallow; checks can mutate nested data after hashing (AUD-006). |
| "Policies are validated at startup" | ACCEPTANCE row 32 | Non-finite bounds pass (AUD-007). |
| "A real regression fails" | ADR 0010 | Only regressions in what the gates measure. Wrong passages, repeats, and blank or wrong answers certify (section 9). |
| The metrics measure "relevant chunks" | README example table, ARCHITECTURE metric table | They measure document-label membership per returned slot (AUD-005/013). |
| "79/79 mutations caught" | CI, TASKS, earlier summaries | 78 named failures plus 1 circular-import collection error (AUD-027). The suite still missed the stale-review and blank-answer defects. |
| The hook protects published dataset snapshots | `CLAUDE.md` | It protects a path that does not exist (AUD-027). Publication integrity rests on the service and the hash. |
| Warm-up "stores every attempt" | ARCHITECTURE line ~401 | It stores the final status, error, duration and attempt count (AUD-021). |
| On restart, "unfinished cases become ERROR" | ADR 0008, facts §1 | The run becomes INTERRUPTED with no results and no decision (AUD-021; ADR 0009 is right). |
| "3 multi-doc" questions | TASKS Phase 4 | 1, q23 (AUD-021). |
| Runs are reproducible | README and TECHNICAL wording | Replay of fixed observations, yes. There are no build revisions (AUD-008), and fresh LLM calls vary. |
| One certified and one not-certified run "with the same bot and set" | TASKS Phase 4 | Same bot and set, but **different policy and core versions** (AUD-017). There is no `rag-release` failure. |
| The independent review covered the core | earlier session summaries | Only Phase 3 and the core 0.2.0 delta were reviewed. Phase 1–2 never were. |
| "63 planted bugs are each caught" | REFLECTION §2 | The mutation check now has 79 (handoff observation). |

## 15. Decisions only the owner can make

1. **Retrieval relevance (AUD-005).** Keep document-level labels and rename the metrics
   as proxies (cheap), or add passage labels for a reviewed subset. That needs a new
   review round and a new dataset version.
2. **Duplicate chunks (AUD-004).** Reject duplicate `chunk_id`s at validation (ERROR),
   or dedupe at scoring. Either changes how results are interpreted, so version it.
3. **Precision denominator (AUD-013).** Keep "returned, at most k" with documentation,
   or switch to a fixed k under a new metric or policy version.
4. **Refusal (AUD-010).** Disclose the subgroups only, or split the metric and create
   `rag-release` v2 with an unanswerable-only gate. A new threshold is the owner's call.
5. **Deploy and live runs.** When to push, redeploy, spend about $0.008 per fresh run,
   and whether to show a same-policy not-certified run (AUD-017).
6. **Scope (AUD-019/026).** Whether to ask the recruiter about the one-option reading and
   the corpus.
7. **Repo hygiene.** Whether `.plans/` (the audit and this handoff) is committed or
   git-ignored, and whether to keep the uncommitted `jmo-workflow@jmo-skills` plugin
   entry in `.claude/settings.json`.
8. **The owner's own deliverables (AUD-022).** The D-5 concept, the reflection wording
   and the AI_LOG human-review lines.
9. **The pending question from the earlier session:** whether to export the two README
   example runs as JSON into the repo.
10. **Test infrastructure for AUD-002.** Install PostgreSQL locally (for example with
    Homebrew), or run the PostgreSQL suite against a throwaway schema on Neon.
