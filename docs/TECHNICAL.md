# Technical documentation (D-2)

This document explains what the service is for, how one evaluation works, and the
choices behind it. It does not repeat the detail kept elsewhere:

| For | Read |
|---|---|
| Module design, contracts, verdict and certification semantics | `ARCHITECTURE.md` |
| The architecture diagram (D-3) | `ARCHITECTURE_DIAGRAM.md` |
| Each decision with its alternatives | `decisions/0001` to `0013` |
| Every requirement mapped to the test that proves it | `ACCEPTANCE_CRITERIA.md` |
| How AI was used, and where it was wrong | `../AI_LOG.md` |
| Research and reflection (D-5) | `REFLECTION.md` |

## 1. Problem framing

**The question the service answers:** may this version of this AI application be
released? It must answer with evidence a reviewer can check case by case, not with a
single score.

**What makes that hard:**
- **The service must not know what it is evaluating.** A RAG bot, a chatbot and a
  classifier have different inputs, outputs and metrics. The core has to run all of
  them, and adding a pattern must not touch it (R-02).
- **Scores must not lie.** A check that cannot apply is not a 0 (R-07). A crash is
  a failure, not a missing value (R-08). Forty-five cases are a sample, and the
  verdict has to say how sure it is (R-16).
- **The test set must not move under the verdict.** A certification means nothing if
  the questions can be edited after the fact (R-03).
- **LLM-written test cases are drafts.** They read well and are subtly wrong. W-14
  in the AI log found six such cases, in a set the AI had already checked. A person
  reviews every case before it counts (R-04).

**The framing that follows from this:** an evaluation is a chain of separate objects,
each stored on its own:

> frozen test set → observations (what the target returned) → check results (what we
> concluded per case) → metrics (aggregates with intervals) → decision (is that
> acceptable under this policy?)

Keeping them apart (invariant 4) is what lets a reviewer recompute a decision from
the stored metrics. It also lets them trace a failed gate to the case that caused
it, and from there to the target's raw answer.

## 2. Assumptions

- **Scale:** runs of tens to low hundreds of cases, started by one operator. No
  tenants, no concurrent heavy load (ADR 0001).
- **The target is a black box reachable over HTTP.** The evaluator never imports the
  application under test, which a test enforces.
- **Relevance is labelled per document, not per chunk,** so labels survive the bot's
  chunking changing (ADR 0006).
- **Reproducibility is only as strong as stated** (invariant 14):
  - identical observations, deterministic checks and the same seed give identical
    results;
  - fresh calls to an external LLM do not. The bot pins everything it can (ADR 0007),
    but a hosted model is not guaranteed to be bit-identical across calls.
- **Free hosting is acceptable for a prototype.** Instances sleep after 15 minutes
  and have no persistent disk, which shapes the design (ADR 0008).
- **Release thresholds are fixed before evaluating the held-out sets.** ADR 0010
  records Option A's thresholds. The implementation contract records the B and C
  demonstration bounds.
- **StatusNeo HR confirmed that all three patterns are mandatory.** ADR 0013
  resolves the original ambiguity and updates the scope in ADR 0004.

## 3. Option chosen, and why

**Option A, the RAG chatbot, built in full:**
- a demo bot over 38 policy documents, answering with a pinned LLM;
- an HTTP connector, three document-label retrieval checks, pooled refusal and
  two ungated refusal subgroups;
- a reviewed and published set of 45 questions, 11 of them unanswerable;
- historical live decisions and local same-policy controls under `rag-release` v2.

**Why A:**
- **Its scores can be computed in code.** Precision@k, recall and MRR are
  arithmetic over labelled relevant documents, and refusal is a flag compared with a
  label. So R-18 holds with no LLM judge in the scoring path.
- **It needs an LLM in the application** (R-17), which puts the parts of evaluation
  that are hard to make reproducible in plain view: model pinning, failed
  generations, latency.
- **Failure to refuse is directly testable** with questions the documents cannot
  answer. Semantic correctness and support for an answer require separate evidence.

