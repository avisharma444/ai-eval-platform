VENV := backend/.venv
PY := $(VENV)/bin/python

.PHONY: setup test lint

setup:
	python3 -m venv $(VENV)
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install --quiet -e "backend[dev]"

test:
	cd backend && .venv/bin/python -m pytest -q

lint:
	$(VENV)/bin/ruff check backend
