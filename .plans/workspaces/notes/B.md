# Workstream B handoff

## Scope and versions

- Blank and whitespace-only answers require a literal JSON `"refused": true`.
  The connector rejects contradictory text for a repeated chunk ID. These failures
  produce an observation error and an ERROR for every selected check.
- The RAG plugin, HTTP connector and `context_precision_at_k` are at 1.1.0.
  Recall, MRR and pooled refusal remain at 1.0.0. Both subgroup checks start at
  1.0.0. Registration order is precision, recall, MRR, pooled refusal,
  answerable non-refusal, unanswerable refusal.
- The served policy is `rag-release` v2
  (`sha256:75600b5302f35b392b8d50b3e0e6ef87f482da74f84547d753156c295808dbda`).
  V1's YAML moved byte-for-byte to `superseded/rag-release-v1.yaml`. The dataset
  and both superseded policy checksums remain pinned. Stored run metrics and
  policy snapshots still replay decisions. The previous precision implementation
  is available at the audit baseline, `6c4d71c`. Fresh runs use the registered
  evaluator version. This distinction also applies to the illustrative local script.
- **OD-2 awaits owner approval.** The separate B5 commit contains the exact
  proposal from spec §3.5. It describes the benchmark with 45 cases and k = 5.
  The generic API allows different dataset versions and check settings, so the
  dashboard should show the scope alongside the actual run dataset and settings.

## Wording for the README, TECHNICAL and report

Use **document-label precision among returned chunks**, **document recall at k**,
and **MRR at k by document label**. Precision uses the number of returned slots,
up to k. The first occurrence of each ID can earn label credit and subsequent
occurrences take up slots. For an answerable case, no returns score zero. One
matching return alone gives precision 1.0 and can miss other labelled documents.
For at least k returns, the first k slots are scored. A passage can match its
document label and still lack the answer. See ADR 0006 for q01 and q23.

Use **pooled refusal correctness**, **non-refusal rate on answerable questions**
and **refusal rate on unanswerable questions**. Show the denominators. The subgroup
checks exclude valid observations from the other group as N/A and use Wilson
intervals. Both are ungated. On the frozen set, two missed refusals can still pass
at 43/45 pooled while reporting 34/34 answerable and 9/11 unanswerable. When an
endpoint omits `refused`, use the same `refusal_patterns` configuration across
the checks to compare their rates. On connector errors, all selected checks
record ERROR.

The policy scope covers document-label retrieval, pooled refusal, warm-call p95
and zero errors on the benchmark. Semantic answer correctness and passage support
remain outside those gates. The API exposes the frozen `run.policy.scope` in
detail, list and report responses and the policy catalogue exposes `scope`.
Historical policy summaries return null. The CLI prints the scope below the
policy name and version.

## Local controls and acceptance coverage

```sh
(cd backend && .venv/bin/python -m pytest -q tests/integration/test_release_policy_examples.py)
backend/.venv/bin/python -W ignore .plans/audit/repro/rag_stress.py
backend/.venv/bin/python -W ignore .plans/audit/repro/core.py --probe policy --expect fixed
```

The same-policy controls reuse the 45 published cases, policy v2, seed, check
configuration and evaluator versions. Only the mock response varies. The
oracle is a benchmark control built from the labels and reference answers.

