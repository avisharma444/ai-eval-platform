# Architecture

A modular monolith: one FastAPI backend with clear internal modules, one
PostgreSQL database, one React frontend, one CLI (`ai-eval`). No queues, workers or
microservices (see `decisions/0001-modular-monolith.md`).

The constraint that shapes everything else: **the evaluation core does not know
what a RAG bot, a chatbot or a classifier is.** It knows test cases,
observations, checks, check results, metrics, policies and decisions.
Application knowledge lives in plugins.

## Layers

```
            ┌──────────────── frontend (React) ──── CLI (ai-eval) ─────────────┐
            │                                                                  │
            ▼                                                                  ▼
  api/        FastAPI routes, request/response schemas            (generic: /runs, /datasets, ...)
  services/   use cases: datasets lifecycle, runs, certification, reports
  persistence/ SQLAlchemy models + repositories (observations, results, decisions stored separately)
  ───────────────────────────── depends on ─────────────────────────────────────
  core/       contracts · registry · orchestrator · aggregation · certification · hashing
  ═══════════════════════ core ends here; plugins begin ═══════════════════════
  plugins/    rag/ (A)   conversation/ (B)   classifier/ (C)   each: connector + checks
                 │
                 ▼  HTTP
  applications/  demo targets we evaluate (e.g. the RAG bot). Evaluated exactly like
                 a third party's service would be.
```

Dependency direction is one-way: `plugins → core`, `services → core`,
`api → services`. The core imports only the standard library and Pydantic.
`backend/tests/architecture/test_import_boundaries.py` fails the build otherwise.

## Flow of one evaluation run

```
RunSpec (plugin, connector, checks, cases, dataset checksum, seed)
   │ 1. validate: cases non-empty, unique ids, checksum matches, plugin/connector/checks registered
   ▼
Connector.execute(case)  ── per case, bounded concurrency, timeout; core measures latency
   │ 2. exception / timeout / malformed output → Observation(error=...)
   ▼
Observation (raw payload, latency_ms, error)          ← stored as-is, never mixed with results
   │ 3. case-level checks per observation; failed observation → ERROR without calling the check
   │ 4. run-level checks over all observations
   ▼
CheckResult (verdict, score?, interval?, reason, evidence, observation_ref)
   │ 5. aggregation (generic): per-check metric + latency p50/p95, intervals (Wilson / bootstrap)
   ▼
MetricResult (value?, interval?, counts, pass_rate, error_rate, low_confidence, notes)
   │ 6. certification (separate engine; consumes metrics + policy only)
   ▼
CertificationDecision (CERTIFIED / NOT_CERTIFIED, per-gate results, reasons)  → exit code 0 / 1
```

The orchestrator owns execution and error isolation. It does not define any
metric. The certification engine does not know what any metric means.

## Core contracts (`backend/app/core/contracts.py`)

| Type | Purpose |
|------|---------|
| `TestCase` | `id`, `input: dict`, `expected: dict \| None`, `metadata: dict`. Plugin-defined shapes live inside the dicts. |
| `ConnectorOutput` | What a connector returns: `payload: dict`, `metadata: dict`. |
| `Observation` | Built by the core around the connector call: `case_id`, `payload \| None`, `latency_ms`, `error \| None`, `metadata`. |
| `CheckResult` | `check_id`, `case_id \| None`, `verdict`, `score \| None`, `interval \| None`, `reason`, `evidence`, `observation_ref`. N/A and ERROR cannot carry a score; reason must be non-empty. |
| `Connector` | `id`, `version`, `async execute(case, config) -> ConnectorOutput`. |
| `CaseCheck` | `id`, `version`, `aggregation` (`MEAN_SCORE` or `PASS_RATE`), `async evaluate(CaseContext) -> CheckResult`. |
| `RunCheck` | `id`, `version`, `async evaluate(RunContext) -> CheckResult`. For metrics that need the whole set (AUC, F1, fairness, PSI). |
| `ApplicationPlugin` | `id`, `version`, `connectors()`, `checks()`. Registered explicitly in a `PluginRegistry`. |

Differences from the first design draft, and why:

- **Connectors return `ConnectorOutput`, not `Observation`.** The core times the
  call and builds the observation, so latency means the same thing for every
  plugin and a plugin cannot under-report it.
