# Workspace C: core evidence isolation and deployment provenance

You are one workstream of the audit remediation of `ai-eval-platform`. That project is
a deployed, pattern-agnostic AI evaluation and release-certification service:
- FastAPI backend, React dashboard, CLI;
- RAG plugin as Option A, plus a minimal classifier plugin.

Other workspaces run in parallel, so stay strictly inside your file ownership. You start
without earlier context. Read these first:
1. `.plans/TASKS.md`: the rules (§1), ownership (§3), contracts (§4) and plan (§5).
   §1 is binding.
2. `.plans/audit-remediation-spec.md`: §1 decisions D14–D16, §2 (versions and
   compatibility), §3.2 and §3.6.
3. `.plans/audit/FINDINGS.md`: AUD-006, AUD-008 and AUD-015.
4. `.plans/audit/AUDIT.md`: "Extensibility and core checks" and "Deployment and
   provenance".
5. `AGENTS.md` (the invariants; this work touches 4, 8 and 14) and
   `.claude/rules/core.md`.

## Findings and goal

| Finding | What the audit found | What you build |
|---|---|---|
| AUD-006 | A plugin check mutated nested case data and the stored observation after hashing, changing what later checks saw and what was persisted | Each check gets deep copies. Persistence stores the canonical observation captured right after the connector call |
| AUD-008 | No build revision in either `/health` or in the run manifest | `build.revision` on both health endpoints. `evaluator_revision` and `target_revision` in the manifest, supplied by the run service |
| AUD-015 | A waiting check outlives the connector timeout | **Docs only** (spec D15): the trusted-check assumption, in ADR 0012 and your notes |

## Branch and worktree

- **Worktree:** the coordinator creates `../ai-eval-ws-c` on branch
  `remediation/c-evidence-provenance`, from the integration branch `submission/hardening`,
  after A is merged into it (`.plans/TASKS.md` §5, Stage 0.6).
- **Setup:** run `make setup` inside it, plus the hygiene in `.plans/TASKS.md` §7.2.
- **Check before starting:** `git log --oneline -5` shows A's merge into
  `submission/hardening` above `6c4d71c` (the plan commit), and
  `backend/app/api/main.py` has `API_VERSION = "0.2.0"`.

## File ownership

**You may edit only:**
- `backend/app/core/orchestrator.py`, including `RunSpec`, `RunManifest`, the deep
  copies and `CORE_VERSION`;
- `backend/app/core/contracts.py`: only if a docstring or a copy helper there is
  needed. No contract-interface changes;
- `backend/app/services/runs.py`;
- `backend/app/api/main.py`: only the body of the `/health` endpoint;
- `applications/rag_demo/rag_demo/app.py`: only the `/health` `build` field;
- `backend/tests/unit/test_orchestrator.py`, `backend/tests/integration/test_runs.py`;
- new `backend/tests/fixtures/mutating_plugin.py` and
  `backend/tests/api/test_provenance.py`;
- `applications/rag_demo/tests/test_rag_demo.py`: the health assertions only;
- new `docs/decisions/0012-evidence-isolation-and-provenance.md`;
- `scripts/mutation_check.py`: only a new block headed
  `# -- remediation C: evidence isolation and provenance`, inserted immediately before
  `# -- classifier plugin`;
- `.plans/workspaces/notes/C.md`.

**Must remain untouched:**
- `backend/app/core/certification.py` (B), and `aggregation.py`, `hashing.py`,
  `registry.py`, `enums.py`, `exceptions.py`;
- `backend/app/plugins/`;
- `backend/app/services/datasets.py`, `services/policies.py`;
- `backend/app/api/datasets.py`, `api/runs.py`;
- the error handlers and `API_VERSION` in `api/main.py`;
- `backend/app/cli.py`;
- `backend/app/persistence/`, `backend/migrations/`;
- `configs/`, `data/`, `render.yaml`;
- all of `frontend/`;
- `README.md` and every doc except your new ADR;
- `.claude/`;
- `.plans/` except your notes.

## Shared contracts

These are `.plans/TASKS.md` §4.

