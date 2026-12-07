.DEFAULT_GOAL := help

UV ?= uv

.PHONY: help setup app test validate verify-evidence check review

help:
	@printf '%s\n' \
	  'make setup     Install dependencies from uv.lock' \
	  'make app       Start the agent app on port 8501' \
	  'make test      Run offline tests without real model calls' \
	  'make validate  Validate evaluation scenarios, human labels and monitoring scenarios' \
	  'make verify-evidence  Recalculate saved evaluation and monitoring results offline' \
	  'make check     Run offline tests, input validations and saved evidence checks' \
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

verify-evidence:
	$(UV) run --locked python -m evals.verify_saved

check: test validate verify-evidence

review:
	$(UV) run --locked streamlit run label_evals.py --server.port 8502
