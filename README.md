# AI evaluation and release-certification service

A pattern-agnostic service that runs frozen test sets against an AI application,
scores them with honest verdicts (pass / fail / not applicable / error), and
decides certified or not certified.

**Status:** the evaluation core, the dataset lifecycle, Option A (RAG), the stored
runs and API, the dashboard and the CLI are done and deployed. The minimal classifier
plugin and the written deliverables come next (`docs/TASKS.md`).

**What is deployed:**
- **The demo RAG bot** answers over 38 public policy documents with a pinned LLM
  (`openai/gpt-4o-mini-2024-07-18` via OpenRouter). It runs on Render's free plan at
  <https://clef-rag-bot.onrender.com>; `/health` is public, `/query` needs a bearer
  token. A no-LLM extractive baseline runs locally.
- **The evaluation API** stores every run, at <https://ai-eval-api-y9jf.onrender.com>,
  on Render with Neon PostgreSQL. Reads are public; writes need the operator key.
- **The dashboard,** <https://ai-eval-dashboard.onrender.com>, shows runs, reports, the
  two-click path from a failure to its evidence, and dataset review.
- **The 45 questions** were reviewed by a human and published as `rag-policy-v1` v1.

See `docs/DEPLOYMENT.md` for how it is deployed.

## Example runs on the deployed service

Both runs use the same bot and the same published question set (`rag-policy-v1` v1).

| Run | Policy | Decision | Why |
|---|---|---|---|
| [`dc34a04b`](https://ai-eval-dashboard.onrender.com/#/runs/dc34a04b41244332a42cdb8f71e2ccc6) | `rag-release` v1, the owner's thresholds | **Certified**, exit 0 | Every gate passes: precision@5 0.524, recall 0.985, MRR 0.971, refusal 45/45, p95 3,336 ms ≤ 5,000 |
| [`667702c8`](https://ai-eval-dashboard.onrender.com/#/runs/667702c8faaf4db086d2b493b79526cd) | `rag-illustrative` v0, superseded | **Not certified**, exit 1 | p95 3,143 ms breaks the placeholder 2,000 ms limit |

- **Certified does not mean every case passed.** In the certified run, q23 still fails
  context recall: it retrieved the remote-work policy, not the vacation policy that
  holds the answer. The report reaches that case and its evidence in two clicks.
- **The not-certified run used the policy the owner replaced.** No run has yet been
  not certified under `rag-release` (TASKS).

## Run the tests

```bash
make setup   # Python 3.11+: creates backend/.venv and installs dev dependencies
make test
make lint
make api            # evaluation API on http://127.0.0.1:8000 (OpenAPI docs at /docs)
make dashboard      # dashboard on http://127.0.0.1:5173 against the local API (Node 20)
make frontend-test  # dashboard tests and production build
EVAL_API_KEY=... backend/.venv/bin/ai-eval run --app clef-rag-bot --dataset rag-policy-v1 \
    --policy rag-release   # certify against the deployed service: exit 0 certified, 1 not, 2 no verdict
backend/.venv/bin/python scripts/import_testset.py --file data/testsets/rag-policy-v1.jsonl \
    --name rag-policy-v1 --plugin rag --generator-model claude-opus-5-5   # loads cases UNREVIEWED
make rag-demo       # demo RAG bot, no LLM, on http://127.0.0.1:8001 (POST /query, GET /health)
make rag-demo-llm   # same bot answering with the pinned LLM on :8002 (needs OPENROUTER_API_KEY, see .env.example)
make rag-eval       # run the 45 draft questions against :8002 (illustrative policy; not a certification)
make rag-eval-render   # the deployed bot; token from the macOS keychain (docs/DEPLOYMENT.md)
backend/.venv/bin/python scripts/mutation_check.py   # proves the tests catch injected bugs
```

## Where things are

| Path | What |
|------|------|
| `backend/app/core/` | The generic core: contracts, registry, orchestrator, aggregation, certification, hashing |
| `backend/app/plugins/` | Application plugins (connector + checks), one package per pattern |
| `backend/tests/architecture/` | Tests that keep the core free of application knowledge |
| `docs/REQUIREMENTS.md` | The brief as numbered requirements |
| `docs/ARCHITECTURE.md` | Design, flow of a run, verdict and certification semantics |
| `docs/ACCEPTANCE_CRITERIA.md` | Required behaviours mapped to the tests that prove them |
| `render.yaml`, `docs/DEPLOYMENT.md` | Render Blueprint and the deploy steps |
| `frontend/` | The dashboard: runs, reports, case evidence, dataset review |
| `AGENTS.md`, `CLAUDE.md`, `.claude/` | Instructions, rules, agents, skills and hooks for AI-assisted development |
| `AI_LOG.md` | How AI was used, including where it was wrong |

## Data

`data/corpus/clef-handbook/` is the [Clef employee handbook](https://github.com/clef/handbook)
(CC0-1.0, commit `a9a576eb`), copied unmodified with per-file checksums.
`data/testsets/rag-policy-v1.jsonl` is a draft question set written for this
project; see its README for provenance and review status.
