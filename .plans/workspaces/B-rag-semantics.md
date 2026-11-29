# Workspace B: RAG evaluation correctness and policy semantics

You are one workstream of the audit remediation of `ai-eval-platform`. That project is
a deployed, pattern-agnostic AI evaluation and release-certification service:
- FastAPI backend, React dashboard, CLI;
- RAG plugin as Option A, plus a minimal classifier plugin.

Other workspaces run in parallel, so stay strictly inside your file ownership. You start
without earlier context. Read these first:
1. `.plans/TASKS.md`: the rules (§1), ownership (§3), contracts (§4) and plan (§5).
   §1 is binding.
2. `.plans/audit-remediation-spec.md`: §1 decisions D7–D13 and D17, §2 (versions and
   compatibility), §3.3–§3.5.
3. `.plans/audit/FINDINGS.md`: AUD-003, AUD-004, AUD-005, AUD-007, AUD-009, AUD-010 and
   AUD-013.
4. `.plans/audit/AUDIT.md`: "Retrieval semantics" and "Release policy stress test".
5. `AGENTS.md` (the invariants), `.claude/rules/core.md` and `.claude/rules/plugins.md`.
6. ADR 0006 and ADR 0010 (`docs/decisions/`).

## Findings and goal

| Finding | What the audit found | What you build |
|---|---|---|
| AUD-003 | An empty or whitespace answer with `refused` not true certifies | Connector validation error, so ERROR |
| AUD-004 | One chunk repeated in all five slots gets precision 1.0 | Each `chunk_id` counts as relevant at most once. A repeated id with different text is an ERROR |
| AUD-005, AUD-013 | The metrics measure document-label membership, not passage support. Precision divides by the number of chunks returned | Keep the IDs and gates, and make the reasons say "document-label". Document returns of 0, 1 and ≥ k in tests. No passage labels |
| AUD-007 | NaN or ±inf gate bounds pass validation, then crash certification | Reject at `Gate` validation. Policy loading names the file and gate |
| AUD-009 | "Certified" reads as "answers correct" | `CertificationPolicy.scope`, served as `rag-release` v2, exposed in the API and CLI |
| AUD-010 | Pooled refusal hides unanswerable misses (43/45 passes while 9/11) | Two ungated subgroup checks. Policy thresholds unchanged |

## Branch and worktree

- **Worktree:** the coordinator creates `../ai-eval-ws-b` on branch
  `remediation/b-rag-semantics`, from the integration branch `submission/hardening`,
  after A is merged into it (`.plans/TASKS.md` §5, Stage 0.6).
- **Setup:** run `make setup` inside it, plus the hygiene in `.plans/TASKS.md` §7.2.
- **Check before starting:** `git log --oneline -5` shows A's merge into
  `submission/hardening` above `6c4d71c` (the plan commit), and
  `backend/app/api/main.py` contains `API_VERSION = "0.2.0"`.

## File ownership

**You may edit only:**
- `backend/app/core/certification.py`: the `Gate` bounds, `CertificationPolicy.scope`
  and its checksum serialisation;
- `backend/app/services/policies.py`;
- `backend/app/plugins/rag/schemas.py`, `connector.py`, `checks.py`, `plugin.py`;
- `backend/app/api/runs.py`: only the `policy` dict built in `run_json` (and
  `decision_json`, if needed);
- `backend/app/cli.py`: only `_print_report`, for the scope line;
- `configs/policies/`:
  - new `rag-release-v2.yaml`;
  - `git mv configs/policies/rag-release.yaml configs/policies/superseded/rag-release-v1.yaml`;
- `backend/tests/unit/test_certification.py`, `backend/tests/integration/test_policies.py`;
- `backend/tests/plugins/test_rag_checks.py`, `backend/tests/plugins/test_rag_connector.py`;
- `backend/tests/integration/test_rag_end_to_end.py`;
- `backend/tests/cli/test_cli.py`: the scope assertion only;
- new `backend/tests/api/test_policy_scope.py` and
  `backend/tests/integration/test_release_policy_examples.py`;
- `docs/decisions/0006-option-a-corpus-and-relevance.md`,
  `docs/decisions/0010-release-policy.md`;
- `scripts/mutation_check.py`: only a new block headed
  `# -- remediation B: RAG semantics and policy`, inserted immediately before
  `# -- deployment auth`;
- `.plans/workspaces/notes/B.md`.

**Must remain untouched:**
- `backend/app/core/` except `certification.py`. In particular `orchestrator.py`,
  where `CORE_VERSION` belongs to C, and `contracts.py`;
- `backend/app/services/runs.py`, `services/datasets.py`;
- `backend/app/api/main.py`, `api/datasets.py`;
- `backend/app/persistence/`, `backend/migrations/`;
- `backend/app/plugins/classifier/`;
- `applications/`;
- all of `frontend/`;
- `data/` (the published test set especially);
- `README.md`, `docs/TECHNICAL.md`, `docs/ARCHITECTURE*.md`,
  `docs/ACCEPTANCE_CRITERIA.md`, `docs/TASKS.md`, `AI_LOG.md`, other ADRs;
