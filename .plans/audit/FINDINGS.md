# Independent audit findings

**Audited commit** `a9ea4c72e237a16f88514762f1f8fd70c0807d0d` · **Audit date** 29 November 2026 IST

These entries specify remediation outcomes. They do not record implemented changes. Use [AUDIT.md](AUDIT.md) for the historical conclusion, [EVIDENCE.md](EVIDENCE.md) for local commands and evidence handling, and [INTERVIEW.md](INTERVIEW.md) for reviewer discussion. The stable IDs survive changes in priority or disposition.

Evidence status **Verified** means observed in an independent probe, replay or source inspection, as indicated. **Claimed only** means the project records the claim and the independent audit lacked direct evidence. **Unavailable** means the audit could not make the relevant observation. Proposed acceptance criteria are outcomes for future work. Metric limitations and optional improvements need a scope decision before their criteria become release requirements.

The first eight entries are the remediation priorities. Coordinate AUD-001 and AUD-002 on one dataset concurrency protocol. Coordinate AUD-004 and AUD-005 on one definition of ranking evidence. AUD-003, AUD-006, AUD-007 and the local parts of AUD-008 can proceed separately. Any deployed verification needs separate authorization.

## AUD-001 Stale approval applies to edited content

- **High · Mandatory defect · R-04.** Verified through the normal review API on an isolated SQLite database. A reviewer opened the original case. An edit cleared approval as designed. Posting the approval from the original view returned HTTP 200, stamped `APPROVED` on the edited question and allowed publication. An unauthenticated review was rejected. This is an authenticated stale-view integrity defect.
- **Expected.** An approval or rejection applies to the exact content a reviewer examined. A stale request leaves the edited case unreviewed.
- **Cause and sources.** The frontend sends the row ID, reviewer name and decision. Neither the request contract nor the service compares a content revision and applies the review atomically. See [review UI](../../frontend/src/pages/VersionPage.tsx), [API review contract](../../backend/app/api/datasets.py) and [review/edit service](../../backend/app/services/datasets.py).
- **Reproduce and tests.** Run [review.py](repro/review.py) in baseline mode. It verifies the unauthenticated, unreviewed, sequential-edit and published-edit controls. Existing coverage in [API tests](../../backend/tests/api/test_api.py) and [lifecycle tests](../../backend/tests/integration/test_dataset_lifecycle.py) covers adjacent behavior.
- **Acceptance.** Read a case revision, approve it, edit the case, then submit the old revision. Receive a conflict or failed precondition, with status still `UNREVIEWED` and publication refused. Refresh, approve with the matching revision, and publish. Cover rejection, missing preconditions, revision comparison concurrent with an edit, and a clear dashboard reload path. Retain edit invalidation and published immutability.
- **Dependencies.** Coordinate with AUD-002. AUD-011 concerns identity and historical evidence independently of stale approval.
- **Evidence.** [Lifecycle baseline and commands](EVIDENCE.md#offline-reproduction).

## AUD-002 PostgreSQL publishes a stale draft snapshot

- **High · Mandatory defect · R-03, R-04, R-15.** Verified with two transactions on local PostgreSQL 16.2. The publisher loaded approved cases. A second transaction committed a content edit and reset the case to `UNREVIEWED`. The first published from its stale objects. A fresh reader saw `PUBLISHED`, an `UNREVIEWED` row and a stored digest that disagreed with the stored content. The later core checksum check protects target execution; publication has already produced an invalid state.
- **Expected.** Publication and the permitted mutations of a draft serialize. A committed version contains approved cases and a digest of exactly those cases.
- **Cause and sources.** Publication approves and hashes from the session's cached relationship. There is no shared transactional lock or equivalent optimistic precondition between draft mutation and publication. The ORM guard checks stored published status on flush. See [dataset service](../../backend/app/services/datasets.py), [ORM guard](../../backend/app/persistence/guards.py) and [database session configuration](../../backend/app/persistence/database.py).
- **Reproduce and tests.** Run [postgres_publication.py](repro/postgres_publication.py) using local PostgreSQL binaries. It brings up its own Unix-socket-only cluster. [Existing PostgreSQL tests](../../backend/tests/postgres/test_postgres.py) cover uniqueness, immutability and hash mismatch before calls. They do not cover this interleaving.
- **Acceptance.** Force edit-first and publish-first interleavings on PostgreSQL. Edit-first either leaves the case unreviewed in a draft or requires a new review before publication. Publish-first leaves the approved bytes and corresponding digest frozen and rejects the edit. Include add, delete and review paths in the same concurrency protocol. A fresh transaction must never find a published unreviewed case or a checksum mismatch from a valid service workflow.
- **Dependencies.** Coordinate with AUD-001. Keep published hash semantics described in AUD-012.
- **Evidence.** [Two-transaction baseline and commands](EVIDENCE.md#offline-reproduction).

## AUD-003 Blank non-refusals certify

- **High · Mandatory defect · R-06, R-08, R-A3.** Verified in the original run API and offline replay. On the frozen 45-case dataset, structurally valid responses with empty answer strings and expected refusal flags produced precision, recall, MRR and refusal correctness of 1.0. The unchanged release policy certified.
- **Expected.** An empty or whitespace-only non-refusal cannot stand for an answer. Preserve the explicitly supported semantics for a legitimate refusal.
- **Cause and sources.** [RAG schema](../../backend/app/plugins/rag/schemas.py) accepts an unrestricted answer string. The [connector](../../backend/app/plugins/rag/connector.py) validates only that schema, and [refusal scoring](../../backend/app/plugins/rag/checks.py) treats an explicit flag as authoritative.
- **Reproduce and tests.** Select `blank_answers_good_retrieval` in [rag_stress.py](repro/rag_stress.py). Extend [RAG connector tests](../../backend/tests/plugins/test_rag_connector.py) and [RAG check tests](../../backend/tests/plugins/test_rag_checks.py) around the same payload.
- **Acceptance.** Empty and whitespace-only non-refusals fail validation with a useful reason. The core records `ERROR` with evidence, and `rag-release` with zero error tolerance rejects the scenario. A nonempty answer and a valid refusal still take their documented paths. Keep semantic correctness separate from shape validation.
- **Dependencies.** None. See AUD-009 for incorrect, nonempty answers and AUD-010 for pooled refusal.
- **Evidence.** [Offline stress data](EVIDENCE.md#offline-reproduction).

## AUD-004 Repeated chunks get full slot precision

- **High · Metric limitation · R-A2, R-A5.** Verified. Repeating the same relevant chunk in all five positions gave q01 precision 1.0, recall 1.0 and RR 1.0. The frozen-set scenario certified at aggregate precision 1.0, recall .9853, MRR 1.0 and refusal 1.0. q23 retained recall .5 because the second document was absent. Repeats did not inflate unique-document recall.
- **Expected.** Exact duplicate contexts do not multiply the evidence for a case. Ranking rules make it clear how duplicated or conflicting IDs affect slots, cutoffs and scores.
- **Cause and sources.** [Top-k and precision](../../backend/app/plugins/rag/checks.py) count returned chunk slots by document label. The [response schema](../../backend/app/plugins/rag/schemas.py) permits duplicate `chunk_id` values.
- **Reproduce and tests.** Select `repeat_one_relevant_chunk` in [rag_stress.py](repro/rag_stress.py). Use [existing ranking tests](../../backend/tests/plugins/test_rag_checks.py) for distinct-chunk and missing-document controls.
- **Acceptance.** Define the policy for duplicate IDs at the validation or scoring boundary. Show with five exact repeats that the extra four slots contribute no independent credit. Test repeats before the cutoff, after the first hit, and conflicting content under one ID. Preserve unique-document recall for genuinely distinct documents and retain raw rank evidence. Document any result or policy version change.
- **Dependencies.** Agree on candidate and denominator semantics with AUD-005 and AUD-013. Chunk identity over time is AUD-014.
- **Evidence.** [q01 and q23 baseline scores](EVIDENCE.md#offline-reproduction).

## AUD-005 Right documents can supply the wrong passages

- **High · Metric limitation, conditional R-A2 shortfall · R-01, R-A2, R-A5.** Verified. The real q01 payroll/accommodation passage lacks the vacation entitlement, but returned alone it scores precision, recall and RR of 1.0. In q23, a wrong passage from each labeled document yields all three scores of 1.0. Two unsupported-passage controllers certified on the frozen set. The PDF gives a document-based illustration and leaves the precise definition of relevance open.
- **Expected.** A score advertised as measuring passage support distinguishes a supporting passage from an irrelevant section of the same document. If document membership is the intended metric, names, reasons and the release claim describe that proxy.
- **Cause and sources.** [RAG checks](../../backend/app/plugins/rag/checks.py) determine relevance by declared `doc_id` only. The [gold dataset](../../data/testsets/rag-policy-v1.jsonl) contains `relevant_doc_ids`. The recorded `chunk_id` and passage text are ignored by scoring. See [ADR 0006](../../docs/decisions/0006-option-a-corpus-and-relevance.md).
- **Reproduce and tests.** Run `irrelevant_chunks_from_relevant_docs`, `correct_answer_unsupported_same_doc` and the out-of-label control `correct_answer_unsupported_wrong_doc` in [rag_stress.py](repro/rag_stress.py). q01 and q23 use actual wrong passages. Other fixtures in the scenario intentionally attach unrelated synthetic text to matching document labels.
- **Acceptance.** Publish the unit of relevance for precision, recall and rank, including cutoff, denominator and duplicate treatment. If claiming evidence sufficiency, add adjudicated passage or span labels for a reviewed subset and separate scores for both wrong-segment cases, a positive support case, and q23 with only one supporting document. Keep the older result meaning recoverable when introducing new metrics or gates.
- **Dependencies.** AUD-004 and AUD-013 share rank semantics. A passage-level extension should address identity and versioning from AUD-014. AUD-009 concerns answer content separately.
- **Evidence.** [Stress reproduction](EVIDENCE.md#offline-reproduction) and [retrieval examples](AUDIT.md#retrieval-semantics-and-controlled-examples).

## AUD-006 Plugins can mutate hashed cases and stored observations

- **High · Mandatory defect · R-03, R-05, R-06, R-15.** Verified with a deterministic fixture plugin. A case check changed nested expected data and a nested observation value from 1 to 2. The subsequent check passed with the mutator selected and failed without it. The returned observation contained the altered value while the manifest still recorded the original case digest. The shipped RAG check set did not show this behavior.
- **Expected.** A plugin can compute a result without changing canonical case contents, the observation sent to persistence, or another check's inputs.
- **Cause and sources.** [Contracts](../../backend/app/core/contracts.py) use shallow Pydantic freezing and mutable nested dictionaries. The [orchestrator](../../backend/app/core/orchestrator.py) hashes then passes shared objects. [Run persistence](../../backend/app/services/runs.py) serializes those observations after checks execute.
- **Reproduce and tests.** Run [core.py](repro/core.py) with `--probe mutation`. Use [orchestrator evidence tests](../../backend/tests/unit/test_orchestrator.py) as normal controls.
- **Acceptance.** A case check and a run check attempting nested mutation cannot change the canonical observation, check inputs seen elsewhere, case digest or persisted evidence. Cover nested lists and dictionaries and retained caller references. If the contract prohibits mutation, report an ordinary check `ERROR` and preserve evidence. The sentinel check yields the same verdict with or without the mutator.
- **Dependencies.** None. Keep check isolation independent of the timeout work in AUD-015.
- **Evidence.** [Core baseline and commands](EVIDENCE.md#offline-reproduction).

## AUD-007 Non-finite gate bounds fail late

- **Medium · Mandatory defect · R-10.** Verified. The original probe constructed a `Gate` with NaN and certification raised `ValueError` during checksumming. The preserved local probe also loaded YAML bounds `.nan`, `.inf` and `-.inf` and observed the late error for each.
- **Expected.** Invalid thresholds fail configuration validation before the catalogue is served or a run begins. A valid policy keeps the same hash and semantics.
- **Cause and sources.** [Gate model](../../backend/app/core/certification.py) accepts non-finite float bounds and validates presence and ordering only. [Policy loading](../../backend/app/services/policies.py) trusts model validation. [Canonical hashing](../../backend/app/core/hashing.py) rejects non-finite JSON.
- **Reproduce and tests.** Run [core.py](repro/core.py) with `--probe policy`. Existing [policy integration tests](../../backend/tests/integration/test_policies.py) cover invalid YAML and valid checksums. [Unit certification tests](../../backend/tests/unit/test_certification.py) cover gate semantics.
- **Acceptance.** Direct model validation and file loading reject NaN and both infinities in either bound. The loader names the invalid policy file or gate in a safe configuration error. Valid release-policy hash, valid boundaries and persisted historical decisions remain unchanged.
- **Dependencies.** None.
- **Evidence.** [Core baseline and commands](EVIDENCE.md#offline-reproduction).

## AUD-008 Exact deployment revisions are missing

- **Medium · Optional enhancement · R-15, R-01, D-1.** Verified on the historical API metadata and by local source replay. The evaluator health, target health and historical run manifest expose semantic versions or settings but no immutable build IDs that identify both deployed revisions. The local dashboard build matched the deployed asset bytes. That equality does not identify either backend build.
- **Expected.** A run captures available immutable evaluator and target build identity at execution. Unknown or unsupported revisions remain explicit, including historical rows.
- **Cause and sources.** [Evaluator health](../../backend/app/api/main.py), [target health](../../applications/rag_demo/rag_demo/app.py), [core manifest](../../backend/app/core/orchestrator.py) and [run execution](../../backend/app/services/runs.py) omit build identities. See [deployment blueprint](../../render.yaml) for the service boundaries.
- **Reproduce and tests.** Run [provenance.py](repro/provenance.py) with `--expect-baseline` to show a synthetic deploy revision absent from both local healths and the manifest. Compare field names to [historical metadata](evidence/baseline.json). [Existing manifest tests](../../backend/tests/unit/test_orchestrator.py) verify versions and content hashes.
- **Acceptance.** With known fixture build revisions, observe the evaluator and first-party target identity in the run report and a durable manifest. Historical manifests still deserialize and report unknown accurately. For a generic target with no build ID, record absence without guessing. Identity fields are safe to expose, and the report distinguishes fixed-observation replay from fresh execution.
- **Dependencies.** AUD-014 for identifying corpus/chunker material beyond deploy revision. Audit verification of historical revisions remains unavailable under AUD-025.
- **Evidence.** [Historical metadata and reproducibility limits](EVIDENCE.md#historical-evidence).

## AUD-009 Semantic and grounding gaps in answers

- **Medium · Metric limitation · R-01, R-A2, R-A3.** Verified. False nonempty responses with good retrieval and expected refusal flags certified at 1.0 on all four measures. In both historical runs, q23 gave the vacation week without retrieving the vacation policy, omitted the shared-calendar step and omitted the separate week of team notice for extended remote work. The retrieved evidence supported manager approval timing. q23 received recall .5 and appeared as a failure while the aggregate recall gate passed.
- **Expected.** A release claim based on retrieval and refusal states those limits. If answer quality or grounding becomes a gate, it separately measures required answer facts and evidence support.
- **Cause and sources.** [RAG checks](../../backend/app/plugins/rag/checks.py) use labels and a refusal indicator rather than reference answers. The [q23 test case](../../data/testsets/rag-policy-v1.jsonl) expects multiple constraints. The [README](../../README.md) discloses the answer-scoring cut.
- **Reproduce and tests.** Run `incorrect_answers_good_retrieval` and both correct-answer unsupported-evidence scenarios in [rag_stress.py](repro/rag_stress.py). Inspect the summarized q23 findings and the repo's published corpus.
- **Acceptance.** State the scope of `CERTIFIED` in the report and README. If a separate ground-truth gate is approved, it distinguishes an unsupported correct answer, a wrong answer with good evidence, and a complete supported answer. Preserve RAG checks as plugin behavior.
- **Dependencies.** AUD-005 for passage support and AUD-003 for shape validation. No evidence establishes a required semantic judge.
- **Evidence.** [Historical q23 and controls](AUDIT.md#published-results-and-independent-replay).

## AUD-010 Pooled refusal hides unanswerable misses

- **Medium · Metric limitation · R-A3, R-16.** Verified. Answering two of 11 unanswerable questions still met the .95 pooled gate at 43/45, about .9556. The unanswerable-only result was 9/11. The historical certified run measured 45/45 pooled and 11/11 unanswerable.
- **Expected.** Expose the two failure modes and their denominators. Any unanswerable-only release threshold is a deliberate, versioned policy choice.
- **Cause and sources.** [Refusal correctness](../../backend/app/plugins/rag/checks.py) pools answerable non-refusals and unanswerable refusals. The [release policy](../../configs/policies/rag-release.yaml) gates that pooled rate.
- **Reproduce and tests.** Run `two_unanswerables_answered`, `always_answering` and `always_refusing` in [rag_stress.py](repro/rag_stress.py). [Policy tests](../../backend/tests/integration/test_policies.py) explicitly pin the two-miss behavior.
- **Acceptance.** Reports label pooled results as pooled and disclose separate denominators. If split metrics are added, 43/45, 34/34 and 9/11 remain distinguishable with Wilson intervals and correct N/A and error behavior. Introduce any new threshold with a named policy revision.
- **Dependencies.** AUD-003 for valid answer signals. Align interpretation with AUD-016.
- **Evidence.** [Statistical interpretation](AUDIT.md#statistical-interpretation) and [baseline counts](evidence/baseline.json).

## AUD-011 Shared identity and latest-state review audit trail

- **Low · Optional enhancement · R-04, D-4.** The stored case evidence and source verify that the current API stamps a caller-supplied name and replaces the latest decision on a draft. Published versions retain review metadata. The actual person and review process are **claimed only** from stored notes and project records.
- **Expected.** The evidence identifies the trust model. Per-user authenticated attribution or a review event ledger is needed only if stronger assurance is requested.
- **Cause and sources.** See [operator access](../../backend/app/api/main.py), [review payload](../../backend/app/api/datasets.py), [case data model](../../backend/app/persistence/models.py) and [ADR 0005](../../docs/decisions/0005-review-rules.md).
- **Reproduce and tests.** Compare two authorized review decisions on a synthetic draft and read the current case. Use [dataset lifecycle tests](../../backend/tests/integration/test_dataset_lifecycle.py) for published snapshots and review-clearing behavior.
- **Acceptance.** Explain who can set review names, which state persists and what that proves. If stronger attribution is in scope, an authenticated review identity cannot be replaced by an arbitrary body value and the audit history retains the required decision sequence.
- **Dependencies.** AUD-001 binds content to an approval. AUD-022 covers authentic human submission evidence.
- **Evidence.** [Sanitized review counts and case keys](evidence/baseline.json).

## AUD-012 Hash and ORM guard assume a trusted database writer

- **Low · Optional enhancement · R-03, R-04, R-05.** Verified with a privileged local metadata-only edit. Change of review status left the content digest valid and the run loader accepted the retrieved cases. The repo does detect a raw content alteration if the stored digest remains unchanged. Protection for already-written run records is a source-level limit.
- **Expected.** Document the database trust boundary and keep canonical case hashes stable. Any stronger integrity guarantee must explicitly cover review and run records.
- **Cause and sources.** [ORM guards](../../backend/app/persistence/guards.py) are not SQL privileges. [Case hashing](../../backend/app/core/hashing.py) intentionally excludes review metadata and [run loading](../../backend/app/services/datasets.py) checks publication and content digest, not database-writer identity.
- **Reproduce and tests.** Inspect `privileged_db_control` in the [baseline](evidence/baseline.json). [Lifecycle tests](../../backend/tests/integration/test_dataset_lifecycle.py) and [PostgreSQL tests](../../backend/tests/postgres/test_postgres.py) cover unmodified hash versus altered case bytes. Source inspection is enough for the scope distinction.
- **Acceptance.** Explicitly distinguish content integrity, ORM protection and authorized database administrators. If separately approved, add a control that fails closed for inconsistent review metadata without making timestamps part of the content hash.
- **Dependencies.** AUD-002 is the normal-API concurrency defect; fixing privileged-writer tamper resistance does not resolve it.
- **Evidence.** [Review integrity](AUDIT.md#review-and-publication-integrity).

## AUD-013 Returned-count precision uses a variable denominator

- **Medium · Metric limitation · R-A2.** Verified. With configured k=5, one relevant returned row alone scores 1.0. The same hit plus four unrelated rows at rank 5 scores .20 with RR .20 and single-document recall 1.0.
- **Expected.** Name the denominator and show how short responses are treated. The policy has an explicit position on coverage, cutoff and precision at k.
- **Cause and sources.** [ContextPrecisionAtK](../../backend/app/plugins/rag/checks.py) divides by the returned top-k length. The discussion in [ADR 0006](../../docs/decisions/0006-option-a-corpus-and-relevance.md) needs that condition.
- **Reproduce and tests.** Compare q01 in `functioning_oracle` and `rank_k` with [rag_stress.py](repro/rag_stress.py). [Precision tests](../../backend/tests/plugins/test_rag_checks.py) cover no contexts and cutoff.
- **Acceptance.** Document and test 0, 1 and at least k returns. If the policy switches to fixed k, preserve earlier score interpretation and version the affected policy or metric. Keep case reasons explicit about the number returned.
- **Dependencies.** Coordinate with AUD-004 and AUD-005.
- **Evidence.** [Anchor score comparisons](evidence/baseline.json).

## AUD-014 Ordinal chunk IDs and incomplete aggregate check

- **Medium · Metric limitation · R-15, R-A2.** Verified. The same input and chunker reproduced all 254 IDs on two Python versions on one machine. Reordering documents preserved retrieval for all 45 queries. Rechunking at 60/10 changed text for 242 shared IDs. Prepending a section reused a prior ID for different text. The loader checks each listed file digest and health echoes the aggregate declared in the manifest. Another physical host was unavailable.
- **Expected.** Chunk identity is scoped to the content and chunker build. Corpus metadata distinguishes a verified digest from a declared one.
- **Cause and sources.** [Corpus loader and chunker](../../applications/rag_demo/rag_demo/corpus.py) use document ID plus ordinal and read the manifest value for the reported aggregate. [Bot metadata](../../applications/rag_demo/rag_demo/app.py) omits chunker build identity.
- **Reproduce and tests.** Run [chunk_identity.py](repro/chunk_identity.py). The [testset integrity suite](../../backend/tests/data/test_rag_testset.py) verifies checked-in references.
- **Acceptance.** Define stable chunk IDs within a version and prevent conflating different bytes under the same identifier across versions if used for gold labels. If claiming the aggregate is verified at startup, independently compute it and reject a mismatch. Test reorder, same settings, changed settings, and changed content.
- **Dependencies.** AUD-008 and any passage labels added under AUD-005.
- **Evidence.** [Chunk evidence](AUDIT.md#chunk-identity) and [sanitized probe results](evidence/baseline.json).

## AUD-015 Waits inside checks ignore the connector timeout

- **Medium · Optional enhancement · R-05, R-08.** Verified. A sleeping check outlived the configured connector limit and the probe's outer watchdog cancelled the run. Connector timeout and exception-isolation tests passed independently. The observed guarantee applies to connector calls.
- **Expected.** A stated check timeout policy has defined behavior for a waiting check. If the prototype assumes trusted terminating checks, document the assumption.
- **Cause and sources.** [Orchestrator](../../backend/app/core/orchestrator.py) applies `wait_for` to connector execution and awaits case and run checks directly.
- **Reproduce and tests.** Run [core.py](repro/core.py) with `--probe timeout`. Compare the existing connector timeout and crashing-check tests in [orchestrator tests](../../backend/tests/unit/test_orchestrator.py).
- **Acceptance.** If adopted, a bounded check budget produces a check error with a reason and leaves unaffected checks intact. Test both scopes and a distinguishable connector timeout. Otherwise preserve the explicit scope of `timeout_s`.
- **Dependencies.** None.
- **Evidence.** [Local timeout probe](EVIDENCE.md#offline-reproduction).

## AUD-016 Limited statistical and fresh-run guarantees

- **Low · Metric limitation · R-15, R-16.** Verified by replay. Pooled Wilson for 45/45 is approximately [.9213, 1]. The 11/11 subgroup is [.7412, 1]. Borderline flags are advisory. Reapplying deterministic checks to fixed observations replays correctly. The curated single-corpus sample, correlated questions and reuse for tuning limit generalization. Fresh LLM calls and latency can vary.
- **Expected.** Explain units, denominators, eligibility, low-confidence method and distinction between a replay and a new target call. Confidence intervals describe this sample under assumptions.
- **Cause and sources.** [Aggregation](../../backend/app/core/aggregation.py), [certification](../../backend/app/core/certification.py), [frozen dataset](../../data/testsets/rag-policy-v1.jsonl) and the deployment setup define the sample and gate behavior.
- **Reproduce and tests.** Review the [interval calculations](AUDIT.md#statistical-interpretation) and results in [baseline.json](evidence/baseline.json). Run the existing deterministic and interval tests in [core units](../../backend/tests/unit).
- **Acceptance.** Preserve Wilson at 0% and 100%, zero-width suppression, and evidence rules. Document the tuned hold-in dataset, variability and point-gate semantics. Use a separately reviewed set only if claiming independent generalization.
- **Dependencies.** AUD-010 for subgroup reporting and AUD-008 for revision provenance.
- **Evidence.** [Historical summary](EVIDENCE.md#historical-evidence).

## AUD-017 Historical pass and fail are from different eras

- **Low · Optional enhancement · S-1, R-10, D-6.** Verified. The published pass used core 0.2.0 and the current .40/.90/.85/.95 thresholds with a 5,000 ms limit. The rejected run used core 0.1.0, .30/.80/.70/.85 and 2,000 ms and failed latency. The live list contained current-policy passes and illustrative failures. The README disclosed that distinction. The audit's local suite provides a same-policy comparison.
- **Expected.** Examples preserve policy and core context. A demonstration of a controlled regression uses the same dataset, evaluator and policy.
- **Cause and sources.** The rejected example predates the current policy. See [README examples](../../README.md), [release policy](../../configs/policies/rag-release.yaml) and [ADR 0010](../../docs/decisions/0010-release-policy.md).
- **Reproduce and tests.** Compare both sanitized snapshots in [baseline.json](evidence/baseline.json). The oracle and always-answering cases in [rag_stress.py](repro/rag_stress.py) give a local pass and fail with identical checksums.
- **Acceptance.** Preserve historical labels and add a reproducible current-policy pass/fail demo if desired. S-1's two example outcomes already exist. A new production run requires separate authorization.
- **Dependencies.** AUD-008 for stronger build identity. AUD-024 for the live demo milestone.
- **Evidence.** [Historical replay and local controls](EVIDENCE.md#historical-evidence).

## AUD-018 Warm latency excludes startup and run interruptions

- **Medium · Optional enhancement · R-05, R-09, R-10.** Verified through source and historical warm-up metadata. Warm-up runs before timing. The summary retains duration, final outcome and attempt count. Connector p50/p95 include successful calls only. Below-500 warm-up status stops retries and does not prove readiness. Historical error-heavy entries were consistent with startup failures. Their network cause and production database suspend behavior were **claimed only**. Interrupted runs retain no completed partial results.
- **Expected.** Distinguish warm steady-state latency, failed calls and end-to-end availability. Interrupted work is visible and cannot certify.
- **Cause and sources.** [Run service](../../backend/app/services/runs.py) owns warm-up and restart recovery. [Aggregation](../../backend/app/core/aggregation.py) calculates successful-call timings. [ADR 0008](../../docs/decisions/0008-hosting.md) and [ADR 0009](../../docs/decisions/0009-runs-and-api.md) explain the single-process trade-off.
- **Reproduce and tests.** Run `intermittent_failures` and `malformed` in [rag_stress.py](repro/rag_stress.py). See warm-up/recovery cases in [run service tests](../../backend/tests/integration/test_runs.py) and [PostgreSQL tests](../../backend/tests/postgres/test_postgres.py).
- **Acceptance.** Documentation and the report label warm successful-call latency and final warm-up summary. Tests cover unsuccessful warm-up followed by explicit errors, an interrupted run with no certification, and a successful warm run. If availability or multi-worker operation enters scope, define separate budgets and recovery requirements first.
- **Dependencies.** AUD-021 corrects contradictory documentation. AUD-025 covers cloud evidence.
- **Evidence.** [Deployment audit](AUDIT.md#deployment-and-provenance).

## AUD-019 Supplied corpus availability and approval are unverified

- **Medium · External blocker · R-A1, D-2.** Verified that all 38 vendored Markdown files, their SHA-256 records and the CC0 license match the pinned public Clef source. The PDF instead describes a supplied synthetic corpus. Whether it was unavailable or the substitution was approved is **claimed only** or **unavailable**, respectively. A separate one-document manifest loaded and answered through the existing bot.
- **Expected.** Disclose the substitution and its rationale. If the supplied corpus is required and becomes available, import it, recalculate case labels and review it before publishing.
- **Cause and sources.** [Corpus manifest](../../data/corpus/clef-handbook/manifest.json), [ADR 0006](../../docs/decisions/0006-option-a-corpus-and-relevance.md) and [technical document](../../docs/TECHNICAL.md).
- **Reproduce and tests.** Review the [corpus audit](AUDIT.md#corpus-and-dataset) and [baseline provenance counts](evidence/baseline.json). Run [chunk_identity.py](repro/chunk_identity.py) or [dataset integrity tests](../../backend/tests/data/test_rag_testset.py). The original assignment PDF is separately held.
- **Acceptance.** Reviewer clarification is recorded if available. Otherwise retain a documented assumption and exact public-source provenance. Any replacement dataset version records the selected corpus and has reviewed cases.
- **Dependencies.** AUD-026 for scope interpretation. AUD-014 for corpus identity.
- **Evidence.** [Corpus evidence and exclusions](EVIDENCE.md#historical-evidence).

## AUD-020 Run-level evidence lacks clickable observation navigation

- **Low · Optional enhancement · R-02, R-06, R-12.** Verified in the independent fourth-pattern audit. A run-level failure had `observations:*`, a reason and result evidence. The API emitted a null observation URL and the dashboard labels the row “whole run” without a link. Case-level RAG drill-down exists. Non-RAG raw case JSON remains inspectable.
- **Expected.** A failing run-level aggregate can direct a reviewer to its relevant observations if generic report navigation is part of the claim.
- **Cause and sources.** [Run API](../../backend/app/api/runs.py) only constructs a case-specific URL. [Report page](../../frontend/src/pages/RunReportPage.tsx) treats null as a non-clickable aggregate row. [Case page](../../frontend/src/pages/CaseEvidencePage.tsx) has a generic raw view and RAG-specific presentation.
- **Reproduce and tests.** Inspect the fourth-pattern run-level failing result in [baseline.json](evidence/baseline.json). [Classifier integration](../../backend/tests/integration/test_classifier_plugin.py) provides a reusable run-check case. [Frontend tests](../../frontend/src/test/pages.test.tsx) cover the ordinary RAG path.
- **Acceptance.** If improving the generic dashboard, link to the evidence for a failing run check with no case ID in at most two clicks. Keep case-level RAG links working without a plugin-specific change in the core.
- **Dependencies.** AUD-006 establishes canonical evidence integrity. AUD-024 covers live browser verification.
- **Evidence.** [Fourth-pattern evidence](EVIDENCE.md#fourth-pattern).

## AUD-021 Documentation diverges from the observed dataset and service

- **Low · Mandatory defect in the submission evidence · D-2, R-04, R-05, R-09.** Verified. The frozen file has only one multi-document case. The historical task text counts three. Warm-up retains a final summary and attempt count, so wording that implies it keeps every attempt is inaccurate. Interruption discards unfinished results, while an earlier ADR passage says interrupted cases are recorded as errors.
- **Expected.** Current product behavior and historical notes are distinguishable. Current stats and incident handling agree with the audited behavior.
- **Cause and sources.** Stale wording in [tasks](../../docs/TASKS.md), [architecture](../../docs/ARCHITECTURE.md) and [ADR 0008](../../docs/decisions/0008-hosting.md) survived implementation changes.
- **Reproduce and tests.** Count multi-document metadata in the [JSONL](../../data/testsets/rag-policy-v1.jsonl). Compare `_warm_up` and `recover_interrupted_runs` in [run service](../../backend/app/services/runs.py) and their integration tests.
- **Acceptance.** Describe one multi-document case, the warm-up summary fields, and interrupted runs with no results/decision, while preserving clearly labeled historical rationale.
- **Dependencies.** Coordinate current wording with AUD-018.
- **Evidence.** [Sanitized counts and warm-up metadata](evidence/baseline.json).

## AUD-022 AI log and reflection need authentic owner completion

- **Medium · Mandatory defect for submission completeness · D-4, D-5.** Verified in the source. The AI log meets the topics and nine-prompt digest count, but human-review lines remain placeholders and a template entry remains. Reflection §1 contains three alternative drafts and §§2–3 request the owner's wording. Authorship, independently witnessed review and full transcript context are **claimed only** or **unavailable**.
- **Expected.** One genuine reflection and evidence-backed descriptions of human decisions. Leave unsupported accounts identified as such.
- **Cause and sources.** [AI_LOG.md](../../AI_LOG.md), especially P-1–P-7, P-9, P-10, P-12 and P-n, and [reflection](../../docs/REFLECTION.md) are working drafts. W-3, W-7/W-18 and W-14 have corroborating changes or tests.
- **Reproduce and tests.** Inspect the “Human review” entries and reflection headings. No code regression is applicable. Compare W-14 to the Git delta between `3bc5395` and `6f392c7`, and W-7 to the uncertainty tests.
- **Acceptance.** Keep one concept, give the required short answers in the owner's voice, remove template text, and replace placeholders only when the owner can substantiate the decisions.
- **Dependencies.** Owner input. AUD-011 concerns API attribution and AUD-024 concerns demonstration.
- **Evidence.** [Interview evidence assessment](INTERVIEW.md#ai-usage-evidence).

## AUD-023 Open reads assume safe target data and error text

- **Medium · Optional enhancement · R-01, R-05, R-06.** Verified by source inspection. Findings from the original audit include public report/evidence reads, arbitrary target response extras kept as raw payload and some exception text surfaced with results. The supplied evidence did not establish an actual secret disclosure. A narrow scan found no candidate committed key patterns.
- **Expected.** Public demonstration reads contain public or synthetic material only. If private target integrations are added, define authorized access and any public redaction separately from canonical persistence.
- **Cause and sources.** [API access](../../backend/app/api/main.py), [run routes](../../backend/app/api/runs.py), [RAG connector](../../backend/app/plugins/rag/connector.py) and [error serialization](../../backend/app/core/orchestrator.py). Current credential controls constrain config keys and token routing, with a broader trust boundary on payloads.
- **Reproduce and tests.** Read the safe, synthetic responses in [rag_stress.py](repro/rag_stress.py) and trace the record/render path. Use [connector tests](../../backend/tests/plugins/test_rag_connector.py) and [API tests](../../backend/tests/api/test_api.py) to see existing credential protections. No live target, credentials or private data are needed.
- **Acceptance.** Document the current public-data constraint. If widening scope, use synthetic sentinels to verify authorized raw evidence access and appropriate sanitization of public payloads and error output.
- **Dependencies.** AUD-006 for immutable audit evidence and AUD-008 for allowlisted public provenance fields.
- **Evidence.** [Audit verification limits](AUDIT.md#verification-history-and-ai-workflow).

## AUD-024 Live browser and reviewer access remain unverified

- **Low · External blocker · R-12, S-1, D-6.** Verified historical GET accessibility, local dashboard tests and byte-identical built assets. The independent audit could not run a live browser walkthrough, confirm invited reviewer permissions or witness the required interview.
- **Expected.** An authenticated reviewer can access the repository, open the deployed dashboard and drill into a failed case and its cause. The owner can present the required live demonstration.
- **Cause and sources.** External reviewer access and demo scheduling were outside the independent audit. [README setup](../../README.md) and [dashboard tests](../../frontend/src/test/pages.test.tsx) provide preparation.
- **Reproduce and tests.** Run the local dashboard suite and use the evidence fixture. For final closure, use a permitted browser and confirm the invited reviewer can access the repository. Do not infer browser success from HTTP status.
- **Acceptance.** Record a successful reviewer access check and a two-click demonstration. Mark the 45-minute walkthrough complete only after it takes place.
- **Dependencies.** External reviewers and permitted browser. AUD-017 can improve same-policy demo evidence and AUD-020 covers generic run-level navigation.
- **Evidence.** [Historical deployment limits](EVIDENCE.md#historical-evidence).

## AUD-025 Historical deployment claims cannot be fully attested

- **Low · External blocker · R-01, R-15, D-1.** The audit verified HTTP reachability, historical response shape and local PostgreSQL 16.2 tests. Exact historical evaluator and bot deployments, actual free-plan allocation, exact backend region, production Neon version/location and production PostgreSQL integration test history were **unavailable** or **claimed only**. A chunk fingerprint on a second physical host was **unavailable**.
- **Expected.** Keep configured settings, live observations and provider/account records distinct. Exact historical evidence remains unknown unless a reliable record is supplied.
- **Cause and sources.** [Blueprint](../../render.yaml), [deployment instructions](../../docs/DEPLOYMENT.md) and [historical report summaries](evidence/baseline.json) cover different kinds of evidence.
- **Reproduce and tests.** Run local PostgreSQL and provenance checks. Refer any attestation of provider data to the project owner using authorized, redacted records.
- **Acceptance.** Any further claim includes its timestamp and a suitable sanitized record. Keep unavailable items marked unknown. A smoke response alone does not establish a historical deployment identity.
- **Dependencies.** AUD-008 adds prospective provenance. AUD-014 scopes chunk identity. This blocker does not prevent either local remediation.
- **Evidence.** [Verified and unavailable evidence](EVIDENCE.md#historical-evidence).

## AUD-026 Assignment scope contains conflicting wording

- **Medium · External blocker · D-1, D-2, R-B1–R-B5, R-C1–R-C5.** Verified against the assignment PDF. Page 1 asks to evaluate all three patterns in depth and page 2's mandatory prototype calls for the core plus one option. The implementation covers Option A and a partial classifier extension. Under the broader reading all B work and major C features are missing. The recruiter interpretation was **unavailable**.
- **Expected.** An explicit, defensible reading of the scope and a candid statement of what the stricter reading would require.
- **Cause and sources.** Assignment wording and the design choice in [ADR 0004](../../docs/decisions/0004-scope-option-a-plus-minimal-plugin.md). The [classifier extension](../../backend/app/plugins/classifier) demonstrates a different pattern with case and run checks.
- **Reproduce and tests.** Compare pages 1–2 of the source PDF and the requirement mapping in [AUDIT.md](AUDIT.md#assignment-and-scope). Inspect commit `aa71020` and the [classifier tests](../../backend/tests/integration/test_classifier_plugin.py).
- **Acceptance.** Keep the assumption and omitted features explicit. Obtain clarification if possible before allocating more work to B or C. Avoid claiming that an extensibility example implements all C deliverables.
- **Dependencies.** Recruiter clarification. AUD-019 records the separate corpus ambiguity.
- **Evidence.** [Requirement assessment](AUDIT.md#assignment-and-scope).

## AUD-027 AI harness and test assurance have boundaries

- **Low · Optional enhancement · R-02, R-13, D-4.** Verified by source and independent test run. The harness names a published fixture path that differs from the real testset path. Static architecture tests cover import boundaries without sandboxing plugin behavior. The mutation run caught 79 planted changes. One failure was a circular import at collection, and untouched stale review and wrong-answer examples still passed existing tests.
- **Expected.** Clearly state which guarantees have enforcement. A regression criterion should target the threatened behavior.
- **Cause and sources.** [Claude instructions](../../CLAUDE.md), [.claude hooks](../../.claude/hooks), [architecture tests](../../backend/tests/architecture/test_import_boundaries.py) and [mutation runner](../../scripts/mutation_check.py). Prior third-party review coverage remained partly **claimed only**.
- **Reproduce and tests.** Compare paths in the hook with the frozen test set. Run the existing architecture suite and the mutation runner in a disposable copy. The latter temporarily changes source files.
- **Acceptance.** Correct path coverage if relying on the hook. Keep a separate outcome for test-collection failures when reporting mutation results. Close core, review, and scoring gaps with focused behavioral regressions.
- **Dependencies.** AUD-006 and AUD-022. Findings AUD-001–AUD-007 supply candidate regressions.
- **Evidence.** [Historical verification summary](AUDIT.md#verification-history-and-ai-workflow).
