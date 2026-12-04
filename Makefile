.DEFAULT_GOAL := help

UV ?= uv

.PHONY: help setup app test validate check review

help:
	@printf '%s\n' \
	  'make setup     Install dependencies from uv.lock' \
	  'make app       Start the agent app on port 8501' \
	  'make test      Run offline tests without real model calls' \
	  'make validate  Validate evaluation scenarios, human labels and monitoring scenarios' \
	  'make check     Run offline tests and all validations' \
	  'make review    Start human response review on port 8502'

setup:
	$(UV) sync --locked

app:
	$(UV) run --locked streamlit run app.py --server.port 8501

test:
	$(UV) run --locked pytest -m 'not integration and not judge_calibration' -q

validate:
	$(UV) run --locked python -m evals.scenario_batch --validate-only
	$(UV) run --locked python -m evals.judge --validate-only
	$(UV) run --locked python -m monitoring.collect --validate-only

check: test validate

review:
	$(UV) run --locked streamlit run label_evals.py --server.port 8502