- **You provide C-5 (manifest provenance), C-6 (`/health` build) and the C-7
  `CORE_VERSION` bump.** Use exactly these names:
  - `RunSpec.evaluator_revision`, `RunSpec.target_revision`;
  - `RunManifest.evaluator_revision`, `RunManifest.target_revision` (`str | None`,
    default `None`);
  - `/health` → `"build": {"revision": <RENDER_GIT_COMMIT or "unknown">}` on both
    services.
- **You consume C-1** (review API 0.2.0): tests that publish must send
  `content_sha256`. You also consume C-2, B's policy model: do not depend on `scope`
  yourself.
- **`CORE_VERSION` becomes `"0.3.0"`,** with a comment listing AUD-006 (deep copies),
  AUD-007 (finite bounds, by B), the policy scope (by B) and the manifest revisions.
  You make this one bump; B does not touch `orchestrator.py`.
- **C-8:** no migration. The manifest is JSON, and the warm-up outcome is JSON. The
  revisions go there.

## Implementation requirements

1. **Evidence isolation (AUD-006, D14).** In `run_evaluation` and its helpers:
   - every `CaseCheck.evaluate` gets `CaseContext(case=<deep copy>, observation=<deep
     copy>, ...)`;
   - every `RunCheck.evaluate` gets a `RunContext` of deep copies;
   - `RunResult.observations` are the originals captured right after the connector
     call, which no check has received;
   - the manifest's dataset checksum is computed once, before any check;
   - **the persisted observation JSON for an unchanged plugin must be byte-identical to
     today's.** Compare against a stored run fixture or a recorded dump.
   - The core stays application-agnostic: no plugin names, no new imports beyond the
     standard library and pydantic.
2. **Provenance (AUD-008, D16):**
   - **Core.** `RunSpec` gains `evaluator_revision: str | None = None` and
     `target_revision: str | None = None`, and `RunManifest` copies them. **The core
     never reads `os.environ`.**
   - **Run service** (`services/runs.py`): `evaluator_revision` is
     `os.environ.get("RENDER_GIT_COMMIT", "").strip() or None`, read when the run is
     claimed.
   - **Target revision, from the warm-up response:**
     - parse it as JSON only if it is small (cap it, for example 64 KB) and its content
       type is JSON;
     - accept `build.revision` only if it is a string matching
       `^[0-9A-Za-z._-]{1,64}$`; otherwise `None`;
     - store the accepted value in the warm-up outcome as `target_revision`;
     - pass both into the `RunSpec` (`model_copy(update=...)`) before `run_evaluation`.
     - **The target's response is untrusted data.** Never echo anything else from it.
   - **Health.** Evaluator `/health` (`api/main.py`) and bot `/health`
     (`applications/rag_demo/rag_demo/app.py`) each add
     `"build": {"revision": os.environ.get("RENDER_GIT_COMMIT", "").strip() or "unknown"}`.
   - **Historical manifests** (stored JSON without these keys) must still load and
     display. A missing key means "not recorded".
3. **The trusted-check assumption (AUD-015, D15).** No code change. ADR 0012 states that
   checks are trusted, fast, in-process code, and that `timeout_s` bounds only the
   connector call.
4. **`CORE_VERSION = "0.3.0"`,** with the comment above.
5. **The independent review.** Run the `independent-reviewer` agent
   (`.claude/agents/independent-reviewer.md`) on the core diff and the whole branch, and
   run `/review-architecture`. Address every blocking item. The core rules require it.

## Required regression tests (write them first; they must fail before the fix)

- **`tests/fixtures/mutating_plugin.py`** (new). A deterministic fixture plugin with:
  - a case check that mutates nested dicts and lists inside `case.expected`,
    `case.metadata` and `observation.payload`;
  - a run check that does the same through its `RunContext`;
  - a sentinel check that reads those values.
- **`test_orchestrator.py`:**
  - with and without the mutators, the sentinel's verdicts are identical;
  - `RunResult.observations` equal the connector's output;
  - the manifest's dataset checksum equals the canonical cases' checksum;
  - the caller's own `spec.cases` objects are unchanged afterwards;
  - this covers both scopes, nested lists, and retained caller references;
  - the manifest carries the revisions when given and `None` when not;
  - `CORE_VERSION == "0.3.0"`.
