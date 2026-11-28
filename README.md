# AI evaluation and release-certification service

A pattern-agnostic service that runs frozen test sets against an AI application,
scores them with honest verdicts (pass / fail / not applicable / error), and
decides certified or not certified.

**Status:** Phases 1–2 (evaluation core, dataset lifecycle) done. Option A in
progress: demo RAG bot over 38 public policy documents, RAG plugin with four
checks, and a 45-question draft test set awaiting human review. The bot answers
with a pinned LLM (`openai/gpt-4o-mini-2024-07-18` via OpenRouter) or a no-LLM
extractive baseline. The bot is deployed on Render's free plan at
<https://clef-rag-bot.onrender.com> (`/health` is public; `/query` needs a bearer
token). **Dashboard: <https://ai-eval-dashboard.onrender.com>.** It shows runs, reports, the two-click path from a failure to
its evidence, and dataset review.

The evaluation API stores every run (Phase 3, ADR 0009) and is deployed at
<https://ai-eval-api-y9jf.onrender.com>, on Render with Neon PostgreSQL. Reads are public; writes need the
operator key. The 45 questions are loaded there, unreviewed, waiting for human
review. Dashboard and CLI
come next. See
`docs/TASKS.md` and `docs/DEPLOYMENT.md`.

## Run the tests

```bash
make setup   # Python 3.11+: creates backend/.venv and installs dev dependencies
make test
make lint
make api            # evaluation API on http://127.0.0.1:8000 (OpenAPI docs at /docs)
make dashboard      # dashboard on http://127.0.0.1:5173 against the local API (Node 20)
make frontend-test  # dashboard tests and production build
EVAL_API_KEY=... backend/.venv/bin/ai-eval run --app clef-rag-bot --dataset rag-policy-v1 \
    --policy rag-illustrative   # certify against the deployed service: exit 0 certified, 1 not, 2 no verdict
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
