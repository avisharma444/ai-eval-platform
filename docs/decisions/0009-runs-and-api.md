# 0009 — Stored runs, background execution and the HTTP API

**Status:** accepted (2026-11-28). This is Phase 3 in `docs/TASKS.md`. Claude made
the choices below as defaults; each one is open to the owner's veto.

**Context.**
- **What the brief requires:**
  - store every result of a run (R-05);
  - a verdict from thresholds kept in config (R-10);
  - a report in which a reviewer reaches a failing case and its cause in two clicks
    (R-12).
- **What the hosting adds (ADR 0008):** a single free Render instance that may
  restart at any time and has no persistent disk.

**Decision.**

1. **Stored in separate tables** (invariant 4):
   - `applications`: a registered target. It names a plugin and a connector, and
     holds the connector config, the check selection and the check config.
   - `runs`: one run, with its lifecycle status. It also keeps frozen copies of
     the application's config and the policy, made when the run is created.
   - `observations`: what the target returned for each case, or the error instead.
   - `check_results`: verdict, score, interval, reason, evidence and
     `observation_ref` for each result.
   - `metrics`: the core's `MetricResult` as it was produced. Value and status are
     also stored in their own columns, for queries.
   - `decisions`: the certification decision, with the policy name, version and
     checksum.

   **Check:** `test_runs.py` re-certifies a run from its stored metrics and
   stored policy, and gets the stored decision back.
2. **Policies are YAML files** in `configs/policies/` (R-10), not database rows.
   - They are loaded and validated at startup. A broken or duplicate file stops the
     service.
   - A run copies the policy it was created with, so editing a file never changes an
     existing decision.
   - The only shipped policy is `rag-illustrative` (version 0). It has the same
     checksum as the policy every earlier run used. Release thresholds stay the
     owner's call (Q-6).
   - **Superseded (2026-11-28).** The owner set the release thresholds: the service
     now ships `rag-release` v1 only, and `rag-illustrative` moved to
     `configs/policies/superseded/` (ADR 0010).
3. **Lifecycle:**

   ```
   QUEUED → RUNNING → COMPLETED
                   ↘ FAILED
   QUEUED or RUNNING → INTERRUPTED   (on restart)
   ```

   - `POST /runs` validates everything before any call to the target, then queues
     the run and answers 202. Validation covers: a published version, the dataset's
     plugin matching the application's, and a policy that gates only metrics the
     selected checks produce.
   - The run then executes in the same process, as a background task after the
     response. A conditional `UPDATE … WHERE status = 'QUEUED'` lets a run start only
     once.
   - All results are stored in one transaction when the core returns, so a run has
     either every result or none.
   - At startup, every run still QUEUED or RUNNING becomes `INTERRUPTED`, with no
     results and no decision. A single process (ADR 0001) means nothing else can be
     executing it.
   - A run that crashed or was refused (for example on a checksum mismatch) ends
     `FAILED`, with the exception type and message.
   - Exit code: 0 only for a CERTIFIED decision. FAILED and INTERRUPTED give 1.
     QUEUED and RUNNING have no exit code yet.
4. **Writes need an operator key; reads are open.**
   - Every write needs `Authorization: Bearer <EVAL_API_KEY>`. That covers creating
     datasets, adding, editing and deleting cases, review, publication, registering
     applications, and starting runs.
   - Reads are open, so a reviewer can follow a report without an account.
   - A blank key stops the service at startup. With no key set, writes are open,
     for local use only; the deployed backend will get a generated key, as the bot
     did.
   - Because reads are open, application configs are public. Config keys that look
     like secrets (`token`, `api_key`, `password`, `authorization` and similar) are
     refused. A secret goes in an `EVAL_TARGET_*` environment variable, named by an
     `*_env` key (ADR 0008).
5. **The report follows R-12.**
   - `GET /runs/{id}/report` gives the decision, its gates and the metrics first.
     Then it lists every FAIL and ERROR result, each with its reason and an
     `observation_url`.
   - Following that link is the second click: it shows exactly what the target
     returned for that case, or the error.

6. **Changes after the independent review (2026-11-28).**
   - **A run's final status is a compare-and-set.** COMPLETED and FAILED are written
     only `WHERE status = 'RUNNING'`, in the same transaction as the results. Startup
     recovery is a single conditional UPDATE. So if another process marks a run
     INTERRUPTED while it executes, the interruption stands: its results are
     discarded and logged, and its exit code never flips from 1 to 0.
   - **Public failure reasons.** `failure_reason` is shown by the open API.
     - Messages written by this codebase are kept.
     - Anything else (database drivers, HTTP libraries) is reduced to its exception
       type, with the details in the server log. Those messages can carry SQL,
       parameters or hosts.
   - **Case keys must be safe in a URL:** 1–200 letters, digits, `.`, `_` or `-`.
     The report's observation links depend on this.
   - **Secret detection checks keys, values and env references.** It flags:
     - key words such as `auth`, `token`, `cookie` and `access_key`, without flagging
       `max_tokens`;
     - values starting with `Bearer` or `Basic`;
     - URLs with credentials;
     - any `*_env` value that is not an `EVAL_TARGET_*` name.

     `check_config` may only name checks the application runs.
   - **No open writes beside a target token.** The service refuses to start with
     writes open when any `EVAL_TARGET_*` variable is set.
   - **Smaller fixes:**
     - request bodies reject unknown fields;
     - PATCH refuses a null `input` or `metadata`;
     - seeds must fit a 32-bit integer;
     - a database session closes when its endpoint returns, not after the background
       run;
     - the connector refuses NaN and Infinity in a response, as a per-case error.

**Rejected.**
- **A task queue (Celery, RQ) or a separate worker.** That is a second service and a
  broker to run. ADR 0001 rules it out, and a 45-case run takes under a minute.
- **Saving partial results as cases finish.** That would need a progress hook in
  the core, and it would leave half-finished runs that look like evidence. All or
  nothing is simpler and honest.
- **Policies in the database, with an editing API.** That adds versioning and
  immutability rules for a second kind of record, for no requirement. Files in git
  are already versioned and reviewable.

**Consequences and limits.**
- **Run one process per database.** A second process (two uvicorn workers, or an
  overlapping redeploy) marks the first one's runs INTERRUPTED at startup. Thanks
  to the compare-and-set this is consistent: the run ends INTERRUPTED. But it wastes
  the run. And a run started on the old process after the new one started can stay
  RUNNING until the next restart. Leases (a claimed-by and heartbeat per run)
  would fix this; not built.
- **Stored runs have no immutability guard.** Published datasets have one (the ORM
  flush guard); runs and their results rely on the service never updating them.
- **Database calls block briefly.** They are synchronous SQLAlchemy calls on the
  event loop. That is acceptable at this scale and would need revisiting under real
  load.
- **The reviewer's name is self-declared.** With one operator key, review records
  whatever name the caller sends. Per-person accounts would fix this and are out of
  scope.
- **No progress reporting.** A running run shows RUNNING until it finishes.
- **PostgreSQL is still unverified (Q-5).** Every test runs on SQLite.
- **The 45 draft questions can now be loaded, but not run as a certification.**
  `scripts/import_testset.py` loads them as `GENERATED`/`UNREVIEWED`; it never reviews
  or publishes. A person must approve every one before they can be certified on.
