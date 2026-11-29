# Workspace C — Core evidence isolation and deployment provenance

## Behavior and acceptance references

- AUD-006 (R-02, R-03, R-05, R-06, R-13, R-15). The core hashes its run
  snapshot, gives connector calls their own inputs, captures observations when
  the connector returns and deep-copies the context for each case and run check.
  `test_orchestrator.py::test_nested_check_mutations_do_not_reach_other_checks_or_canonical_evidence`
  compares sentinel verdicts to a clean control at both scopes.
  `::test_connector_cannot_mutate_hashed_case_or_keep_a_reference_to_raw_evidence`
  covers a connector that mutates its case and reuses its output after return.
  `::test_json_container_with_custom_copy_cannot_share_canonical_case_or_observation`
  covers retained aliases in otherwise serializable containers.
  `::test_connector_payload_that_cannot_be_stored_as_json_is_an_error` covers
  output that fails JSON serialization.
  `test_runs.py::test_mutating_plugin_leaves_persisted_observations_and_cases_intact`
  verifies the stored evidence and `::test_lookup_observation_keeps_its_existing_stored_json`
  pins the unchanged plugin's stored JSON bytes.
- AUD-008 (R-01, R-05, R-15, D-1). Both health endpoints expose
  `build.revision` from `RENDER_GIT_COMMIT` or `"unknown"`. The run service
  supplies `evaluator_revision` and `target_revision` to the core. For new
  manifests, `null` means the revision was unavailable. A missing key in a
  historical manifest means it was not recorded. The target revision is the
  value reported by the configured warm-up endpoint at the time of that request.
  `test_provenance.py` verifies evaluator health and the HTTP report with a mocked
  target. `test_runs.py` covers persisted revisions, unsafe metadata, bounded
  response reading, and historical manifest serialization. `test_rag_demo.py`
  covers target health. The audit provenance probe calls the core directly, so
  it verifies revision values on both health surfaces. Service and API tests
  verify the manifest values.
- AUD-015 (R-05, R-08). ARCHITECTURE and TECHNICAL should specify that checks
  are trusted, fast, in-process code and must terminate promptly. `timeout_s`
  applies to each connector call. A stalled check can hold a run open
  indefinitely. The timeout probe expects `outer-timeout`.
- AUD-007 (R-10) is covered by B's policy change in `2a57ce7`. B's tests pin
  rejection of non-finite bounds at load and historical policy checksums.

## Integration and deployment

- C was implemented from `6c4d71c`. A's review integrity work was available
  in its worktree and B's policy and RAG work in `08e2958`. C's patches add
  health and test sections next to the regions owned by A. The coordinator can
  apply C after A and B so the `0.3.0` core version covers the combined changes.
- The policy summary assertion in `test_api.py` belongs to A. As noted by B,
  its expected response needs `"scope": null` for a policy without a scope.
- The Stage 5 operator can compare the full commit ID from each deployed
  `/health` response with the commit deployed to that service, and verify both
  fields in the manifest of a fresh run. The target field is a warm-up reading.

## Verification

- `taskpolicy -b make test` under Python 3.12.15 reported `386 passed, 9 skipped,
  1 warning in 33.75s` for the backend and `58 passed, 1 warning in 3.14s` for
  the bot. PostgreSQL tests require a test database. Background scheduling
  accommodates the existing CLI test that simulates warm-up retries with a
  finite iterator and a 50 ms wall-clock deadline.
- Architecture tests reported `9 passed in 0.20s`. Both shipped plugins register
  through `ApplicationPlugin`. A new pattern adds its own plugin package and a
  registration entry. The core dispatches by check scope.
- `make lint` reported `All checks passed!`. All 84 anchors in the C checkout
  were unique and named tests caught all five C mutations in a disposable copy.
- The mutation probe recorded `checksum_matches_case: true`, `stored_n: 1`, and
  identical control and downstream verdicts. The provenance probe found the
  fixture revision in both health responses. The timeout probe reported
  `outer-timeout` as specified.
- The targeted architecture, core, run, policy, migration and plugin suite in
  the disposable A/B/C checkout reported `175 passed, 1 warning in 4.36s`.
  The policy probe rejected each of `.nan`, `.inf` and `-.inf` at load time.
  The combined backend suite reported `1 failed, 492 passed, 25 skipped,
  1 warning in 49.52s`. The failure was the A-owned policy summary assertion
  described above. The disposable copy retained the original assertion.
- **W-19:** independent review found that a nested list with a custom
  `__deepcopy__` method could survive C's original copies and still change
  the original observation or case. The follow-up snapshots caller-owned case
  data before hashing and normalizes connector output to plain JSON at capture.
  The new tests failed before the correction. Independent retest reported
  `107 passed, 1 warning in 2.90s` and cleared the finding.
