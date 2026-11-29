# Audit evidence and offline reproduction

**Audited commit** `a9ea4c72e237a16f88514762f1f8fd70c0807d0d` · **29 November 2026 IST**

[Audit](AUDIT.md) preserves the historical conclusions. [Findings](FINDINGS.md) defines acceptance criteria and dependencies. [Interview brief](INTERVIEW.md) preserves the claims and decision register. The [baseline](evidence/baseline.json) is an allowlisted projection of historical results, without original exports, absolute host paths or production identifiers.

## Offline reproduction

Run these commands from the repository root. Use the Python environment from the repo's `make setup`. For an isolated checkout at the audited commit, copy only this audit directory into that checkout or use an absolute path to its probe scripts while running from that checkout's root. These scripts use in-memory SQLite, local fixtures, mock transport and a new local PostgreSQL cluster. They do not require keys, a running deployed service or a configured database URL.

```sh
backend/.venv/bin/python .plans/audit/repro/review.py
backend/.venv/bin/python .plans/audit/repro/postgres_publication.py --pg-bin /path/to/local/postgres/bin
backend/.venv/bin/python .plans/audit/repro/rag_stress.py --expect-baseline
backend/.venv/bin/python .plans/audit/repro/core.py --probe mutation
backend/.venv/bin/python .plans/audit/repro/core.py --probe policy
backend/.venv/bin/python .plans/audit/repro/core.py --probe timeout
backend/.venv/bin/python .plans/audit/repro/provenance.py --expect-baseline
backend/.venv/bin/python .plans/audit/repro/chunk_identity.py
```

The PostgreSQL probe needs `initdb` and `pg_ctl` from a local installation and a non-root account. It creates a fresh directory and a Unix-socket-only server, sets a bounded lock wait through the statement timeout, and stops it on exit. It consumes no databases or connection strings from the environment. It reproduces the service interleaving using ordinary synthetic draft operations. The results below refer to the audit's local PostgreSQL 16.2, not production.

| Probe | Finding | Audited output and how to use on a repair |
|---|---|---|
| [review.py](repro/review.py) | AUD-001 | Old review returns HTTP 200 after an edit and the edited draft publishes. With `--expect fixed`, the stale review must return 409 or 412, publication remains blocked, and a fresh review still succeeds. For a revision field, add `--revision-field FIELD` and, if needed, `--response-field FIELD`. Adapt the small request helper if the new public contract uses headers or a nested revision. Keep both views and the fresh-review control. |
| [postgres_publication.py](repro/postgres_publication.py) | AUD-002 | A fresh reader sees `PUBLISHED`, `UNREVIEWED`, and `checksums_match=false`. With `--expect fixed`, the same edit-first sequence expects a draft, unreviewed row and no published checksum. If the repair intentionally blocks the reader or writer earlier, synchronize the two real transactions at the revised boundary and test both orders. |
| [rag_stress.py](repro/rag_stress.py) | AUD-003, AUD-004, AUD-005, AUD-009, AUD-010, AUD-013, AUD-017, AUD-018 | The audit used the real run API with a mock transport and frozen case content. The durable runner calls the real connector, orchestrator and certification directly, so review-API changes do not block metrics work. Print all outcomes without `--expect-baseline` or select one with `--scenario NAME`. Keep the original policy unchanged when checking a defect. Use `--policy NAME` only for an explicitly versioned follow-up. Compare named gate failures, scenario decisions, and q01/q23 scores with the baseline. |
| [core.py](repro/core.py) | AUD-006, AUD-007, AUD-015 | Nested mutation changes the observation from 1 to 2 and flips a later verdict. Non-finite YAML fails late. Waiting checks outlive the connector budget. Use `--expect fixed` for a mutation or policy fix. Use the timeout fixed mode only if implementing a bounded check contract compatible with the probe's watchdog. |
| [provenance.py](repro/provenance.py) | AUD-008, AUD-025 | Both local healths and the core manifest omit the synthetic build revision. Without `--expect-baseline`, the probe prints field names and presence flags for comparison. On a repaired implementation add an integration test that captures target and evaluator identities separately in a persisted run. The local probe exercises a synthetic deploy value and cannot prove historical build identity. |
| [chunk_identity.py](repro/chunk_identity.py) | AUD-005, AUD-014, AUD-019 | Stable under reordered documents with the same parser, while unchanged IDs can identify changed text after rechunking. The script characterizes the audited chunker. Preserve the invariant tests if changing identity semantics and update any transitional fixture assertions separately. |

