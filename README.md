# AI evaluation and release-certification service

A pattern-agnostic service that runs frozen, human-reviewed test sets against an AI
application and scores every case with an honest verdict: pass, fail, not
applicable or error. It then decides **certified** or **not certified** against a
release policy kept in config. A reviewer can trace any decision down to the case
that caused it and the application's raw answer.

## Live service

| What | URL |
|---|---|
| Dashboard (test sets, runs, certification and evidence) | <https://ai-eval-dashboard.onrender.com> |
| Evaluation API (reads public; writes need the operator key) | <https://ai-eval-api-y9jf.onrender.com>, OpenAPI docs at [`/docs`](https://ai-eval-api-y9jf.onrender.com/docs) |
| Application under test: the demo RAG bot | <https://clef-rag-bot.onrender.com> (`/health` public; `/query` needs a bearer token) |

**All three run on Render's free plan.** A service that has been idle for 15 minutes
sleeps, so the first request can take up to a minute. The database is Neon PostgreSQL.

## Option chosen

**Option A, the RAG chatbot, in full:**
- **The bot.** It answers over 38 public policy documents, with a pinned LLM
  (`openai/gpt-4o-mini-2024-07-18` via OpenRouter) writing the answers.
- **The plugin.** An HTTP connector plus six checks computed in code: document-label
  precision among returned chunks, document recall at k, MRR at k by document label,
  pooled refusal correctness and two refusal subgroups.
- **The test set.** 45 questions, 11 of them unanswerable, reviewed by a person and
  published.
- **Example runs.** Live v2 certification, historical live results, and a local same-policy pass and fail.

`rag-release` v2 covers configured document-label retrieval, pooled refusal,
response validation through the zero-error gate, and warm-call p95 latency.
Semantic answer correctness, hallucination-free generation and complete
passage-level grounding are outside the measured scope. The report shows the
frozen policy scope and checksum, the dataset version evaluated and the recorded
build revisions.

**The core does not know it is evaluating a RAG bot.** Option A lives entirely in
`backend/app/plugins/rag`, and a test fails the build if the core imports it.

**A minimal second plugin, a binary classifier** (ADR 0004), shows a second pattern
added with no change to the core:
- **What it has:** a prediction connector, accuracy per case, and AUC with an interval.
  Its fairness check is not applicable until a sensitive attribute is declared.
- **Its own commit** (`aa71020`) changes nothing under `backend/app/core`.
- **Where it is tested:** end to end, in process. It has no deployed target.

Options B and C are not implemented.

Why this scope, and what was cut: [docs/TECHNICAL.md](docs/TECHNICAL.md) §3 and §7.

## Example inputs and outputs