- `.claude/`;
- `.plans/` except your notes file.

## Shared contracts

These are `.plans/TASKS.md` §4.

- **You provide C-2, C-3 and C-4. Use exactly these names.**
- **You consume C-1** (review API 0.2.0): any test that publishes a dataset must send
  `content_sha256` from the case reply.
- **C-7:** do not touch `CORE_VERSION`; C sets it to 0.3.0 with your changes listed. Do
  not change `API_VERSION`.
- **C-8:** no migration. The scope lives in each run's frozen policy copy
  (`runs.policy` JSON), never in a new column.

## Implementation requirements

1. **Finite bounds (AUD-007, spec D17).**
   - `Gate.min` and `Gate.max` reject NaN, `inf` and `-inf`. For example, use a field
     with `allow_inf_nan=False`, or a validator. Whatever you use must not change
     `model_dump`.
   - `load_policies` turns the validation error into a `PolicyConfigError` naming the
     file and the gate's metric.
2. **Scope (AUD-009, D12–D13).**
   - `CertificationPolicy` gains `scope: str | None = None`.
   - `checksum` must omit `scope` when it is `None`, so every existing checksum is
     byte-identical: `ebd7156c…5d1f`, `770e4868…d6bf`, and every stored run's.
   - **Do not use a global `exclude_none`:** `Gate.min` and `Gate.max` are `None` in
     existing policies, so it would change their checksums.
   - Re-certifying a stored run from its stored policy copy, which has no `scope` key,
     must give the stored decision and checksum.
3. **Policy v2.**
   - `configs/policies/rag-release-v2.yaml`: name `rag-release`, version `"2"`, gates
     and `max_error_rate: 0` identical to v1, plus `scope`.
   - **The scope text is an owner decision (OD-2).** Use the proposal in spec §3.5
     verbatim, mark it in your notes as awaiting approval, and commit it separately as
     B5, so it can be amended.
   - Move v1 to `superseded/rag-release-v1.yaml`. The service then offers only v2.
   - `scripts/run_rag_eval.py` keeps using `rag-illustrative`.
4. **API and CLI exposure (C-3).**
   - `run_json(...)["policy"]["scope"] = run.policy.get("scope")`.
   - The CLI prints `  scope: <text>` under the policy line when it is set.
5. **Blank answers (AUD-003, D7).** In `RagResponse` validation, or the connector:
   - if `refused is not True` and `answer.strip() == ""`, the response is invalid, so
     the core records ERROR with the reason;
   - `refused: true` with an empty answer stays valid.
6. **Repeats (AUD-004, D8):**
   - **Connector:** two contexts with the same `chunk_id` and different `text` make the
     response invalid, so ERROR.
   - **`context_precision_at_k`:** among the top-k slots, each `chunk_id` counts as
     relevant at most once. Later repeats are non-relevant slots, and the denominator
     stays the number of slots returned, at most k.
   - **Evidence and reasons:** they state the repeat count and keep the raw ranked
     list.
   - **Recall and MRR keep their semantics.**
7. **Wording (AUD-005, AUD-013, D9).** Reasons describe document-label measures, for
   example "2 of 5 returned chunks come from a labelled document". The R-A5 failure
   explanation must still name what was retrieved and which document holds the answer.
8. **Subgroups (AUD-010, D10).**
   - `refusal_on_answerable` and `refusal_on_unanswerable`: `PASS_RATE`, N/A with a
     reason for the other group.
   - Registered in the order of C-4. Neither is gated in v2.
   - `refusal_correctness`'s reason says "pooled".
9. **Versions (C-4):**
   - plugin, connector and `context_precision_at_k` go to 1.1.0;
   - the new checks are 1.0.0;
   - nothing else changes.
10. **The independent review.** Run the `independent-reviewer` agent on your
    `core/certification.py` diff and on the whole branch diff. Address every blocking
    item.

## Required regression tests (write them first; they must fail before the fix)

- **`test_certification.py`:**
  - NaN, `inf` and `-inf` in `min` and in `max` are each refused;
  - a valid gate is unchanged.
- **`test_policies.py`:**
  - a YAML file with each non-finite bound fails at load, naming the file and gate;
  - the service offers only `rag-release` v2;
  - v2's values and checksum are pinned;
  - the v1 and v0 checksums are still pinned and loaded from `superseded/`;
  - v2 certifies the stored metrics of the deployed-run fixture, with refusal
    borderline;
  - v2 fails a run just past each threshold, naming it;
  - two refusal misses pass and three fail;
  - one error fails the release;
  - a stored policy copy without `scope` re-certifies to its stored checksum.
- **`test_rag_connector.py`:**
  - empty and whitespace non-refusals, and the same id with different text, are each
    ERROR with a reason;
  - `refused: true` with an empty answer is valid;
  - the registry lists the six checks in the C-4 order (this updates the pinned list,
    because the contract changed);
  - the version numbers are as above.