| Audit target | Baseline to v2 | Rationale |
|---|---|---|
| Functioning oracle | Certified in both | All document labels and expected refusal behavior match. |
| Always refusing | Rejected in both | The pooled gate detects over-refusal on 34 answerable cases. |
| Always answering | Rejected in both | The pooled gate detects answers on all 11 unanswerable cases. |
| Irrelevant documents | Rejected in both | Precision, recall and MRR lack any matching document. |
| Wrong passages from labelled documents | Certified in both | Passage support and semantic correctness are outside the gates. |
| Five repeats of one matching chunk | Certified to rejected | Precision drops from 1.0 to 0.2 and fails the 0.4 gate. |
| Correct answer with unsupported same-document passages | Certified in both | The retrieval checks measure declared document membership. |
| Correct answer with unrelated documents | Rejected in both | The three retrieval gates fail independently of answer text. |
| Incorrect answers with good document retrieval | Certified in both | The target has the expected refusal behavior and document IDs. |
| Blank answers with good document retrieval | Certified to rejected | All 34 blank non-refusals are connector errors. Explicit blank refusals are valid. |
| Two unanswerable questions answered | Certified in both | The pooled result is 43/45. The unanswerable subgroup is 9/11. |
| Malformed output | Rejected in both | The connector errors leave the run without samples for p95. |
| Two 503s and one timeout | Rejected in both | The zero-error gates fail despite good results from successful calls. |
| First matching document at rank five | Rejected in both | Precision and reciprocal rank are both 0.2. |

The regression fixtures also pin rejection for whitespace-only non-refusals
and for a single repeated ID with conflicting text. A separate partial-coverage
control shows q23 at precision 1.0, reciprocal rank 1.0 and recall 0.5. The case
fails recall but the aggregate recall gate still passes on 33.5/34.

Acceptance references for D:

- `test_release_policy_examples.py` contains
  `test_oracle_certifies_under_rag_release_v2`,
  `test_defective_targets_fail_the_expected_release_gates`,
  `test_invalid_responses_fail_the_zero_error_gate`,
  `test_two_missed_refusals_pass_pooled_gate_but_appear_in_subgroups`,
  `test_partial_document_coverage_fails_case_recall_and_can_pass_release` and
  `test_wrong_passages_or_answers_can_certify_known_limit_of_document_labels`.
- `test_rag_checks.py` covers five duplicate slots, duplicates on each side of
  the first hit, a single returned slot, empty retrieval, the cutoff, the
  document-label reasons and both subgroup verdicts.
- `test_rag_connector.py` covers invalid and valid blank answers, conflicting and
  exact duplicate IDs, and `test_rag_plugin_lists_six_versioned_case_checks_in_order`.
- `test_certification.py` and `test_policies.py` cover finite bounds, checksum
  compatibility and historical decision replay.
- `test_policy_scope.py` covers the catalogue, frozen run and report responses.
  `test_cli.py::test_report_prints_the_policy_scope_under_the_policy_line` covers
  the CLI output.

## Integration notes

- **Coordinator or A:** update the exact policy summary assertion in
  `backend/tests/api/test_api.py::test_review_publish_run_and_certify_over_http`
  to include `"scope": None` alongside the original name, version and checksum.
  C-3 specifies this additional key. A owns the file. A disposable integration
  copy was used to verify the updated assertion without changing the B branch.
- This Workstream B checkout started at `6c4d71c` before A's commits. The new API
  test echoes the review digest when the API supplies it. Integration should
  rerun the suite with A's API 0.2.0. Workstream C owns the core version bump.
- Local verification used Python 3.12 and macOS background scheduling
  (`taskpolicy -b make test`). The existing zero-delay CLI wake-up test can
  exhaust its fixed 1,000 mocked responses during its 50 ms window on the
  default scheduler. Its fixture remains with workstream A.
- **W-19:** the first blank-answer validator ran after Pydantic converted
  strings and integers to booleans. Independent review caught that a blank answer
  with `"refused": "true"` or `"refused": 1` could pass. The check now runs before
  coercion. Regression tests cover both payloads.

## Verification

- Workstream branch backend: `1 failed, 421 passed, 9 skipped, 1 warning`.
  The failure was the A-owned API assertion described above.
- Disposable integration copy with the updated assertion: backend
  `422 passed, 9 skipped, 1 warning`, demo bot `55 passed, 1 warning`.
  PostgreSQL tests were skipped without `TEST_DATABASE_URL`.
- `make lint` reported `All checks passed!`. The finite-policy probe passed.
  The stress matrix matched the expected decisions above. All 85 mutation
  anchors are unique, and named tests caught all six B mutations.
- Independent review covered certification and the whole B diff. The reviewer
  retested the follow-up validation change and found no remaining B-owned blocker.
