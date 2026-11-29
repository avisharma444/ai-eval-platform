# AI Evaluation Platform

Release certification for AI applications, with a dashboard that traces each
decision back to the case, check, and stored response. One evaluator covers all
three application patterns required by StatusNeo HR.

| Option | Target | Evaluation |
|---|---|---|
| A | Clef handbook RAG chatbot | Retrieval, refusal and warm-call latency |
| B | Synthetic bank FAQ assistant with OpenAI-compatible streaming | Multi-turn goal completion, over-refusal, under-refusal and first-token latency |
| C | Logistic regression and random forest on UCI German Credit | AUC, F1, accuracy, calibration, fairness and score drift |

[Current verification status](docs/COMPLIANCE.md) · [Scope decision](docs/decisions/0013-require-all-three-options.md)

**[Live dashboard](https://ai-eval-dashboard.onrender.com) · [Certified v2 report](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb) · [Architecture](#architecture) · [API docs](https://ai-eval-api-y9jf.onrender.com/docs)**

## Live v2 certification

**Certified · exit 0 · 45 reviewed cases · zero errors · 2,621 ms warm-call p95**

The dashboard shows the frozen policy and dataset, the evaluator and target
builds, and which release gates passed. Open any failing case from the report
to see its expected result, the check's reason, and the raw response.

[![Live dashboard showing the certified v2 decision, frozen policy, and release gates](docs/images/certified-report.png)](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb)

The run evaluated published dataset `rag-policy-v1` v1 under `rag-release` v2.
Pooled refusal passed on 45/45 cases. Its 95% Wilson interval was 0.921–1.000,
so the 0.95 gate is marked borderline. Document recall averaged 0.985 against
a 0.90 gate, and the case that missed a source remains visible.
[Stored API report](https://ai-eval-api-y9jf.onrender.com/runs/3c4f37297a1e4da2a7c72473d057ecdb/report) ·
[Production release record](.plans/FINAL_RELEASE_CHECKLIST.md#stage-5--production-release)

## Live results for Options B and C

| Target | Published cases | Release decision |
|---|---:|---|
| Harbor Finch FAQ | 24 conversations | [Run 1](https://ai-eval-dashboard.onrender.com/#/runs/a2d8086b34124da19da0a22bdc06ead7) and [run 2](https://ai-eval-dashboard.onrender.com/#/runs/db4fe93a1f674f7ab326b19b971ada15) both **not certified**, exit 1. Goal completion was 75% against an 80% minimum. |
| German Credit logistic regression | 200 held-out cases | [Certified](https://ai-eval-dashboard.onrender.com/#/runs/69f7b0bcd94a44829bed5fbb817667ae), exit 0. ROC AUC 0.7870, F1 0.8281, accuracy 75.5%. |
| German Credit random forest | 200 held-out cases | [Certified](https://ai-eval-dashboard.onrender.com/#/runs/00bcdce34bb74a6ba5ad4aca0679c040), exit 0. ROC AUC 0.7863, F1 0.8401, accuracy 74.5%. |

The FAQ runs matched on all 72 behavioral verdicts and scores. Reply wording
changed on 24 of 66 turns, and first-token p95 moved from 1,801 ms to 1,659 ms.
Both classifiers passed all seven gates, including calibration, fairness and PSI.
[Full metrics, intervals and evidence](docs/RELEASE_RESULTS.md)

## Architecture

```mermaid
flowchart TD
    Clients["React dashboard · CLI"]
    Store[("Neon PostgreSQL<br/>Datasets and evidence")]
    Target["Option A target<br/>Clef RAG bot"]
    NewTargets["Options B and C targets<br/>FAQ and two credit models"]
    Model["OpenRouter LLM<br/>Pinned GPT-4o mini"]

    subgraph Evaluator["FastAPI evaluator"]
        Service["Run service<br/>Dataset and policy"]
        Core["Application-agnostic core<br/>Execute · aggregate · certify"]
        Plugin["RAG · Conversation · Classifier<br/>Connectors and checks"]
        Service --> Core
        Core <-->|"contracts"| Plugin
    end

    Clients <-->|"HTTPS"| Evaluator
    Service <--> Store
    Plugin <-->|"HTTPS"| Target
    Plugin <-->|"HTTPS"| NewTargets
    Target <--> Model
    NewTargets <-->|"FAQ generation"| Model
```

- The **core** verifies the reviewed dataset's checksum, times connector calls, aggregates check results with uncertainty where supported, and applies the policy.
- The **Option A plugin** computes document-label precision, recall, MRR, and refusal in code. The pinned LLM (`openai/gpt-4o-mini-2024-07-18`) generates the bot's answers.
- The **conversation plugin** records each turn and measures time to its first visible token. The **classifier plugin** compares both model endpoints on the same held-out data and uses model-specific validation scores for PSI.
- The **run service** stores observations, check results, metrics, and decisions separately.

[Detailed component and sequence diagrams](docs/ARCHITECTURE_DIAGRAM.md) ·
[Core contracts and verdict semantics](docs/ARCHITECTURE.md) ·
[Scope, data, and trade-offs](docs/TECHNICAL.md)

## Example inputs and outputs

Two cases from the same v2 run show what the evidence looks like.

| Case | Input and expected behavior | Stored result |
|---|---|---|
| [`u01` · Correct refusal](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb/cases/u01) | “What is the daily meal per diem when travelling on business?” The handbook has no answer, so the bot should refuse. | “I can't answer that from the Clef handbook.” Refusal **passed**. Retrieval checks were **not applicable** and excluded from the retrieval averages. |
| [`q23` · Retrieval failure](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb/cases/q23) | “How much notice must I give the team before a vacation, and before an extended remote work period?” The case labels *Vacation and Sick Leave* and *Working Remotely*. | All five returned chunks came from *Working Remotely*. Document recall **failed at 0.50**. Document-label precision and MRR both passed at 1.0. |

[![Case q23 showing the two labelled documents, failed recall check, and returned answer](docs/images/q23-evidence.png)](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb/cases/q23)

### Historical deployed runs

| Report | Policy | Outcome |
|---|---|---|
| [`494a6424`](https://ai-eval-dashboard.onrender.com/#/runs/494a64248c5b43db9866cc42e75431c1) | `rag-release` v1 | **Certified**, exit 0. Warm-call p95 was 2,732 ms against a 5,000 ms limit. |
| [`667702c8`](https://ai-eval-dashboard.onrender.com/#/runs/667702c8faaf4db086d2b493b79526cd) | `rag-illustrative` v0 | **Not certified**, exit 1. Warm-call p95 was 3,143 ms against a 2,000 ms limit. |

The local v2 controls also demonstrate both decisions under the same policy and
dataset: the label-based oracle certifies and the always-answering fixture
fails the pooled refusal gate.
[Controlled examples](backend/tests/integration/test_release_policy_examples.py)

## Live service

| Component | URL |
|---|---|
| Frontend | [Dashboard](https://ai-eval-dashboard.onrender.com) |
| Backend | [Evaluation API](https://ai-eval-api-y9jf.onrender.com) · [OpenAPI docs](https://ai-eval-api-y9jf.onrender.com/docs) |
| Option A target | [Clef RAG bot](https://clef-rag-bot.onrender.com/health) |
| Options B and C targets | [FAQ assistant and German Credit models](https://ai-eval-pattern-targets.onrender.com/health) |

Dashboard and report reads are public. API writes and the two LLM targets require
separate bearer credentials. Both prediction endpoints are public for benchmark
use. Render's free web services may take a minute to wake after inactivity.

The B and C release runs used human-reviewed, published version 1 datasets.
[Option B conversations](https://ai-eval-dashboard.onrender.com/#/versions/c7a3fa0825f74ceead4693868378613b) ·
[Option C held-out cases](https://ai-eval-dashboard.onrender.com/#/versions/94d636fc0e5b4d26bb2d6aca761d7c42).
[Deployment guide](docs/DEPLOYMENT.md)

## Run it locally

Install Python 3.11, Node 20 and `make`. Run `make setup`, then start the
services in separate terminals.

```bash
make setup
EVAL_CORS_ORIGINS=http://127.0.0.1:5173 make api
make dashboard
make rag-demo
```

Open the dashboard at `http://127.0.0.1:5173`. The local API uses SQLite by
default and exposes OpenAPI docs at `http://127.0.0.1:8000/docs`. The extractive
RAG bot serves `http://127.0.0.1:8001/query` without an OpenRouter key. For the
LLM bot on port 8002, set `OPENROUTER_API_KEY` and run `make rag-demo-llm`.

For Options B and C, run `make pattern-targets`. The service listens on port
8003 and serves both the streaming assistant and the prediction endpoints.
[Local setup, registration and run commands](docs/DEPLOYMENT.md#4-combined-conversation-and-classifier-targets).

### Start a local RAG evaluation

1. Register the local bot with the `rag` plugin.

   ```bash
   curl --fail-with-body http://127.0.0.1:8000/applications \
     -H 'Content-Type: application/json' \
     -d '{"name":"local-rag","plugin_id":"rag","connector_id":"http",
          "connector_config":{"url":"http://127.0.0.1:8001/query"}}'
   ```

   If you configured an operator key, send it as a bearer token.

2. Create a draft in the dashboard or import the supplied cases.

   ```bash
   backend/.venv/bin/python scripts/import_testset.py \
     --file data/testsets/rag-policy-v1.jsonl --name rag-policy-v1 \
     --plugin rag --generator-model claude-opus-5-5
   ```

3. Review every case in **Datasets**, publish the version, then select the
   application, dataset, and `rag-release` policy in **Runs**.

For a CLI write, configure the same `EVAL_API_KEY` for the API and CLI. The
`result` command reads an existing report. Exit codes are 0 for certified, 1
for not certified, and 2 if a verdict is unavailable.

```bash
backend/.venv/bin/ai-eval --api http://127.0.0.1:8000 run \
  --app local-rag --dataset rag-policy-v1 \
  --version 1 --policy rag-release --seed 7
backend/.venv/bin/ai-eval result 3c4f37297a1e4da2a7c72473d057ecdb
```

## Setup and API dependencies

| Dependency | Use |
|---|---|
| FastAPI, Pydantic, httpx, PyYAML | API, connector calls, validation and policy loading |
| SQLAlchemy, Alembic, psycopg | Persistence and migrations, with SQLite locally and Neon PostgreSQL in production |
| React, Vite, Vitest | Dashboard, build, and frontend tests |
| OpenRouter and Render | LLM generation and hosted services |

Optional local settings are documented in [`.env.example`](.env.example).
`OPENROUTER_API_KEY` enables LLM mode. `EVAL_API_KEY` protects writes and is
required when configuring target tokens. `EVAL_CORS_ORIGINS` allows the browser
to call the API. `EVAL_TARGET_<NAME>` and its `_URL` companion constrain where
a target token is sent. Set `DATABASE_URL` to use PostgreSQL.
[API routes and schemas](https://ai-eval-api-y9jf.onrender.com/docs)

## Run the tests

```bash
make setup
make test           # evaluator, all three targets, and combined target
make lint           # Ruff
make frontend-test  # frontend tests, typecheck, and production build
```

Set `TEST_DATABASE_URL` to a disposable PostgreSQL database to include the
PostgreSQL integration tests.
[Requirement-to-test mapping](docs/ACCEPTANCE_CRITERIA.md) ·
[Release verification](.plans/FINAL_RELEASE_CHECKLIST.md)

## Future features and optimisations

- **Passage-level grounding.** Check whether individual claims are supported by
  retrieved passages, so the evidence can identify which part of an answer needs attention.
- **Separate refusal gates.** Apply thresholds to the two existing subgroup
  metrics so the pooled result can't hide a subgroup failure.
- **Stronger benchmarks.** Add independently written paraphrases and test
  sensitivity to wording that favors BM25 retrieval.
- **Operational resilience.** Add resumable runs and enforce the CLI verdict
  in release CI.

## Documentation

- [Technical write-up](docs/TECHNICAL.md) · [Architecture diagrams](docs/ARCHITECTURE_DIAGRAM.md) · [Architecture reference](docs/ARCHITECTURE.md)
- [AI log](AI_LOG.md) · [Research reflection](docs/REFLECTION.md) · [Requirements and submission status](docs/COMPLIANCE.md)
- [Live release results](docs/RELEASE_RESULTS.md) · [Benchmark provenance](data/testsets/README.md) · [Deployment guide](docs/DEPLOYMENT.md)
- [Five-minute demo plan](.plans/demo-runbook.md#five-minute-demo)
