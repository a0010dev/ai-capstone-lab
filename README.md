# Industrial Reporting Agent

A read-only industrial quality assistant built with PydanticAI and Streamlit.
Quality staff often depend on IT when existing reports do not answer a question.
This agent lets them compare periods, investigate manufacturing orders, explain
defect contributions and inspect precedents through four controlled tools.
Python calculates the metrics; the agent selects tools and explains the evidence.

## Demo

Saved screenshots show the application and monitoring without requiring an API
key or access to the Logfire project. Click an image to inspect the original.

**Bundled JSON backend, 4 December 2026.** The question asks which defect codes
explain January's defect occurrence rate. The response shows code contributions,
a supporting document, source metadata, usage, estimated cost and feedback.

[![Streamlit JSON demo showing January 2026 defect contributions, a source document and per-query usage](docs/images/json_backend.png)](docs/images/json_backend.png)

The displayed code counts agree with the bundled snapshot: 9 errors,
7 affected occurrences and 4 removed boards. The occurrence rate is
7 / 48 recorded TE passes = **14.58%**. This screenshot illustrates one interaction;
the [evaluation guide](docs/evaluation.md) reports quality across the saved dataset.

See the [Logfire dashboard screenshot](monitoring/README.md#dashboard-screenshot)
for the trace tree and session metrics, and the
[local SQL Server implementation](docs/architecture.md#local-sql-server-implementation)
for two additional captures using a separate backend.

## Version

The GitHub repository contains the complete supported implementation.

| Component | Selected version |
| --- | --- |
| Reporting agent | Evaluated `quality-baseline-01` policy; `gpt-4o-mini` by default |
| Backend | Deterministic JSON calculations; four typed async tools |
| Judge | Executor v4, verdict schema v2, prompt v2; `gpt-4o-mini` by default |
| App | Streamlit chat, native conversation history, tool evidence, feedback and traces |

`OPENAI_MODEL` and `OPENAI_JUDGE_MODEL` override the respective defaults; CLI
`--model` takes precedence. The strongest recorded judge alignment used
`gpt-6.2-sol` explicitly with executor v3. That recorded result does not describe
the default model or establish a fresh measurement of executor v4.
Later agent/prompt/model experiments did not establish a reliable overall gain,
so the evaluated baseline was retained. Historical evidence remains committed.

## Run

Install Python 3.13+ and [uv](https://docs.astral.sh/uv/getting-started/installation/):

```sh
git clone https://github.com/a0010dev/ai-capstone-lab.git
cd ai-capstone-lab
uv sync --locked
cp .env.example .env
# Set OPENAI_API_KEY in .env; do not overwrite an existing configuration.
uv run --locked streamlit run app.py --server.port 8501
```

On Windows, use `Copy-Item .env.example .env` if needed. Existing environment
variables take precedence. The app opens at http://localhost:8501. Agent requests
incur API usage; Logfire credentials are optional for normal operation.

Try: “Compare January and February 2026 defect rates and rejected boards.”
Then: “Which codes explain the change?” Inspect the tool evidence and retained
scope. Feedback is stored in an ignored database at `data/user_feedback.sqlite3`.

| Command | Purpose |
| --- | --- |
| `make setup` | Install locked dependencies |
| `make app` | Start the chat on port 8501 |
| `make review` | Review saved responses on port 8502 |
| `make test` | Run offline tests |
| `make validate` | Validate scenarios, labels and monitoring inputs |
| `make verify-evidence` | Recalculate saved judge metrics and reconcile recorded traces |
| `make check` | Run tests, input validation and evidence checks; no model calls |

After setup, `make check` verifies the project without API keys. If Make is not
available, use `uv run --locked pytest -m "not integration and not judge_calibration" -q`
and `uv run --locked python -m evals.verify_saved`; the
[evaluation guide](docs/evaluation.md#reproduce-the-workflow) lists the input checks.

## Data, results and limits

The committed runtime sources are `manufacturing_cases.json`, `defect_catalog.json`
and `quality_documents.json` under `data/`. Operational cases/documents are
synthetic at snapshot **2026-04-02**. The development ERP catalog is limited to
the five defects referenced by those cases and their four family headings.
The reproducible application uses this bundled snapshot. The separately documented
local SQL Server implementation has its own database; its backend and database access are
outside this repository. No public cloud application deployment is claimed.

Baseline evaluation: **50 scenarios, 54 turns, 35 human Good and 19 Bad**, including
one execution error. Best recorded judge agreement: **43/53 = 81.1%**. Judge
agreement is distinct from reporting-agent correctness; these are development
results, without held-out real-data validation.

Defect occurrence rates use TE passes, can exceed 100% and do not measure unique
boards. Programming quantities do not establish actual production. Attribution
does not prove root cause. Quantity/scope interpretation and dataset-availability
questions remain known weaknesses. See the guides below for rules and evidence.

## Reviewer references

Only three guides are needed beyond this README:

- [Architecture and tools](docs/architecture.md): execution path, calculations, safeguards and API example.
- [Evaluation](docs/evaluation.md): human labels, judge metrics, iterations and reproduction commands.
- [Monitoring](monitoring/README.md): trace processing, dashboard SQL and access.

For the saved monitoring run, select 2 December 2026, 20:14–20:17 Europe/Madrid
in the [Logfire project](https://logfire-eu.pydantic.dev/a0010dev/capstone).
`LOGFIRE_TOKEN` enables export; `LOGFIRE_READ_TOKEN` enables read-API verification.
Project access is required; the committed reports remain available independently.

## Code and supporting evidence

| Location | Responsibility |
| --- | --- |
| `app.py`, `est_prog/capstone_reporting/` | UI, agent, tools, backend, runtime and feedback |
| `data/` | Reproducible demo snapshot |
| `evals/`, `label_evals.py` | Batch collection, human review and judge |
| `evaluations/quality_reporting/` | Original eight scenarios and deterministic oracle |
| `monitoring/`, `tests/` | Operational reporting and verification |
| `submissions/` | Evaluation results, labels, source snapshots, monitoring and agent selection |

The [evidence index](submissions/README.md) locates the runs supporting the reported results.
These are supporting records, not additional setup instructions or active agents.

## Self-evaluation

| Criterion | Estimate | Evidence |
| --- | ---: | --- |
| Problem description | 2/2 | Problem, target users and reporting workflows described above |
| Knowledge base and retrieval | 1/2 | [Validated sources and retrieval tools](docs/architecture.md); no ranking benchmark comparing approaches |
| Agents and LLM | 3/3 | [Four documented tools](docs/architecture.md#four-tools), observed in saved real traces |
| Code organization | 2/2 | Modular Python package, separate UI, evaluation, monitoring and tests |
| Testing | 2/2 | Offline tests and saved-evidence checks; [live LLM judge workflow](docs/evaluation.md#reproduce-the-workflow) documented |
| Evaluation | 2–3/3 | [Human-labeled dataset and measured prompt/model iterations](docs/evaluation.md); tuning results are development comparisons |
| Monitoring | 2/2 | [Trace processing, dashboard access and screenshot](monitoring/README.md) |
| Reproducibility | 2/2 | Locked dependencies, bundled data and application/test/evaluation commands |

Base estimate: **16–17/18**. Supported bonuses: manual evaluation (2),
[user feedback](monitoring/README.md#user-feedback) (1), Makefile (1),
`uv` dependency management (1) and Streamlit UI (1). Conservative combined
estimate: **22–23 points**, subject to the reviewer's interpretation of tuning.

Scenario design used coding assistance, so the wholly hand-crafted dataset bonus
is not claimed. Automatic log-to-evaluation promotion, containers, CI/CD and cloud
application hosting are not included.