- **`test_runs.py`, on SQLite:**
  - a persisted run with a mutating plugin stores the unmutated observation;
  - with a synthetic `RENDER_GIT_COMMIT` (`monkeypatch.setenv`), the stored manifest
    has `evaluator_revision`;
  - with a mocked warm-up response carrying `{"build": {"revision": "abc123"}}`, it has
    `target_revision: "abc123"`;
  - without either, both are `None`;
  - a malformed or oversized revision is rejected, so `None`;
  - a stored run created before this change, whose manifest lacks the keys, still
    serialises.
- **`tests/api/test_provenance.py`** (new):
  - `/health` shows `build.revision` from a synthetic `RENDER_GIT_COMMIT`, and
    `"unknown"` without it;
  - the report's manifest shows both revisions for a run whose target is mocked.
- **`applications/rag_demo/tests/test_rag_demo.py`:** the bot `/health` shows
  `build.revision`, or `"unknown"`.
- **Mutation entries** in your block, one each for:
  - deep copies removed (the case scope);
  - deep copies removed (the run scope);
  - the revision not passed into the manifest;
  - the target-revision pattern not enforced.
  Each must be caught. Run the anchor check (§7.4), then only your entries in a
  disposable copy.

## Acceptance criteria

- **`core.py --probe mutation --expect fixed` passes.**
- **`provenance.py`** (no flag) shows `fixture_revision_present: true` for
  `evaluator_health` and `target_health`.
  - **`run_manifest` stays `false`, by design.** That probe calls the core directly, and
    the core never reads the environment.
  - Your persisted-run test above is the acceptance for the manifest. Say so in your
    notes.
- **`core.py --probe timeout` keeps its baseline result** (`outer-timeout`). D15 is
  documented, not built.
- **Unchanged evidence:** the persisted evidence of unchanged plugins is byte-identical,
  and `test_rag_end_to_end` and `test_classifier_plugin` pass unchanged.
- **`make test` and `make lint` pass, and the bot suite passes.** The independent
  reviewer and `/review-architecture` find nothing blocking.

## Local verification

```bash
make test && make lint
```

```bash
backend/.venv/bin/python -W ignore .plans/audit/repro/core.py --probe mutation --expect fixed
```

```bash
backend/.venv/bin/python -W ignore .plans/audit/repro/core.py --probe timeout
```

```bash
backend/.venv/bin/python -W ignore .plans/audit/repro/provenance.py
```

Then run the anchor check in `.plans/TASKS.md` §7.4. **Never run the full mutation
check in place.**

## Commit boundaries

On your branch only. Each commit must pass `make test`.
1. **C1, "Core: checks get copies; the stored observation is the connector's
   (AUD-006)":** `orchestrator.py` (and `contracts.py` if needed), the mutating fixture,
   `test_orchestrator.py` (isolation), and `test_runs.py` (isolation).
2. **C2, "Provenance: evaluator and target revisions in the manifest and /health
   (AUD-008)":** `orchestrator.py` (`RunSpec`/`RunManifest`), `services/runs.py`, the
   `/health` body in `api/main.py`, `rag_demo/app.py`, `test_provenance.py`, and the
   provenance tests in `test_runs.py` and `test_rag_demo.py`.
3. **C3, "Core 0.3.0":** the `CORE_VERSION` bump with its comment, plus the version pin
   test.
4. **C4, "Docs and mutation check: evidence isolation and provenance":** ADR 0012, your
   mutation block, and `.plans/workspaces/notes/C.md`.

**Never push or merge.**

## Integration

The coordinator merges B into `submission/hardening` first, then C (`--no-ff`). If B
is already merged when you finish, the coordinator may ask you to rebase onto
`submission/hardening` and re-run the
verification. Do not rebase on your own.

Your notes must give D:
- the manifest and health field names, and their meanings: missing key, `null`,
  `"unknown"`;
- the new test names, for the acceptance rows;
- the ARCHITECTURE and TECHNICAL text on isolation, provenance and D15;
- the deploy check for Stage 5: `/health` `build.revision` equals the pushed commit;
- any AI mistake worth recording, for W-19.

Report:
- the final commit hash;
- the test summary lines;
- the probe outputs;
- the reviewer's outcome;
- what is not done.

## Stop and ask when

- you need any file outside your ownership: write it in your notes and stop that part;
- a contract-interface change in `core/contracts.py` seems necessary;
- a migration seems necessary;
- persisted evidence would change shape.