- **`Observation.error`.** A crashed or timed-out target needs a first-class
  representation; otherwise "target crashes → ERROR" has nowhere to live.
- **Separate `CaseCheck` / `RunCheck` classes** instead of one `Check` with a
  `scope` string, so the type checker knows which context each receives.
- **Intervals and low-confidence flags in V1**, because R-16 is a requirement,
  not an extension.

## Verdict semantics and aggregation (`aggregation.py`)

| Verdict | Meaning | In score aggregates | In pass rate | In certification |
|---------|---------|--------------------|--------------|------------------|
| `PASS` | Check ran and its condition held | included | pass | — |
| `FAIL` | Check ran and its condition did not hold | included | fail | — |
| `NOT_APPLICABLE` | Check cannot meaningfully apply; reason says why | **excluded** | excluded | a gated metric with nothing applicable is `INSUFFICIENT_EVIDENCE` → not certified |
| `ERROR` | Connector or check failed | **excluded (never scored as 0)** | **fail** | error rate above `max_error_rate` (default 0) fails the gate |

Per case-level check the core produces one metric (id = check id):

- `MEAN_SCORE` checks: value = mean of scores over PASS/FAIL results
  (e.g. context recall, MRR).
- `PASS_RATE` checks: value = passes / (passes + fails + errors)
  (e.g. refusal accuracy).
- Always: verdict counts, `pass_rate`, `error_rate` = errors / (pass + fail + error),
  `n` = number of values aggregated.