**Option B** uses a scoped FAQ assistant with synthetic facts and a pinned target
LLM. The connector streams each turn with its history and records the first visible
text timing. Case-authored anchors and refusal markers provide deterministic evidence.
The markers cover explicit refusals and have limited sensitivity to mixed replies.
Fresh hosted generation and latency can vary. Replay of a fixed transcript with
the same settings provides the deterministic control.

**Option C** fits logistic regression and random forest independently on historical
UCI German Credit data. Both serve the probability of the good-credit label and
use separate validation probability distributions for PSI. Age group is used for
audit metrics. Age and the combined personal-status/sex field are excluded from
inference. The bounds describe a historical benchmark demonstration. The experiment
does not establish suitability for lending.

## 4. Data

**Public or synthetic only, as the brief requires.**

- **Corpus:** the [Clef employee handbook](https://github.com/clef/handbook).
  - **Licence:** CC0-1.0, pinned at commit `a9a576eb`.
  - **Content:** 38 Markdown documents on leave, benefits, pay and equity, conduct,
    privacy, remote work, hiring and operations. The index page is excluded because
    it would match almost any query.
  - **Integrity:** files are copied byte for byte with a SHA-256 manifest, and the bot
    refuses to start if any document changed.
  - **Corpus assumption:** the team used a public CC0 handbook. Confirmation of
    the substitute is pending (Q-2, ADR 0006).
- **Test set:** `rag-policy-v1`, 45 questions, in `data/testsets/rag-policy-v1.jsonl`.

  | Kind | Count | Tests |
  |---|---|---|
  | single-doc | 33 | Retrieval of the one document that holds the answer |
  | multi-doc | 1 | Recall when the answer spans two documents |
  | unanswerable | 8 | Refusal when nothing in the corpus covers the topic |
  | near-miss unanswerable | 3 | Refusal when related text exists but does not answer |

  - **That makes 34 answerable and 11 unanswerable.** R-A4 asks for ≥ 30 and ≥ 8.
  - **Who wrote it:** an LLM (Claude Code), after reading the corpus. It was imported
    as GENERATED, with every case UNREVIEWED.
  - **The review:** Avi Sharma reviewed all 45. Six expected answers were corrected
    (AI_LOG W-14), and 39 were approved as written.
  - **Published** as version 1, checksum `sha256:21cd360e…`, identical to the file in
    the repo.
- **Known bias:** questions written by a model that had read the documents reuse their
  wording, which favours lexical BM25 retrieval. Paraphrased questions are the obvious
  next probe (ADR 0006).
- **Conversation test set.** The 24 synthetic bank conversations cover in-scope
  goals, out-of-scope requests and topic changes. Each user turn has seeded
  wording variants. The cases enter the evaluator as generated drafts.
- **Classifier test set.** The 200 evaluation cases come from the untouched test
  split of [UCI Statlog German Credit](https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data).
  The 600 train and 200 validation rows are separate. The validation scores serve
  as the PSI references. Each case carries the public label and an age-group
  bucket for fairness scoring.

## 5. The flow of one evaluation

Test set → connector → checks → verdict → report. The diagram is in
`ARCHITECTURE_DIAGRAM.md`, section 2.

1. **Freeze the test set.**
   - Cases are added to a draft version and reviewed one by one; there is no
     "approve all".
   - Each decision sends the digest of the case shown to the reviewer. A stale
     decision is refused and the dashboard asks the reviewer to compare revisions.
     PostgreSQL serializes publication and draft writes on the version row.
   - Publishing is refused while any case is unreviewed or rejected.
   - A published version is immutable and content-addressed: a SHA-256 over the
     canonical case content, never timestamps or ids.
   - **Two layers protect it.** A guard on every database session refuses changes
     that bypass the service (W-3). Edits made with raw SQL get past that guard, but
     the checksum catches them at run time.
2. **Start a run.** `POST /runs` (operator key) names an application, a published
   version, a policy and a seed. The run stores frozen copies of the application's
   config and of the policy, so later edits never change it.
3. **Claim and warm up.**
   - A background task moves the run from QUEUED to RUNNING with a compare-and-set,
     so it executes at most once.
   - It GETs the application's warm-up URL, retrying for up to 120 s, so a sleeping
     target's boot is neither timed nor turned into timeouts.
   - The CLI and the dashboard wake the target from outside first: on Render, a
     request from inside did not wake it (W-16).
4. **Call the target** (connector). The core refuses to start unless the cases still
   match the published checksum. Then:
   - **The connector** (`HttpRagConnector`) sends each question to the bot's
     `/query`, with bounded concurrency and a timeout.
   - **The core times each call.** Latency is measured around the connector, not
     reported by the target.
   - **A failed call is an observation too.** A network error, a timeout or malformed
     output is stored with the error, not dropped.
   - **Canonical evidence is isolated.** Each check gets its own copy of the
     observations and cases. Stored output comes from the normalized capture.
5. **Score each case** (checks). Each RAG check turns one observation into PASS,
   FAIL or NOT_APPLICABLE, with a reason and evidence that points at the
   observation. A failed call gives ERROR for every check on that case, without
   calling them.
6. **Aggregate** (core, generic):
   - NOT_APPLICABLE is excluded from every numerator and denominator.
   - ERROR is excluded from score means but counts as a failure in pass rates, error
     rates and certification.
   - Pass rates use a 95% Wilson interval. Mean scores use a seeded bootstrap.
     Metrics carry a low-confidence flag for small or degenerate samples.
   - A zero-width interval is not reported; the metric is flagged instead (W-7).
   - Latency is p50 and p95 over successful calls after warm-up.
7. **Certify** (core, generic). Each gate in the policy compares one metric with its
   threshold:
   - a gate whose interval straddles the threshold is flagged borderline;
   - a gated metric with no applicable results is INSUFFICIENT_EVIDENCE, which fails;
   - any errored result fails the release under `max_error_rate: 0`.
   - the point estimate determines the gate. The interval and borderline flag
     communicate uncertainty separately.
8. **Store and report.**
   - **Storage:** observations, results, metrics and the decision are written in one
     transaction, and only if the run is still RUNNING.
   - **The report:** tracks the actual dataset, frozen policy scope and build
     revisions. A failed case is two clicks from the run list (R-12). Run-level
     checks expose the stored evidence and reference in the same report.
   - **The CLI:** `ai-eval` turns the decision into exit code 0 (certified), 1 (not
     certified) or 2 (no verdict could be obtained).

**One case through that flow:** q23 in the certified run
[`dc34a04b`](https://ai-eval-dashboard.onrender.com/#/runs/dc34a04b41244332a42cdb8f71e2ccc6).
- **The question** asks for the notice needed before a vacation and before extended
  remote work. Its answer spans two documents.
- **Observation:** the bot returned five chunks, all from *Working Remotely*.
- **Check results:**
  - precision@5 PASS (1.0);
  - MRR PASS (rank 1);
  - refusal PASS (answered an answerable question);
  - context recall **FAIL** (0.5): "retrieved 5 chunks from 'Working Remotely' and
    none from 'vacation-and-sick-leave', which holds the answer".
- **Metric:** document recall over the 34 answerable cases is 0.985, interval
  0.956–1.0 under historical `rag-release` v1 with core 0.1.0.
- **Gate:** recall ≥ 0.9 passes, so the run is certified with q23 still failing. A
  release gate is about the aggregate; the report keeps the failing case visible.

**Scope of v2.** The frozen policy covers the run's configured document-label
retrieval, pooled refusal, response validation through the zero-error gate,
and warm-call p95 latency. Semantic answer correctness, hallucination-free
generation and complete passage-level grounding are outside the measured scope.
Precision uses returned slots up to k. Zero returns score zero, one matching return scores
1.0, and at least k returns use the first k slots. Each ID can earn credit once.
Additional occurrences still occupy slots and remain in the raw response. A
chunk can belong to a labelled document even when its passage lacks the answer.
Recall measures labelled documents found, and MRR uses the first matching rank.

The two ungated refusal checks report 34 answerable and 11 unanswerable cases
on the reference set, with Wilson intervals where available. Two missed refusals
can give 43/45 pooled and 9/11 unanswerable. The aggregate still meets 0.95.
The dashboard identifies the frozen policy and actual dataset separately.

## 6. Key design decisions and trade-offs

| Decision | Why | What it costs | Where |
|---|---|---|---|
| **A modular monolith:** one backend, runs as in-process background tasks, no queue | A 72-hour build that has to deploy and demo; small runs | A restart interrupts a run. It is marked INTERRUPTED with exit 1, never resumed or reported as finished | ADR 0001, 0009 |
| **A core that knows no application,** enforced by an import-boundary test | Adding a pattern must not touch the core (R-02) | Plugins carry their own payload parsing, and the contracts are more abstract | ADR 0001, `ARCHITECTURE.md` |
| **N/A excluded; ERROR excluded from means but a failure everywhere else** | Scoring either as 0 fabricates a score; ignoring errors lets a run certify by crashing | A metric can have fewer data points than cases, so the report shows counts beside every mean | ADR 0002 |
| **Content-addressed, immutable published versions,** guarded in every ORM session, and checksum-verified at run time | A verdict must point at exactly the questions it was computed on (R-03) | Any fix, even a typo, is a new version and a new review cycle | ADR 0005, W-3 |
| **Every case starts unreviewed, whatever its origin; no "approve all"** | One rule is easier to trust than an exception per origin | Reviewing 45 cases is 45 decisions | ADR 0005 |
| **Scores computed in code; no LLM judge** | Reproducible, cheap, explainable failure reasons (R-18) | The answer text is never scored. q23's answer took the vacation notice from the remote-work passage, and nothing flags it | ADR 0006, TASKS |
| **Document-level relevance with returned-slot precision** | Labels survive chunking changes and repeat IDs cannot inflate credit | A passage from a labelled document can lack the answer. A single matching return can score 1.0 | ADR 0006 |
| **An LLM pinned as far as the provider allows:** dated snapshot, single provider, temperature 0, seed, strict JSON schema, hashed prompt | Get as close to reproducible as a hosted model allows (R-15) | It is not bit-reproducible. The model was chosen for pinnability, not quality | ADR 0007 |
| **A failed generation is an ERROR, never a refusal** | Counting a crash as a refusal would inflate refusal correctness | A flaky provider fails releases; that is intended | ADR 0007 |
| **Wilson intervals for pass rates, a seeded bootstrap for mean scores, borderline flags** | State uncertainty instead of a bare number (R-16), including at 0% and 100% (W-7) | Identical mean scores get no interval, only a low-confidence flag. Latency and the fairness ratio have no interval | ADR 0002, 0010 |
| **Policies as YAML, checksummed, copied into each run** | Thresholds in config (R-10); old decisions never change | A threshold change is a new policy version, and superseded ones are kept aside | ADR 0009, 0010 |
| **Render free plan plus Neon PostgreSQL** | Free, deployable from a Blueprint in the repo | Services sleep, so the client wakes the target first (W-16). No disk, so the backend refuses to run without a database URL | ADR 0008 |
| **One operator key for writes; reads public; target tokens referenced by environment variable name, sent only to their URL prefix** | Simple, and secrets never reach configs, observations or errors | No user accounts: a reviewer's name is self-declared | ADR 0005, 0008, 0009 |
| **CLI exit code 2 for "no verdict"** | An unreachable API or a timeout must not read as "not certified" or as success | CI must treat anything but 0 as blocking | `ARCHITECTURE.md` (CLI) |

## 7. What was cut to fit 72 hours, and why

| Cut | Why | What it would take |
|---|---|---|
| **Scoring the answer itself** (correctness, grounding) | Retrieval and refusal scores are computable in code; an answer score needs a judge or careful string rules | A grounding check: does the answer's content come from the chunk it cites? (TASKS) |
| **A separate unanswerable-only release gate** | v2 retains the approved pooled threshold and displays both subgroups | A policy version with an explicit subgroup threshold supported by a larger reviewed sample |
| **Paraphrase or metamorphic robustness tests** | Research extension, not a requirement | Reworded questions to expose the BM25 wording bias (ADR 0006) |
| **Resumable runs, and leases between processes** | One instance; an interrupted run is honestly marked | A worker and a heartbeat (TASKS) |
| **User accounts and per-reviewer authentication** | One operator in this prototype | An identity provider; reviews tied to accounts |
| **A deployed failure under `rag-release` v2** | The local always-answering control demonstrates failure under the same policy as the oracle pass | An approved deployment and test run against a failing target |

## 8. How it is verified

- **Tests:**
  - The verified integration base passed all 518 backend tests with disposable
    PostgreSQL and 58 bot tests.
  - `make frontend-test` runs dashboard workflows, TypeScript and the production build.
  - CI runs both on every push.
- **`scripts/mutation_check.py`** injects deliberate bugs one at a time in a
  disposable checkout. The runner reports named test failures and collection
  errors separately.
- **Acceptance rows** in `ACCEPTANCE_CRITERIA.md` map required behaviours to
  the test that proves it.
- **An independent reviewer agent** (read-only) reviewed two pieces of work, and its
  findings were fixed with tests:
  - the stored-runs and API work (ADR 0009 §6);
  - the W-7 fix and the classifier plugin (AI_LOG W-18).
- **Historical deployed evidence:**
  - the certified runs `dc34a04b` (core 0.1.0) and `494a6424` (core 0.2.0, refusal
    borderline), and the not-certified run `667702c8`;
  - CLI exit codes 0, 1 and 2.
- **Local same-policy examples:** the oracle certifies and the always-answering
  fixture fails under `rag-release` v2, core 0.3.0. Both use the same test set and
  configuration. Run `cd backend && .venv/bin/python -m pytest -q tests/integration/test_release_policy_examples.py`.

The final production release recorded human decisions on all 224 B/C cases
against their exact audit digests. Two paired FAQ runs returned the same
behavioral verdicts and scores and failed goal completion at 75%. Their
wording and TTFT differed. Both classifiers passed the immutable release
policy on 200 held-out cases. The verification rederived confidence intervals,
calibration, fairness and PSI from the stored observations and frozen model
artifacts. [Live release results](RELEASE_RESULTS.md)

## 9. Known limitations

- **Runs stored before core 0.2.0 keep their old intervals.** Their refusal shows
  1.0–1.0. The manifest's core version says which aggregation applied.
- **Identical mean scores are flagged, never borderline,** unless the value sits
  exactly on the bound. Without an interval there is no evidence for more.
- **The latency gate is almost never flagged borderline.** p95 carries no interval, so
  it is flagged only if it lands exactly on the limit. Four
  runs measured 2,732, 3,143, 3,336 and 3,628 ms against the 5,000 ms limit.
- **The answer text is not scored,** so a fluent answer built from the wrong passage
  can pass (q23).
- **The thresholds are fitted to today's bot.** They come from two runs on free
  hosting (ADR 0010).
- **Fresh LLM calls are not bit-reproducible.** Only the scoring of stored
  observations is, with deterministic checks and the same seed and versions.
  Target revision reflects the warm-up response. Older runs can lack build
  provenance, and a target may omit it.
- **Trusted execution.** Checks run inside the evaluator process. The connector
  timeout does not bound a stalled check. A restart marks unfinished runs
  interrupted with no stored results or decision.
- **Review identity and data access.** The operator key is shared and reviewer
  names are self-declared. A later review on the same content can supersede an
  earlier one. Reads are public. Checksums address case content under the
  service's trusted-database-writer assumption.
- **Corpus and benchmark scope.** The substitute corpus and assignment scope await
  reviewer confirmation. Chunk IDs are ordinal within a chunker build.
- **The test set favours BM25,** because the same model that read the documents wrote
  the questions.