The handoff reran these six scripts on the audited code, including all 14 RAG scenarios and all three core probes. It also reran `make test` in the isolated audited checkout. Backend output was `361 passed, 9 skipped, 1 warning` and bot output was `55 passed, 1 warning`. The prior independent audit separately observed `9 passed, 1 warning` on local PostgreSQL 16.2, 16 dashboard tests, nine architecture tests for the fourth-pattern experiment, successful build and lint, and `79/79 caught; survivors: none` in the mutation runner. The mutation result includes a circular-import collection failure. The standalone publication probe was rerun for this handoff, independently of the historical nine-test suite.

## Historical evidence

- **Assignment.** The original audit read the three-page PDF, independently checked the tracked requirements and recorded the source digest `3fcb0cbc2c2ba9bd3bc98903c564a96493622ffb626ff00d49207866b69bdb5c`. The brief itself and its generated extraction are excluded. Compare [requirements](../../docs/REQUIREMENTS.md), the scope section of [the audit](AUDIT.md#assignment-and-scope), and AUD-019/AUD-026.
- **Git and corpus.** Authenticated GitHub CLI agreed with the audited local and remote revision and confirmed green CI at that revision and `777076a`. Of the 38 vendored documents, all 38 matched upstream bytes and manifest hashes. The CC0 license matched. The checked-in manifest and pinned upstream references support a fresh comparison. [Corpus manifest](../../data/corpus/clef-handbook/manifest.json)
- **Dataset and approvals.** The case content in the published snapshot and the tracked JSONL independently matched the same SHA-256. All 45 cases had a latest recorded approval. Six notes corresponded to Git changes in q09, q19, q20, q24, q25 and q27. Repo authors can inspect `git diff 3bc5395 6f392c7 -- data/testsets/rag-policy-v1.jsonl`. The approval values in the API corroborate the latest state. The person's review process remains claimed only by the project records. [Projection](evidence/baseline.json) · [Tracked test set](../../data/testsets/rag-policy-v1.jsonl)
- **Live reports and deployment.** The original audit used read-only HTTP and rederived 360 individual check verdicts/scores, 90 observation links, aggregate values, uncertainty and both certification decisions. `certified-run` is the 0.2.0 current-policy example. `historical-rejected-run` is the 0.1.0 illustrative-policy example. Historical aliases, score values, gate bounds, response field names and q23's public-corpus chunk identifiers are in the [baseline](evidence/baseline.json). These aggregates are sufficient for discussion and numeric comparison. Case-by-case historical replay needs the original separately held evidence, which was intentionally excluded.
- **Claimed only or unavailable.** Recruiter clarification, exact evaluator and target Git revisions, cloud plan and region attestations, production PostgreSQL version/test history, second-machine chunk comparison, browser walkthrough, reviewer access and interview attendance remain outside verified evidence. Local test results and configured deployment settings are documented separately. [Limits](AUDIT.md#evidence-limits)

## Fourth pattern

The original audit added a synthetic invoice extraction connector, a per-case exact check, a run-level absolute error check, and an invoice policy in an isolated checkout. Production app source changes were limited to that plugin and its registration. The good fixture had exit 0. The changed fixture had exit 1, 50% exact and mean absolute error 100. The generic APIs and stored results included case observations and a run-level reference of `observations:*`. The run-level row had no observation URL. A minimal classifier plugin was already in the audited repo. It gives a maintained fixture for testing the same run-check surface. [Sanitized result](evidence/baseline.json) · [Classifier integration](../../backend/tests/integration/test_classifier_plugin.py) · [Registry](../../backend/app/plugins/__init__.py)

## Privacy and excluded material

The report was screened in staging before copying. The handoff retains the full audited project commit, public source references and case keys, aggregate metrics and statuses, source locations, stand-alone synthetic inputs and test summaries. It replaces production run and dataset IDs with aliases and removes personal names, internal console/CI links and service URLs. No original API JSON, case payload, request log, dashboard bundle, database, database connection string, environment file, raw AI conversation, credential, cached dependency, source PDF, generated image, or unfiltered log was copied. The original archive remained in its existing local location. This repo contains the screened handoff needed for remediation.
