# Acceptance criteria

Each row is a behaviour the finished V1 must show, the requirement it serves, and
the test or command that proves it. "Status" is updated only after the evidence
was run and passed.

| # | Scenario | Expected | Req | Evidence | Status |
|---|----------|----------|-----|----------|--------|
| 1 | Publish a dataset with an unreviewed or rejected case | Rejected, naming the cases | R-04 | `tests/integration/test_dataset_lifecycle.py::test_publish_is_refused_while_any_case_is_unreviewed`, `::test_publish_is_refused_while_any_case_is_rejected` | Verified (Phase 2, service level) |
| 2 | Edit a published dataset version | Rejected by the service and by the ORM guard; a new draft version is the only way to change it | R-03 | `test_dataset_lifecycle.py::test_published_version_refuses_every_edit_through_the_service`, `::test_published_cases_cannot_change_even_when_the_service_is_bypassed`, `::test_changes_go_into_a_new_draft_version` | Verified (Phase 2, service level) |
| 3 | Run an unpublished dataset version | Rejected | R-03, R-04 | `test_dataset_lifecycle.py::test_a_draft_cannot_be_run` | Verified (Phase 2, service level; API in Phase 3) |
| 4 | Run with cases whose checksum does not match, including rows altered by raw SQL | Refused before any connector call | R-03, R-15 | `tests/unit/test_orchestrator.py::test_dataset_checksum_mismatch_refuses_to_run`, `test_dataset_lifecycle.py::test_raw_sql_tampering_with_published_cases_is_caught_before_running` | Verified |
| 5 | Run a valid case set | Every case has an observation and a result per check; stored | R-05 | `test_orchestrator.py::test_full_run_produces_observation_and_result_per_case_and_check` (in memory); storage in Phase 2 | Partial |
| 6 | Target endpoint crashes or times out | Observation records the error; that case's checks are `ERROR`; run completes | R-08 | `test_orchestrator.py::test_connector_crash_becomes_error_results_not_exception`, `::test_connector_timeout_becomes_error` | Verified (Phase 1) |
| 7 | A check raises or breaks its contract | That result is `ERROR` with the exception; other results unaffected | R-08 | `test_orchestrator.py::test_crashing_check_is_isolated_as_error`, `::test_contract_violating_check_result_becomes_error` | Verified (Phase 1) |
| 8 | Check cannot apply | `NOT_APPLICABLE` with reason; excluded from the mean, not counted as 0 | R-07, R-14 | `test_aggregation.py::test_not_applicable_is_excluded_from_mean_not_zero` | Verified (Phase 1) |
| 9 | Gated metric with no applicable results | Not certified, reason "insufficient evidence" | R-07, R-14 | `test_certification.py::test_gated_metric_without_evidence_is_not_certified` | Verified (Phase 1) |
| 10 | Errors present but scores above threshold | Not certified; errors count as failures | R-08 | `test_certification.py::test_errors_fail_certification_even_when_score_passes` | Verified (Phase 1) |
| 11 | Latency reporting | p50 and p95 only, measured by the core; no mean anywhere | R-09 | `test_aggregation.py::test_latency_reports_p50_and_p95_and_no_mean` | Verified (Phase 1) |
| 12 | Application fails a threshold | Not certified, with the failing gate named | R-10 | `test_certification.py::test_threshold_failure_is_not_certified_with_reason` | Verified (Phase 1) |
| 13 | Application meets its policy | Certified | R-10 | `test_end_to_end.py::test_core_certifies_and_rejects_an_arbitrary_application` | Verified (Phase 1) |
| 14 | Same cases, same target, same seed, twice | Identical verdicts, scores, intervals and decision | R-15, R-B5 | `test_orchestrator.py::test_two_runs_give_identical_verdicts_and_scores` | Verified (Phase 1) |
| 15 | Small samples / borderline gates | Intervals reported; low-confidence and borderline flags set | R-16 | `test_aggregation.py::test_small_sample_is_flagged_low_confidence`, `test_certification.py::test_gate_is_borderline_when_interval_straddles_threshold` | Verified (Phase 1) |
| 16 | Inspect a failed case | Evidence and reason reachable within two clicks of the report | R-06, R-12 | Phase 5 (frontend) | Pending |
| 17 | Evaluate through the CLI | Exit code 0 when certified, 1 otherwise | R-11 | Phase 5 (CLI) | Pending |
| 18 | Register a new application plugin | No change to `app/core`; boundary test passes | R-02, R-13 | `tests/architecture/test_import_boundaries.py`; second plugin in Phase 5 | Partial |
