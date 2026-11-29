# FinInvariant developer entry points.
#   make setup     create .venv with pinned dev dependencies
#   make check     format check, lint, type check, tests
#   make smoke     one-command local smoke test (validate + demo)
#   make bench     one-command benchmark run on the dev split (no paid APIs)
#   make paper     build paper/main.pdf (needs latexmk)

PY ?= .venv/bin/python

.PHONY: setup check test smoke bench paper clean

setup:
	uv venv --python 3.12 .venv
	uv pip install --python $(PY) -r requirements-dev.lock -e .

check:
	$(PY) -m ruff format --check fininvariant tests scripts experiments/scripts
	$(PY) -m ruff check fininvariant tests scripts experiments/scripts
	$(PY) -m mypy
	$(PY) -m pytest --cov=fininvariant --cov-report=term --cov-report=xml

test:
	$(PY) -m pytest

smoke:
	$(PY) -m fininvariant.cli.main validate
	$(PY) -m fininvariant.cli.main demo

bench:
	$(PY) experiments/scripts/run_instrument.py

paper:
	$(PY) experiments/scripts/make_tables.py
	$(PY) scripts/verify_claims.py
	cd paper && latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache coverage.xml htmlcov