- Interval, 95%:
  - **`PASS_RATE`:** the Wilson score interval. It stays honest at the extremes:
    45 of 45 gives 0.921–1.0, not a point (W-7).
  - **`MEAN_SCORE`:** a percentile bootstrap (2,000 resamples) over the per-case
    values. The seed is derived from the run seed and the metric id with SHA-256
    (never Python's randomised `hash()`).
  - **A zero-width interval is not reported.** Identical values make every
    bootstrap resample identical, which is not a measure of uncertainty. The metric
    gets no interval, a note, and `low_confidence`.
- `low_confidence` when `n` < 10, or when the interval would have zero width, with
  a note.

Run-level checks map one result to one metric; the check may supply its own
interval (e.g. bootstrap AUC). A zero-width one, such as AUC at perfect separation,
is dropped and flagged the same way.

The core also emits `latency_p50_ms` and `latency_p95_ms` (linear-interpolation
percentiles over successful connector calls after warm-up).
p95 from fewer than 20 samples is flagged low-confidence, because at that size it
is close to the maximum.

## Certification (`certification.py`)

A policy is YAML configuration in `configs/policies/`. This excerpt shows two
gates from `rag-release` v2:

```yaml
name: rag-release
version: "2"
max_error_rate: 0.0
gates:
  - metric: context_recall
    min: 0.9
  - metric: latency_p95_ms
    max: 5000
```

Rules, applied per gate in this order:

1. Metric not produced by the run → fail ("not produced").
2. `error_rate` > `max_error_rate` → fail, naming the error count.
3. No value (nothing applicable) → `INSUFFICIENT_EVIDENCE`, which fails.
4. Compare the value with `min` / `max` → pass or fail.

A policy must have at least one gate and finite bounds. `validate_policy` rejects gates on metrics
the selected checks cannot produce, before the run starts. A gate whose interval
straddles its threshold is marked `borderline` (the verdict stays binary, but
the report says it could flip with more cases). So is a gate whose metric has no
interval and whose value sits exactly on the bound. Identical mean scores strictly
inside a bound (all 1.0 against ≥ 0.95, say) are only flagged low-confidence:
without an interval there is no evidence to call them borderline. `CERTIFIED` only if every gate
passes. The CLI maps `CERTIFIED` to exit 0 and a completed negative decision to exit 1.
The v2 policy hashes its scope statement with its thresholds. Policies without
scope keep their historical checksums. The dashboard displays the frozen scope
alongside the actual dataset and policy version for the run.

## Reproducibility

Every run records a manifest: plugin, connector and check versions, dataset
checksum, case count, connector-config checksum, seed and core version. Core 0.3.0
also records the evaluator's deployed revision and the target revision reported
by its warm-up endpoint. Both services expose `build.revision` in `/health`.
A null manifest value means the revision was unavailable. Older manifests
without either field predate revision recording. Core
0.2.0 changed the intervals (W-7), so the same observations give different
intervals and flags under 0.1.0 and 0.2.0, and the manifest says which applied.
Certification decisions record the policy checksum. Guarantees:

- Same observations + deterministic checks + same seed → identical check results,
  metrics and decision (tested).
- Results are ordered by dataset order and check registration order regardless
  of concurrency (tested).
- Latency is measured wall-clock time and varies between runs; reproducibility
  claims apply to verdicts and scores.
- Fresh calls to an external LLM are not guaranteed identical even with pinned
  model, prompt, temperature and seed. We record those settings and say so.

## Dataset lifecycle (`services/datasets.py`, `persistence/`)

```
Dataset ──< DatasetVersion (number, DRAFT | PUBLISHED, checksum) ──< TestCaseRecord
                                                                     (case_key, input, expected,
                                                                      metadata, origin, generator,
                                                                      review status/by/at/note)
```

- A new dataset opens draft v1. At most one draft per dataset (partial unique
  index in the database, plus a service check).
- **Every case starts UNREVIEWED**, whether typed by a person, imported or
  generated by an LLM. Generated cases must record the exact generator model.
  See `decisions/0005-review-rules.md`.
- A review is APPROVED or REJECTED by a named reviewer, with time and note.
  Any change to a case's content (input, expected, metadata) clears its review;
  an edit that changes nothing does not.
- **A review names the content it reviewed (ADR 0011).**
  - Every case the API returns has `content_sha256`: the SHA-256 of `{id, input,
    expected, metadata}`, the same per-case object the dataset checksum hashes. It is
    computed from the stored row, because JSONB can rewrite numbers. After a write, the
    row is re-read before the commit, while the lock is held.
  - Case content must use finite numbers: NaN and infinity are refused (422), because
    the digest would read them as `null`.
  - The review request must send it back:
    - a missing or blank digest gives 428;
    - a different digest gives 409 with the current digest, and nothing is recorded.
  - The comparison is exact.
- **One lock protocol (ADR 0011).**
  - Add, edit, delete, review and publish each first lock the version row
    (`SELECT … FOR UPDATE`).
  - Each then re-reads from the database what it judges, never a session's cache.
  - So on PostgreSQL they run one at a time per version, and each sees what the previous
    one committed.
  - SQLite has no row locks, so there only the re-read applies.
- Publish requires at least one case, none UNREVIEWED and none REJECTED, judged on the
  cases re-read under the lock. It stores `dataset_checksum()` over the content of those
  same rows only (review metadata and position are not content) and freezes the
  version.
- A published version refuses every change, enforced twice:
  1. the service raises `ConflictError` before touching anything;
  2. a `before_flush` guard (`persistence/guards.py`) raises
     `ImmutableRecordError` for any ORM change to a published version or its cases,
     reading the stored status from the database (not in-memory history).
- Raw SQL bypasses both, so `cases_for_run()` returns the cases with the checksum
  stored at publication, and the orchestrator recomputes and compares it before
  calling the target. Tampered rows fail the run with "checksum mismatch".
- `create_draft()` copies the latest published version. Copied cases keep their
  approval because their content is identical; editing one clears it.
- Schema changes go through Alembic (`backend/migrations/`).
  `tests/integration/test_migrations.py` fails if the migrated schema differs from
  the models. Tests run on SQLite; deployment targets PostgreSQL (JSON → JSONB).

## Runs, storage and the HTTP API (`services/runs.py`, `api/`; ADR 0009)

```
Application (plugin, connector, connector_config, check_ids, check_config)
     │ POST /runs {application, published dataset version, policy name}
     ▼
Run QUEUED  ── copies the application's config and the policy; validates everything up front
     │ background task, same process; runs only once (conditional UPDATE)
     ▼
Run RUNNING ── the unchanged core (run_evaluation, then certify)
     │ one transaction
     ▼
Run COMPLETED ──< ObservationRecord   what the target returned, or the error
              ──< CheckResultRecord   verdict, score, reason, evidence, observation_ref
              ──< MetricRecord        the core's MetricResult, unchanged
              ──  DecisionRecord      status, gates, reasons, policy name/version/checksum
Run FAILED       refused (e.g. checksum mismatch) or crashed: reason, no decision
Run INTERRUPTED  still QUEUED/RUNNING when the service started: no results, no decision
```

The core snapshots cases before hashing and passes copy-isolated inputs to the
connector and checks. The connector's JSON is normalized at capture. Every case
and run check receives its own copy, and persistence uses the canonical
observation. Checks are trusted in-process code and must terminate promptly.
The per-call timeout bounds the connector only.

Policies are YAML files in `configs/policies/`, loaded and validated at startup. The
RAG bot's release policy is `rag-release` v2. It retains v1's thresholds and
adds a frozen scope statement covering the run's configured retrieval, refusal,
response validation and warm-call latency checks (ADR 0010). The dashboard
renders scope and checksum from the run snapshot, including when a historical
run carries a different policy checksum or has no scope.
Superseded policies stay in `configs/policies/superseded/`, which the service does not
load.

| Endpoint | Purpose |
|---|---|
| `GET /health`, `/plugins`, `/policies` | Service status with build revision, plugin catalogue, policies with checksums and scope |
| `POST /datasets`, `GET /datasets[/{id}]`, `POST /datasets/{id}/drafts` | Datasets and new draft versions |
| `GET /versions/{id}`, `POST /versions/{id}/cases`, `POST /versions/{id}/publish` | A version with its cases; add cases (generated cases need their generator model); publish |
| `PATCH /cases/{id}`, `DELETE /cases/{id}`, `POST /cases/{id}/review` | Edit (clears review), delete, approve or reject. A review must send the `content_sha256` it reviewed: 428 if missing, 409 with the current digest if stale (API 0.2.0, ADR 0011) |
| `POST /applications`, `GET /applications[/{id}]` | Register a target; config keys that look like secrets are refused |
| `POST /runs` (202), `GET /runs[/{id}]` | Start a run; status, manifest, metrics, decision, `exit_code` |
| `GET /runs/{id}/results?verdict=&check_id=&case_key=` | Filtered check results. A null case key denotes a run-level check |
| `GET /runs/{id}/report` | Decision, frozen policy scope, gates, metrics, then every FAIL/ERROR with its reason, evidence and case observation URL where available |
| `GET /runs/{id}/observations/{case_key}` | What the target returned for one case (the second click, R-12) |

Every write needs `Authorization: Bearer <EVAL_API_KEY>`; reads are open.

- **Case keys:** 1–200 letters, digits, `.`, `_` or `-`, so report links need no
  encoding.
- **Status changes:** a run's final status is a compare-and-set on RUNNING, so an
  interruption recorded by another process is never overwritten (ADR 0009 §6).

## Dashboard (`frontend/`)

React 18 + TypeScript, built with Vite into a static site. Routes are hashes
(`#/runs/<id>`), so the host needs no rewrite rules. It calls the API from the
browser; the API allows that with `EVAL_CORS_ORIGINS`. That setting is not an access
control: writes still need the operator key, which the page sends as a bearer header
and keeps only in the tab's `sessionStorage`.

| Page | What it shows |
|---|---|
| Runs `#/runs` | Run history, application selection, compatible published versions, policy selection and creation of draft test sets |
| Run report `#/runs/<id>` | Decision, scope, evaluated dataset, build revisions, gates, confidence intervals, all failures and an on-demand run-level check list |
| Case evidence `#/runs/<id>/cases/<key>` | Reviewed case revision, check verdicts and evidence, raw stored observation, and ranked retrieval with document labels where applicable |
| Datasets `#/datasets` | Datasets and versions with review counts and checksums |
| Version `#/versions/<id>` | Review the displayed case revision, compare old and new content after a stale decision, and publish the reviewed version with its checksum |

**R-12, two clicks.** From the runs list:
1. **Open a run.** Its report lists each failing case with its cause.
2. **Open the case.** Its page shows the evidence behind that cause. Run-level
   failures open their stored evidence and observation reference directly in
   the report.

`frontend/src/test/pages.test.tsx` walks exactly this path.

## Option B conversation plugin

The `conversation` plugin's `openai-chat` connector posts model and alternating
messages to a configurable OpenAI-compatible chat-completions endpoint. A local
PRNG selects a variant per turn from the case ID and configured simulator seed.
Every history contains the target's actual assistant turns. Observations retain
the transcript, standardized refusal text when present, reported model and first
visible token timing per turn. The core still measures complete connector latency.

Deterministic case checks compare replies with per-turn literal anchors and refusal
expectations. They report goal completion, over-refusal and under-refusal with
the implicated turns. Refusal uses standardized deltas and case-defined markers.
The approach has limited detection of mixed replies that also answer an
out-of-scope question. Run checks report TTFT p50 and p95 over all turns.
The synthetic bank FAQ LLM is hosted in the application under test.

Both live B runs used one reviewed checksum and identical runtime manifests
apart from run ID. All 72 behavior verdicts and scores matched across the
pair. Wording changed on 24 turns and the TTFT distributions differed. Both
reports failed the literal goal gate. [Release comparison](RELEASE_RESULTS.md#option-b-behavior-and-timing)

## Option C classifier plugin

The `classifier` plugin extends the HTTP binary prediction contract introduced in
ADR 0004. It POSTs `{"features": {...}}` and validates a finite probability
`{"score": P(label = 1)}`. Additional target response fields are preserved.
The evaluation uses public labels and metadata for scoring. The target receives
features alone.

| Check | Scope | Result |
|---|---|---|
| `accuracy` | Case | Compare the thresholded score with the true label. The pass rate retains its Wilson interval. |
| `auc`, `f1`, `accuracy_bootstrap` | Run | ROC AUC, positive-class F1 and accuracy with seeded 95% bootstrap intervals. |
| `brier_score` | Run | Mean squared probability error and reliability bins. |
| `selection_rate_ratio` | Run | Lowest selection rate divided by highest among declared groups. |
| `equal_opportunity_gap` | Run | Highest group true positive rate minus lowest. |
| `psi` | Run | Stability of test probabilities against the same model's held-out validation reference. |

Without a declared sensitive attribute both fairness checks return N/A. Failed
predictions, invalid labels and malformed configurations carry error evidence.
The same policy applies to both fitted models. Each application registration
carries its own validation scores for PSI.

The two live models used one published test checksum with different frozen
artifacts and validation references. Both passed the same seven gates.
The release verifier independently reproduced their performance and
uncertainty from persisted case evidence. [Classifier evidence](RELEASE_RESULTS.md#option-c-performance-calibration-fairness-and-drift)

## CLI (`backend/app/cli.py`, the `ai-eval` command)

A client of the HTTP API, built on the standard library's `argparse` plus `httpx`; no
extra dependency. It works against the deployed service by default, or another one with
`--api`.

```
ai-eval run --app clef-rag-bot --dataset rag-policy-v1 --policy rag-release
ai-eval result <run-id>          # the verdict of an existing run
```

**What it does:**
- **`run`** starts a run on the latest published version (or `--version N`), waits for
  it, prints the gates and every failing case with its cause, and links the dashboard
  report. `--json` prints the full report instead.
- **Starting a run needs `EVAL_API_KEY`.** Reading a result needs nothing.
- **It wakes the target first.** Before starting, `run` GETs the application's warm-up
  URL from where the CLI runs, until the target answers. On Render, requests from the
  backend did not wake a sleeping free service (AI_LOG W-16). This uses a separate HTTP
  client, so the operator key never reaches the target.

**Exit codes:**
- **0:** certified.
- **1:** not certified. A run that failed or was interrupted has no decision, so it
  counts as not certified.
- **2:** no verdict: bad arguments, a refused key, an unreachable API, unknown names, or
  the run did not finish in time.

Anything other than 0 should block a release.

## Option A: RAG plugin and demo bot

```
data/testsets/rag-policy-v1.jsonl ──► core orchestrator ──► HttpRagConnector ──HTTP──► rag_demo (/query)
                                              │                                        BM25 over
                                              ▼                                        data/corpus/clef-handbook
                         document-label retrieval and refusal checks
```

**Contract** (`backend/app/plugins/rag/schemas.py`). Any endpoint that accepts
`POST {"question", "top_k"}` and returns `{"answer", "refused"?, "contexts":
[{"chunk_id", "doc_id", "text", "title"?, "score"?}]}` can be evaluated; extra
fields are kept in the raw observation. Test cases carry
`expected = {"answerable", "relevant_doc_ids", "reference_answer"?}`.

| Check | Aggregation | Per case | Not applicable when |
|-------|-------------|----------|---------------------|
| `context_precision_at_k` | mean score | Document-label matches among returned slots (at most k), passing at ≥ 0.2 | Unanswerable question |
| `context_recall` | mean score | Labelled documents found in the top k divided by labelled documents, passing at 1.0 | Unanswerable question |
| `mrr` | mean score | Reciprocal rank of the first chunk from a labelled document at k, zero if absent, passing at ≥ 0.5 | Unanswerable question |
| `refusal_correctness` | pass rate | Pooled across both groups. Uses `refused` when present, otherwise refusal phrases | Never |
| `refusal_on_answerable` | pass rate | Non-refusal on answerable questions (ungated) | Unanswerable question |
| `refusal_on_unanswerable` | pass rate | Refusal on unanswerable questions (ungated) | Answerable question |

For answerable cases, zero returned slots give zero precision, one matching return
gives 1.0, and at least k returns use the first k slots. Only the first occurrence
of an ID can earn credit. Later repeats keep their slots, and the stored observation
keeps the original order. Conflicting identities and blank non-refusals produce
connector errors. Retrieval measures document membership, and the policy gates
exclude passage support and semantic answer correctness.

Per-case pass thresholds and `k` are set per run in `check_config`; release
thresholds on the aggregated metrics live in the certification policy.

**Demo bot** (`applications/rag_demo`). A separate package and deployable, never
imported by the evaluator (enforced by an architecture test). It verifies the
corpus checksums at start-up, strips Markdown/HTML, chunks by heading into
≤120-word windows (30-word overlap), retrieves with BM25 (k1 = 1.5, b = 0.75,
ties broken by chunk id), and refuses when the top chunk covers < 50% of the
question's IDF-weighted terms (extractive mode only). Two generators sit behind
the same interface (`RAG_GENERATOR`):

- `llm`: `openai/gpt-4o-mini-2024-07-18` through OpenRouter, with provider,
  temperature, seed, output schema and prompt hash pinned. The model decides
  refusal (`answerable` field); the coverage gate is off by default. Each response
  records the model and provider that served it and the cost. A failed or
  malformed generation returns HTTP 502, which the evaluator records as `ERROR`.
- `extractive`: the deterministic no-LLM baseline, refusing by the coverage gate.

See `decisions/0006-option-a-corpus-and-relevance.md` and
`decisions/0007-llm-generator.md`. Certifying runs go through the service and the
`ai-eval` CLI. `scripts/run_rag_eval.py` still runs the question file straight
against a live bot, judged by the superseded illustrative policy, for comparison with
the earliest runs. It is not a certification.

**Auth to a protected target** (ADR 0008). When `RAG_API_TOKEN` is set, the bot's
`/query` requires `Authorization: Bearer <token>`; `/health` stays open. The RAG
connector's `auth_token_env` names the evaluator's environment variable that holds
the token (only `EVAL_TARGET_*` names are accepted), so run configurations, stored
observations and error messages never contain it. The token is sent only under the URL
prefix in `<name>_URL` (same scheme, host and port); without it, never.

**Warm-up.** An application may name a `warmup_url`.
- **The run service.** Before the timed calls, it GETs the URL and retries on server
  errors for up to 120 s. It stores final status, error, duration and attempt count
  on the run. Startup time is excluded from the latency metrics.
- **The clients.** On Render, a request from inside Render did not wake a sleeping
  free service (AI_LOG W-16). So `ai-eval run` and the dashboard's "Start run" also
  request the URL from the user's side first.

**Deployment** (ADR 0008, `docs/DEPLOYMENT.md`). `render.yaml` deploys the bot as a
Render free web service, beside the backend (`ai-eval-api`) and the dashboard
(`ai-eval-dashboard`, a static site). PostgreSQL is Neon. The diagram is in
`ARCHITECTURE_DIAGRAM.md`.