- **`test_rag_checks.py`:**
  - five exact repeats of the relevant chunk give precision 0.2 with recall and MRR
    unchanged;
  - a repeat before the cutoff, and a repeat after the first hit;
  - 0, 1 and ≥ k returned contexts;
  - the document-label wording;
  - the subgroup checks: PASS, FAIL and N/A, with reasons.
- **`test_release_policy_examples.py`** (new), on the frozen 45-case
  `rag-policy-v1.jsonl`, read-only, with a mocked HTTP transport and rag-release v2:
  - an oracle target is CERTIFIED;
  - an always-answering target is NOT_CERTIFIED on refusal;
  - blank answers give NOT_CERTIFIED with ERRORs;
  - five repeated chunks give NOT_CERTIFIED on precision;
  - **a documented-limitation case:** wrong passages from the labelled documents still
    CERTIFIES. The test name says it is a known limit of document-label metrics.
  Assert the dataset checksum `21cd360e…0a61` and the v2 policy checksum in it. D cites
  this test in the README as the local same-policy pass and fail (AUD-017).
- **`test_policy_scope.py`** (new): API run and report JSON carry `policy.scope` for a
  v2 run and `null` for a policy without scope. `GET /policies` shows the scope.
- **`test_cli.py`:** the scope line is printed when present.
- **Mutation entries** in your block, one for each of:
  - the blank-answer check;
  - the conflicting-id check;
  - unique-id counting;
  - the subgroup N/A rule;
  - finite bounds;
  - the scope-omitted-when-None checksum rule.
  Each must be caught. Run the anchor check (§7.4), and then only your new entries in a
  disposable copy.

## Acceptance criteria

- **The audit stress matrix under the served policy.**
  `backend/.venv/bin/python -W ignore .plans/audit/repro/rag_stress.py`, with no flag,
  must show:
  - `blank_answers_good_retrieval` and `repeat_one_relevant_chunk` NOT_CERTIFIED;
  - the other twelve scenarios with the same decisions as the audit baseline.
  - **The wrong-passage scenarios still certify.** That is the documented limitation,
    stated in ADR 0006.
- **`core.py --probe policy --expect fixed` passes.**
- **Pinned checksums are unchanged:** the dataset, v1 and v0. v2 is pinned.
- **ADR 0006** names the estimands: document-label precision among returned chunks,
  document recall at k, MRR at k by document label. It also covers the 0, 1 and ≥ k
  rules, repeats, and the wrong-passage limit.
- **ADR 0010** gains a v2 section (scope only, same thresholds) and the subgroup checks,
  and scopes "a real regression fails" to the dimensions the gates measure.
- **`make test` and `make lint` pass.** The independent reviewer finds nothing blocking.

## Local verification

```bash
make test && make lint
```

```bash
backend/.venv/bin/python -W ignore .plans/audit/repro/rag_stress.py
```

```bash
backend/.venv/bin/python -W ignore .plans/audit/repro/core.py --probe policy --expect fixed
```

Then run the anchor check in `.plans/TASKS.md` §7.4.

## Commit boundaries

On your branch only, in this order. Each commit must pass `make test`.
1. **B1, "Core: finite gate bounds and an optional policy scope that keeps existing
   checksums (AUD-007)":** `core/certification.py`, `services/policies.py`,
   `test_certification.py`, and the related `test_policies.py` cases.
2. **B2, "RAG connector: blank non-refusals and conflicting chunk ids are errors
   (AUD-003, AUD-004)":** `schemas.py` and `connector.py`, plus their tests.
3. **B3, "RAG checks: each chunk counts once; document-label reasons (AUD-004, AUD-005,
   AUD-013)":** `checks.py`, plus its tests.
4. **B4, "RAG checks: refusal by subgroup, ungated (AUD-010)":** `checks.py` and
   `plugin.py`, plus their tests.
5. **B5, "Policy: rag-release v2 states its scope; v1 superseded (AUD-009)":** the
   configs, `api/runs.py`, `cli.py`, `test_policy_scope.py`, `test_cli.py`,
   `test_policies.py`, and `test_release_policy_examples.py`.
6. **B6, "Docs and mutation check: RAG semantics and policy":** ADR 0006, ADR 0010, your
   mutation block, and `.plans/workspaces/notes/B.md`.

**Never push or merge.**

## Integration

The coordinator merges B into `submission/hardening` first (`--no-ff`), then C. Your notes file
must give D:
- the new and changed test names, for the acceptance rows;
- the README and TECHNICAL wording for the metrics, the scope and the subgroups;
- the exact command that reproduces the local same-policy pass and fail;
- the owner decision still open (OD-2);
- any AI mistake worth recording, for AI_LOG W-19.

Report:
- the final commit hash;
- the test summary lines;
- the stress-matrix diff against the baseline;
- what is not done.

## Stop and ask when

- you need any file outside your ownership: write it in your notes and stop that part;
- a pinned checksum changes;
- a migration seems necessary;
- OD-2 is answered differently from the proposal: amend B5 only.
