VENV := backend/.venv
PY := $(VENV)/bin/python

# Optional local secrets (git-ignored); see .env.example
-include .env
export OPENROUTER_API_KEY EVAL_TARGET_RAG_BOT_TOKEN

.PHONY: setup test lint rag-demo rag-demo-llm rag-eval

setup:
	python3 -m venv $(VENV)
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install --quiet -e "backend[dev]" -e "applications/rag_demo[dev]"

test:
	cd backend && .venv/bin/python -m pytest -q
	cd applications/rag_demo && ../../$(PY) -m pytest -q

lint:
	$(VENV)/bin/ruff check backend applications scripts

# Demo RAG bot without an LLM (extractive baseline) on http://127.0.0.1:8001
rag-demo:
	RAG_CORPUS_DIR=data/corpus/clef-handbook $(VENV)/bin/uvicorn --factory rag_demo.app:create_app --port 8001

# Demo RAG bot with the pinned LLM generator on http://127.0.0.1:8002 (needs OPENROUTER_API_KEY)
rag-demo-llm:
	@test -n "$$OPENROUTER_API_KEY" || { echo "OPENROUTER_API_KEY is not set (see .env.example)"; exit 1; }
	RAG_GENERATOR=llm RAG_CORPUS_DIR=data/corpus/clef-handbook $(VENV)/bin/uvicorn --factory rag_demo.app:create_app --port 8002

# Evaluate a running bot with the draft question set (illustrative, not a certification).
# The deployed bot: make rag-eval URL=https://<service>.onrender.com/query, with
# EVAL_TARGET_RAG_BOT_TOKEN set (docs/DEPLOYMENT.md); the token is sent when it is set.
rag-eval:
	$(PY) scripts/run_rag_eval.py --url $(or $(URL),http://127.0.0.1:8002/query) \
		$(if $(EVAL_TARGET_RAG_BOT_TOKEN),--auth-token-env EVAL_TARGET_RAG_BOT_TOKEN)
