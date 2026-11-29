VENV := backend/.venv
PY := $(VENV)/bin/python
PYTHON ?= python3

# Optional local secrets (git-ignored); see .env.example. Each is exported only when it
# has a value: a bare `export` passes undefined variables on as empty strings, and the
# API treats an empty EVAL_API_KEY as a startup error.
-include .env
SECRETS := OPENROUTER_API_KEY EVAL_TARGET_RAG_BOT_TOKEN EVAL_TARGET_RAG_BOT_TOKEN_URL EVAL_API_KEY \
	CONVERSATION_API_TOKEN EVAL_TARGET_CONVERSATION_TOKEN EVAL_TARGET_CONVERSATION_TOKEN_URL
$(foreach v,$(SECRETS),$(if $($(v)),$(eval export $(v))))

.PHONY: setup test lint api dashboard frontend-test rag-demo rag-demo-llm rag-eval rag-eval-render pattern-targets

setup:
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install --quiet -e "backend[dev]" -e "applications/rag_demo[dev]"
	$(PY) -m pip install --quiet -e "applications/assistant_demo[dev]" -e "applications/credit_demo[dev]" \
		-r applications/credit_demo/requirements-training.txt

test:
	cd backend && .venv/bin/python -m pytest -q
	cd applications/rag_demo && ../../$(PY) -m pytest -q
	cd applications/assistant_demo && ../../$(PY) -m pytest -q
	cd applications/credit_demo && ../../$(PY) -m pytest -q
	$(PY) -m pytest -q applications/pattern_targets/tests

lint:
	$(VENV)/bin/ruff check backend applications scripts

# Dashboard dev server on http://127.0.0.1:5173 against a local API (API=... to change).
# The deployed build talks to the deployed API by default (frontend/src/config.ts).
dashboard:
	cd frontend && npm install --no-audit --no-fund && VITE_API_URL=$(or $(API),http://127.0.0.1:8000) npm run dev

frontend-test:
	cd frontend && npm ci --no-audit --no-fund && npm test && npm run build

# Evaluation API on http://127.0.0.1:8000 (docs at /docs). SQLite in backend/dev.db
# unless DATABASE_URL is set; writes need EVAL_API_KEY when it is set.
api:
	cd backend && .venv/bin/alembic upgrade head && .venv/bin/uvicorn --factory app.api.main:create_app --port 8000

# Demo RAG bot without an LLM (extractive baseline) on http://127.0.0.1:8001
rag-demo:
	RAG_CORPUS_DIR=data/corpus/clef-handbook $(VENV)/bin/uvicorn --factory rag_demo.app:create_app --port 8001

# Demo RAG bot with the pinned LLM generator on http://127.0.0.1:8002 (needs OPENROUTER_API_KEY)
rag-demo-llm:
	@test -n "$$OPENROUTER_API_KEY" || { echo "OPENROUTER_API_KEY is not set (see .env.example)"; exit 1; }
	RAG_GENERATOR=llm RAG_CORPUS_DIR=data/corpus/clef-handbook $(VENV)/bin/uvicorn --factory rag_demo.app:create_app --port 8002

pattern-targets:
	$(PY) -m uvicorn --factory applications.pattern_targets.app:create_app --port 8003

# Evaluate a running bot with the draft question set (illustrative, not a certification).
# The deployed bot: make rag-eval URL=https://<service>.onrender.com/query, with
# EVAL_TARGET_RAG_BOT_TOKEN set (docs/DEPLOYMENT.md); the token is sent when it is set.
rag-eval:
	$(PY) scripts/run_rag_eval.py --url $(or $(URL),http://127.0.0.1:8002/query) \
		$(if $(EVAL_TARGET_RAG_BOT_TOKEN),--auth-token-env EVAL_TARGET_RAG_BOT_TOKEN)

# The deployed bot on Render, with its token read from the macOS keychain item
# ai-eval-platform-bot-token (docs/DEPLOYMENT.md). Wakes the bot first: a sleeping
# free instance can miss the connector's 30 s timeout.
RENDER_BOT := https://clef-rag-bot.onrender.com
rag-eval-render:
	@curl -s -o /dev/null --max-time 120 $(RENDER_BOT)/health
	EVAL_TARGET_RAG_BOT_TOKEN="$$(security find-generic-password -s ai-eval-platform-bot-token -w)" \
	EVAL_TARGET_RAG_BOT_TOKEN_URL=$(RENDER_BOT)/ \
		$(PY) scripts/run_rag_eval.py --url $(RENDER_BOT)/query --auth-token-env EVAL_TARGET_RAG_BOT_TOKEN