These come from the deployed service, run
[`dc34a04b`](https://ai-eval-dashboard.onrender.com/#/runs/dc34a04b41244332a42cdb8f71e2ccc6).

**One test case** (`data/testsets/rag-policy-v1.jsonl`):

```json
{"case_key": "q01",
 "input": {"question": "How many paid vacation days do employees get each year?"},
 "expected": {"answerable": true, "relevant_doc_ids": ["vacation-and-sick-leave"],
              "reference_answer": "15 days (3 weeks) per year, accruing 1.25 days per month."}}
```

**What the bot returned** (abridged): `POST /query {"question": "...", "top_k": 5}`

```json
{"answer": "Employees at Clef receive 3 weeks (15 days) of paid vacation every year, which accrues at a rate of 1.25 days per month of work.",
 "refused": false,
 "contexts": [{"chunk_id": "vacation-and-sick-leave#0", "doc_id": "vacation-and-sick-leave", "score": 14.44, "text": "..."},
              {"doc_id": "new-parent-leave", "...": "..."}, {"doc_id": "sabbatical"}, {"doc_id": "clef-offer-letter"},
              {"doc_id": "vacation-and-sick-leave"}],
 "generator": {"model": "openai/gpt-4o-mini-2024-07-18", "provider": "openai", "temperature": 0.0, "seed": 7,
               "prompt_version": "rag-answer-v1", "allow_fallbacks": false, "...": "..."},
 "generation": {"usage": {"cost": 0.00019275, "...": "..."}}}
```

**What the checks concluded,** each with a reason and a pointer to that observation:

| Check | Verdict | Reason |
|---|---|---|
| `context_precision_at_k` | PASS 0.40 | 2 of 5 returned chunks came from a labelled document (case minimum 0.2) |
| `context_recall` | PASS 1.0 | The one labelled document appears in the top five |
| `mrr` | PASS 1.0 | The first chunk from a labelled document is at rank one |
| `refusal_correctness` | PASS | answered an answerable question |

**An unanswerable question** ("What is the daily meal per diem when travelling on
business?"):
- The bot answered "I can't answer that from the Clef handbook.", so refusal
  correctness is PASS.
- The three retrieval checks are **NOT_APPLICABLE**, with the reason "there is
  nothing relevant to retrieve". They are not scored 0.

For answerable cases, precision divides by the number of returned slots up to k.
Zero returns score zero. One matching slot gives precision 1.0 and can still miss
other labelled documents. With at least k returns, only the first k slots count.
Each chunk ID can earn credit once, at its first occurrence. Repeats occupy slots
and remain visible in the raw response. A passage from a labelled document can
lack support for the answer. See [the relevance decision](docs/decisions/0006-option-a-corpus-and-relevance.md).

Pooled refusal compares the reported refusal flag with answerability, using
configured refusal phrases when the flag is absent. The 45-case benchmark
contains 34 answerable and 11 unanswerable cases. The two ungated subgroup rates
show their own denominators and Wilson intervals. With two missed refusals, the
pooled 43/45 passes the 0.95 gate while the subgroup reports 9/11.

### Historical deployed runs

Both runs use the same bot and published question set (`rag-policy-v1` v1), with
different policies and evaluator versions. The p95 gate measures successful
calls after warm-up.

```console
$ EVAL_API_KEY=... ai-eval run --app clef-rag-bot --dataset rag-policy-v1 --policy rag-release  # historical v1
waking clef-rag-bot (https://clef-rag-bot.onrender.com/health)
clef-rag-bot answered HTTP 200
started run 494a64248c5b43db9866cc42e75431c1 (clef-rag-bot · rag-policy-v1 v1 · rag-release)
run 494a6424 COMPLETED: CERTIFIED (exit code 0)
gates:
  PASS   context_precision_at_k   0.524 [0.453, 0.600]   >= 0.4
  PASS   context_recall           0.985 [0.956, 1.000]   >= 0.9
  PASS   mrr                      0.971 [0.926, 1.000]   >= 0.85
  PASS   refusal_correctness      1.000 [0.921, 1.000]   >= 0.95    borderline
  PASS   latency_p95_ms            2732                  <= 5000
failing results (1):
  q23   context_recall   FAIL   retrieved 5 chunks from 'Working Remotely' and none from 'vacation-and-sick-leave', which holds the answer
report: https://ai-eval-dashboard.onrender.com/#/runs/494a64248c5b43db9866cc42e75431c1
```

```console
$ ai-eval result 667702c8faaf4db086d2b493b79526cd
run 667702c8 COMPLETED: NOT CERTIFIED (exit code 1)
gates:
  PASS   context_precision_at_k   0.524 [0.453, 0.600]   >= 0.3
  PASS   context_recall           0.985 [0.956, 1.000]   >= 0.8
  PASS   mrr                      0.971 [0.926, 1.000]   >= 0.7
  PASS   refusal_correctness      1.000 [1.000, 1.000]   >= 0.85
  FAIL   latency_p95_ms            3143                  <= 2000
failing results (1):
  q23   context_recall   FAIL   retrieved 5 chunks from 'Working Remotely' and none from 'vacation-and-sick-leave', which holds the answer
```

Abridged: the full output also names the dataset checksum and the policy.

**The two runs were scored by different core versions:**
- **The certified run, core 0.2.0.** Refusal's 45/45 carries a Wilson interval,
  0.921–1.000, so its 0.95 gate is flagged **borderline**: 45 cases cannot rule out a
  rate below 0.95. It still passes; the flag warns, it does not fail.
- **The not-certified run, core 0.1.0.** It shows the old point interval 1.000–1.000
  (W-7). Each run's manifest records its core version.

| Run | Policy | Core | Decision |
|---|---|---|---|
| [`494a6424`](https://ai-eval-dashboard.onrender.com/#/runs/494a64248c5b43db9866cc42e75431c1) | `rag-release` v1 | 0.2.0 | **Certified**, exit 0, refusal borderline |
| [`667702c8`](https://ai-eval-dashboard.onrender.com/#/runs/667702c8faaf4db086d2b493b79526cd) | `rag-illustrative` v0 | 0.1.0 | **Not certified** on latency, exit 1 |

- **Certified does not mean every case passed.** q23 fails recall in both runs. The
  release gate is on the aggregate, and the report keeps the failing case visible:
  it is two clicks from the runs list.
- **Exit code 2** means no verdict could be obtained: an unreachable API, a refused
  key, an unknown name, or a run that did not finish in time.

### Local pass and fail under the same policy

Both controls use `rag-release` v2, core 0.3.0, the same 45-case benchmark, seed,
and check configuration. The label-based oracle certifies. The always-answering
fixture fails pooled refusal (34/45). These are synthetic target responses.

```bash
(cd backend && .venv/bin/python -m pytest -q tests/integration/test_release_policy_examples.py)
```

### Live v2 certification

The production run certified with exit 0 on the published 45-case set. Warm-call
p95 was 2,621 ms, with zero errors and borderline pooled refusal at 45/45. The
evaluator and target both recorded build `be92682`.
[Dashboard report](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb) ·
[Stored API report](https://ai-eval-api-y9jf.onrender.com/runs/3c4f37297a1e4da2a7c72473d057ecdb/report) ·
[Release record](.plans/FINAL_RELEASE_CHECKLIST.md#stage-5--production-release)

- The bot correctly refused the daily meal per-diem question. The retrieval
  checks were not applicable. [u01 case evidence](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb/cases/u01)
- Document recall@5 failed at 0.50. All five chunks came from *Working Remotely*,
  leaving out *Vacation and Sick Leave*. [q23 case evidence](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb/cases/q23)

## Run it locally

**Prerequisites:**
- Python 3.11 or later.
- Node 20 for the dashboard. Vite 6 is used because Vite 7 needs Node 20.19 or
  later.
- `make`.
- An OpenRouter API key, only if you want the LLM version of the bot.

```bash
make setup          # creates backend/.venv; installs the backend and the demo bot with dev tools
cp .env.example .env   # optional: fill in only what you use (see the file)

# Start each service in a separate terminal.
EVAL_CORS_ORIGINS=http://127.0.0.1:5173 make api  # API on :8000, SQLite in backend/dev.db, OpenAPI at /docs
make dashboard      # open http://127.0.0.1:5173 for the local dashboard
make rag-demo       # demo bot, no LLM (extractive baseline), on http://127.0.0.1:8001
make rag-demo-llm   # demo bot with the pinned LLM on http://127.0.0.1:8002 (needs OPENROUTER_API_KEY)
make rag-eval       # run the 45 questions against :8002 and print metrics (illustrative policy, not a certification)

# Load the question set into an API as a draft; every case starts UNREVIEWED
backend/.venv/bin/python scripts/import_testset.py --file data/testsets/rag-policy-v1.jsonl \
    --name rag-policy-v1 --plugin rag --generator-model claude-opus-5-5

# Certify against the deployed service
EVAL_API_KEY=... backend/.venv/bin/ai-eval run --app clef-rag-bot-v2 --dataset rag-policy-v1 --version 1 --policy rag-release --seed 7
backend/.venv/bin/ai-eval result <run-id>   # the verdict of an existing run; no key needed
```

A local run needs three things in its API:
- **a registered application** (`POST /applications`);
- **a published dataset version:** use **Create test set** on Runs or import a
  draft with the CLI script. Review each case in Datasets and publish the version.
  A review applies to the displayed case revision. A stale review prompts a
  comparison and a fresh decision;
- **a policy** from `configs/policies/`.

To start a local run with the CLI, point `ai-eval --api http://127.0.0.1:8000`
at the local API and use the registered local application name. Set the same
`EVAL_API_KEY` for `make api` and for CLI commands that write to the API.

`docs/DEPLOYMENT.md` covers the deployed set-up step by step.

## Setup and API dependencies

| Dependency | Used for | Needed when |
|---|---|---|
| Python 3.11+: FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, httpx, PyYAML, psycopg 3 | The backend, the CLI and the demo bot | Always |
| Node 20: React 18, Vite 6, Vitest | The dashboard | Dashboard work |
| PostgreSQL (Neon in deployment) | Stores datasets, runs, observations, results, metrics, decisions | Deployment. Locally SQLite is the default, and on Render the backend refuses to start without `DATABASE_URL` |
| OpenRouter, `openai/gpt-4o-mini-2024-07-18` | The bot's answers (provider, temperature, seed, schema and prompt pinned) | LLM mode only. Each 45-question run costs under $0.01 |
| Render (free plan, `render.yaml` Blueprint) | Hosting for the bot, the API and the dashboard | Deployment |

**Environment variables** (`.env.example`):
- **`OPENROUTER_API_KEY`:** for the LLM bot.
- **`EVAL_API_KEY`:** the operator key for writes. Required in production and
  whenever a target bearer token is configured.
- **`EVAL_CORS_ORIGINS`:** browser origins the API accepts, such as
  `http://127.0.0.1:5173` for the local dashboard.
- **`EVAL_TARGET_<NAME>`** and **`EVAL_TARGET_<NAME>_URL`:** a target's bearer token,
  and the only URL prefix it may be sent to.
- **`DATABASE_URL`:** the database.

Secrets never go in the repository, in application configs or in stored
observations.

**The HTTP API** (full schema at `/docs`):
- **Datasets:** `/datasets`, `/versions/{id}/cases`, `/cases/{id}/review` and
  `/versions/{id}/publish`.
- **Applications:** `/applications`.
- **Runs:** `/runs`, `/runs/{id}`, `/runs/{id}/results` and
  `/runs/{id}/observations/{case_key}`.
- **Catalogue:** `/policies`, `/plugins` and `/health`.

## Run the tests

```bash
make test           # backend and demo bot; PostgreSQL tests need TEST_DATABASE_URL
make lint           # ruff
make frontend-test  # dashboard tests, typecheck and production build
```

- **PostgreSQL tests.** They run with `TEST_DATABASE_URL` set to a disposable
  PostgreSQL database. The hardening integration suite included all 25 PostgreSQL tests.
- **Mutation check.** Run `backend/.venv/bin/python scripts/mutation_check.py`
  in a disposable checkout because it temporarily modifies source files.
- **CI.** `.github/workflows/ci.yml` runs the backend and dashboard jobs on
  pushes and pull requests. Documentation-only commits can skip these jobs.
- **Requirement coverage.** `docs/ACCEPTANCE_CRITERIA.md` maps every required
  behaviour to the test that proves it.

## Documentation

| Document | What |
|---|---|
| [docs/TECHNICAL.md](docs/TECHNICAL.md) | Technical documentation: problem framing, assumptions, option and data, the flow, decisions and trade-offs, what was cut |
| [docs/ARCHITECTURE_DIAGRAM.md](docs/ARCHITECTURE_DIAGRAM.md) | Architecture diagram: components, where the core ends, one run |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Module design, contracts, verdict and certification semantics |
| [docs/REFLECTION.md](docs/REFLECTION.md) | Research and reflection |
| [AI_LOG.md](AI_LOG.md) | AI tools used, the prompts that mattered, where the AI was wrong and how it was caught |
| [docs/decisions/](docs/decisions/) | Architecture decision records |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md), [docs/ACCEPTANCE_CRITERIA.md](docs/ACCEPTANCE_CRITERIA.md) | The brief as numbered requirements, and the tests that prove them |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | How the three services and the database are deployed |
| [docs/TASKS.md](docs/TASKS.md) | Progress and open items |
| `AGENTS.md`, `CLAUDE.md`, `.claude/` | Rules, agents, skills and hooks written for the AI tools |

## Where the code is

| Path | What |
|------|------|
| `backend/app/core/` | The generic core: contracts, registry, orchestrator, aggregation, certification, hashing |
| `backend/app/plugins/rag/` | Option A: the HTTP connector and six RAG checks |
| `backend/app/plugins/classifier/` | The minimal second plugin: a prediction connector, accuracy, AUC and the selection-rate ratio |
| `backend/app/services/`, `persistence/`, `api/` | Dataset lifecycle, runs, storage and the HTTP API |
| `backend/app/cli.py` | The `ai-eval` command |
| `applications/rag_demo/` | The application under test, a separate deployable |
| `frontend/` | The dashboard |
| `configs/policies/` | Release policies (`rag-release-v2.yaml`); superseded ones in `superseded/` |
| `data/` | The corpus and the question set |
| `backend/tests/architecture/` | Tests that keep the core free of application knowledge |

## Future features and optimisations

- **Correctness of what is reported:**
  - **Gate refusal separately for answerable and unanswerable questions.** The
    report already shows each subgroup. Separate thresholds would catch failure
    rates that the pooled gate can hide.
  - **Check passage support for each claim in the answer.** The document-label
    checks can identify a missing source, as q23 shows. A passage-level check
    could also identify which claims lack support in the retrieved text.
- **Extensibility:** Options B and C in depth. That includes a deployed classifier
  with F1, calibration, PSI and the equal-opportunity gap.
- **Robustness of the test set:** paraphrased and metamorphic questions, because the
  current wording favours BM25. A test set that is not written by the same model
  that read the documents.
- **Operations:**
  - resumable runs with leases between processes;
  - a paid instance, so nothing sleeps;
  - user accounts instead of one operator key;
  - a CI step that runs `ai-eval` on every release candidate and blocks on any exit
    code but 0.

## Data

- **The corpus.** `data/corpus/clef-handbook/` is the
  [Clef employee handbook](https://github.com/clef/handbook) (CC0-1.0, commit
  `a9a576eb`), copied unmodified with per-file checksums.
- **The question set.** `data/testsets/rag-policy-v1.jsonl` was written by an LLM
  for this project and reviewed by a person: 39 approved and 6 corrected. Its
  published checksum matches the file. Its README has the provenance.
