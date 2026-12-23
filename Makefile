PYTHON ?= python3
VENV ?= .venv
STAMP := $(VENV)/.installed

.PHONY: venv install test run

venv: $(VENV)/bin/python

install: $(STAMP)

$(VENV)/bin/python:
	$(PYTHON) -m venv $(VENV)

# Reinstall only when the dependency manifest changes.
$(STAMP): pyproject.toml | $(VENV)/bin/python
	$(VENV)/bin/python -m pip install -e ".[dev]"
	touch $(STAMP)

test: install
	$(VENV)/bin/python -m pytest -q

run: install
	$(VENV)/bin/aes run --scenario scenarios/example.yaml --out out
