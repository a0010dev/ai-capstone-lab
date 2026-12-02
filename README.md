# Industrial Reporting Agent

A read-only reporting agent over company data, built as an AI Engineering Buildcamp capstone project. It helps industrial company users answer business questions while keeping data access and calculations controlled and deterministic.

## The Problem

When industrial company users need information that is not covered by an existing report, they often have to describe their needs to IT, which retrieves the data and builds a report. This project aims to let users ask those questions directly and receive reliable answers from company data.

## What It Does

The agent interprets business questions and uses approved, read-only tools. The current backend queries synthetic inspection records; a future backend will query the company API. The tools control data access and perform deterministic calculations; the agent returns an answer with relevant totals and supporting detail.

For example, a user might ask: “Show the recorded affected-board quantities for TE and TV in September 2026,” then “And in October?” The UI carries forward the sections, year and metric. Production totals and validated defect rates are not currently available: inspected sample quantities must not be presented as total production, and error occurrences must not be labelled as affected boards.

Existing report requests and their expected results will form an evaluation set to test whether the agent returns the information users actually need and matches the established calculations.

## New quality backend and tools

The new reporting contract is implemented in
`est_prog/capstone_reporting/quality.py`, with validated inputs in
`quality_models.py`. Its three runtime sources live in `data/`:
`manufacturing_cases.json`, `defect_catalog.json`, and `quality_documents.json`.
The operational cases and documents are synthetic; the catalog is an export
from the development ERP. The snapshot date is 2026-04-02.

Four async functions are exported from `est_prog.capstone_reporting.tools`
and the package: `search_defect_catalog`, `analyze_quality`,
`get_quality_evidence`, and `find_quality_precedents`. `QUALITY_TOOLS` contains
these functions for registration with PydanticAI. The Streamlit chat uses this
backend through `run_quality_agent`.

The new PydanticAI investigator is implemented in `quality_agent.py`, with its
policy in `quality_instructions.py`. It registers exactly those four tools and
shares the execution, streaming, history and provider lifecycle in `agent.py`.
`quality_view.py` provides compact model-facing results without recalculating
anything: unused aggregates and full catalog gap lists are omitted, requested
metrics and evidence are preserved, and programming references are labelled
explicitly. Public backend/tool functions still return their complete results.
The default `gpt-4o-mini` uses temperature 0; other configured models retain their
provider defaults. Tool retries are limited to 2 and output corrections to 3.
The Streamlit entry point uses this investigator. You can also ask it directly
from the terminal:

```sh
uv run --locked python -m est_prog.capstone_reporting.quality_agent \
  "Compara gener i febrer de 2026: ha millorat la defectuositat i el rebuig?" \
  --today 2026-04-15

# Interactive conversation with native history; type sortir to end.
uv run --locked python -m est_prog.capstone_reporting.quality_agent
```

`OPENAI_API_KEY` is loaded from `.env`. `OPENAI_MODEL` defaults to `gpt-4o-mini`;
`--model` overrides it. These commands make paid API calls. `--json` includes
the answer, tools, usage and serialized message history. Python callers can use
`await run_quality_agent(...)` from `est_prog.capstone_reporting.quality_agent`,
with optional `today`, `message_history`, `on_event` and `max_rounds` (default 16).
The reference date defaults to the current Europe/Madrid calendar date. This
reference resolves relative questions; retrieved tools establish snapshot coverage.

The agent distinguishes occurrence rates, withdrawn boards, programming references,
OF cohort dates, section contributions and unconfirmed causes. Runtime validators
require source metadata after retrieval, reject answers based only on a final
tool error, request source evidence for investigations, reject invented fixture
citations and check displayed percentages against returned percentages with
rounding tolerance. These heuristic checks do not establish semantic correctness,
correct metric labels, relevance of citations or a sound causal interpretation.

The capstone scenario design is saved in [`evals/scenarios.csv`](evals/scenarios.csv):
50 English scenarios derived from the eight original use cases, with columns
`question,category,type`. It includes 16 happy paths, 8 phrasing variants,
10 edge cases, 6 out-of-scope requests and 10 breaking scenarios. The first eight
questions are English translations of the original package scenarios. Coverage
also includes F/E/P conversions, later partial tests, TE excess, Pareto shares
and truncation, zero-rejection cohorts, date handling, source integrity and instruction
injection. Routine questions generally leave interpretation to the agent.

Four scenarios have two turns, making 54 planned user turns in total. For those
rows, the `question` cell contains a JSON array of user prompts in order; other
rows contain a plain question. The batch must parse the CSV first, then execute
array items as separate turns sharing native agent history. Every scenario
starts a fresh conversation. Never send the array itself as one user prompt.
Use the fixed reference date **2026-04-15** (Europe/Madrid), so “last month” means
March 2026; this is separate from the data snapshot date of 2026-04-02.
The collected baseline is `submissions/evaluation-q1/quality-baseline-01`:
53 completed responses and one execution error across 54 attempted turns. The
CSV collector supports these conversations; the separate eight-case JSON runner
is retained.

[`evals/scenario_reference.csv`](evals/scenario_reference.csv) supplies the review
companion in the earlier batch format: `scenario_id,category,use_case,query,followups_json,reference_date,expected_behavior,reference_case,provenance`.
Here `category` is the scenario type and `use_case` is the topic from the submission
CSV. IDs are assigned by type and order; the two CSVs describe the same 50 scenarios
and 54 turns. Keep the mapping fixed for a collected batch.

`expected_behavior` gives proposed acceptance criteria, including per-turn criteria
for conversations. `reference_case` lists source paths with JSON pointers where
applicable. Numeric expectations come from the fixed oracle, with explicitly
derived code contributions and shares; document claims are checked against the
case documents. [`evals/business_contract.txt`](evals/business_contract.txt) is an
unchanged copy of the original supplied business contract. Conversation and source
handling criteria also reference the agent policy. No agent answers were used to
author these references. Provenance is `coding_assistant; human_review_pending`:
these are review aids, not human gold labels or completed evaluation results.
Accept equivalent wording and normal rounding. Operational answers must distinguish
synthetic data, dataset `capstone-quality-demo` and snapshot `2026-04-02`; catalog
descriptions originate in the development ERP. Only prompts and native prior
history may be sent to the reporting agent; acceptance criteria, source references
and other evaluator metadata must remain outside its input.

Collect the capstone batch using the executor adapted from
`backup/capstone-20261121-1740:evaluations/scenario_batch.py`:

```sh
# Validate both CSVs and count scenarios/turns; no model calls or API key needed.
uv run --locked python -m evals.scenario_batch --validate-only

# Collect real responses without a judge (API usage); output must be a new folder.
uv run --locked python -m evals.scenario_batch \
  --output submissions/evaluation-q1/quality-baseline-01

# Resume that same collection after an interruption.
uv run --locked python -m evals.scenario_batch \
  --output submissions/evaluation-q1/quality-baseline-01 --resume

# Offline collector checks, including history isolation and error preservation.
uv run --locked pytest tests/test_scenario_batch.py -q
```

The defaults are `evals/scenarios.csv`, `evals/scenario_reference.csv`,
`OPENAI_MODEL` (or `gpt-4o-mini`) and concurrency 2. Override them with
`--scenarios`, `--references`, `--model` and `--concurrency`. `.env` is loaded only
for collection. The collector calls the same `run_quality_agent` as Streamlit,
with each scenario's fixed reference date and a 16-request limit per turn.

Each run saves both input CSVs, `manifest.json`, frozen code/data under
`source_snapshot/`, one JSON per scenario, `results.csv` and `summary.json`.
The review CSV puts expected behavior and source references alongside each
collected answer. JSON records retain native history, usage, trace IDs and
streaming event counts; failures retain available tool activity and diagnostic
history. Completed turns are checkpointed immediately. Resume requires identical
inputs, runtime source/data, model and configuration, and verifies frozen copies.
If the process stopped between turns, a follow-up reuses saved history; expired
in-memory query handles must be refreshed by the agent through a new analysis.
Recorded errors are preserved and their follow-ups remain `not_run`; retrying
those scenarios requires a new run directory. Other scenarios continue normally.
An interrupted run may have only per-scenario checkpoints until resumed and
exported. Summaries count collection completion, not correctness; costs cover
completed turns only and failed attempts may incur additional usage. No judge or
human quality labels are generated by this collector.

Review a saved batch manually with the restored labeling app:

```sh
uv run --locked streamlit run label_evals.py --server.port 8502

# Offline storage and actual UI checks; no model calls.
uv run --locked pytest tests/test_labeling.py tests/test_labeling_app.py -q
```

The default run is `submissions/evaluation-q1/quality-baseline-01`; select another
directory in the sidebar or set `CAPSTONE_LABEL_RUN`. The app reads the batch's
frozen scenario/reference CSVs and checks their hashes against its manifest.
It shows the full question and answer, previous conversation turns, expected
behavior with provenance/source references, complete tool results and diagnostic
history for execution errors. It does not call an agent or load API credentials.

Enter a reviewer name or initials and click **Good** or **Bad**. For Bad, choose
a failure category and add evidence in the comment field. Labels and edits are
saved immediately to a separate CSV under
`submissions/evaluation-q2/<run-name>-<manifest-hash>/labels.csv` (override with
`CAPSTONE_LABELS_CSV`). Labels are bound to the manifest and reviewed evidence;
changed answers or tool evidence cannot silently inherit old labels. Reloading
resumes at the first pending human review. Error turns can be marked Bad, never
Good; unexecuted turns cannot be labeled. Nothing is automatically labeled.
The recorded batch remains unchanged, and previous runs' labels stay separate.

Review all 54 planned turns for a complete baseline. The submission summary can
be exported after at least 15 complete **human** reviews, categories for all Bad
labels and an English description of observed failure patterns. Patterns are
saved separately in `patterns.json`. The app downloads both the labels CSV and
an English report; assistant proposals, if present, retain their provenance until
the reviewer explicitly confirms Good or Bad. Editing a note alone does not
convert an assistant proposal into a human label.

The saved-answer judge is implemented in `evals/judge.py`, adapted from the
backup's holistic judge and `evaluations/judge_iteration.py`. Its versioned
English rubrics are [`v1`](evals/judge_prompt.txt) and
[`v2`](evals/judge_prompt_v2.txt), the current default. The shorter
[experimental v3](evals/judge_prompt_v3.txt) did not improve alignment and reduced
failure recall; v2 remains the selected prompt. The preserved runs and
executor changes are documented in [`evals/judge_iterations.md`](evals/judge_iterations.md). It evaluates
the current answer, prior-turn context, tool evidence, frozen original contract
and scenario guidance. Scenario expectations are review aids rather than an
exact-match checklist. Minor wording, verbosity or language issues do not
automatically imply Bad; substantive numerical, scope and causal errors do.

```sh
# Verify human labels, evidence bindings and the frozen contract; no API calls.
uv run --locked python -m evals.judge --validate-only

# Third run: prompt v2 with executor v3; paid judge calls only.
uv run --locked python -m evals.judge \
  --prompt evals/judge_prompt_v2.txt --model gpt-4o-mini \
  --output submissions/evaluation-q3/quality-judge-03

# Optional development sample or controlled prompt iteration (new output folder).
uv run --locked python -m evals.judge \
  --response-id happy_path_03:1 --response-id breaking_03:1 \
  --repeats 2 --output submissions/evaluation-q3/quality-judge-sample-01

# Offline judge harness and structured-output validation with local models.
uv run --locked pytest tests/test_quality_judge.py -q
```

Defaults select the current baseline, its run-bound labels CSV and the versioned
rubric. Use `--run`, `--labels`, `--prompt`, `--model`, `--concurrency` and
`--response-id` to override them. `OPENAI_JUDGE_MODEL` defaults to `gpt-4o-mini`;
collection of judge verdicts loads `.env`, while validation needs no credentials.
Every selected attempted turn must have a complete human label bound to the exact
saved evidence. Default validation currently finds 54 human labels: 35 Good,
19 Bad, including one execution error; it plans 53 model requests at one repeat.

The reporting agent is never rerun. Human labels, categories, reviewer names and
notes are excluded from every model request. A selected execution error receives
a deterministic Bad/execution_error record without a judge call and is excluded
from LLM agreement statistics. Judge outputs contain Good/Bad, an English
`reasoning` before `label`, primary failure category, exact answer quotations
and minor issues. Historical v1 verdicts keep their `explanation` field.
Executor v3 audits quotations after receiving a schema-valid verdict. Each quote
is marked `exact_match` or `unverified` in `quote_checks` and exported as
`quote_checks_json` in the CSV. Unverified quotes generate audit warnings without
retries or invalidating the verdict; they may reflect formatting changes or
invented text. Schema/category errors still retry. Inspect reasons and quote
warnings as well as label agreement; exact matching does not prove semantic correctness.

Each experiment requires a new directory and preserves `prompt.txt`, `contract.txt`,
label-free `inputs.json`, source snapshots (including the separate human-label
source), hashes/configuration in `manifest.json`, checkpointed verdict JSONs,
`comparison.csv` and `summary.json`. Judge request failures are recorded separately
from disagreements. Native `diagnostic_messages` preserve available judge outputs
and retry feedback, including on validation failures. The summary includes a
confusion matrix, false Good/false Bad counts, accuracy, Bad precision/recall,
LLM coverage, tokens and estimated cost for successful requests. Metrics exclude
judge errors and deterministic execution failures; undefined ratios are null.
`unverified_quotes` and `llm_verdicts_with_unverified_quotes` report citation warnings
separately from request errors and disagreements. It does
not modify the baseline or human labels. This is **development calibration**;
repetitions and prompt tuning on these reviewed cases do not establish held-out
judge accuracy. No live judge calibration result is claimed by the implementation
or its offline tests.

Run the eight original package scenarios with their fixed reference date:

```sh
# Real reporting model; deterministic trace checks, final prose not graded.
uv run --locked python -m evaluations.quality_reporting.run \
  --output submissions/quality-agent/my-run

# Also review final answers with a separate real LLM (additional API calls).
uv run --locked python -m evaluations.quality_reporting.run \
  --output submissions/quality-agent/my-reviewed-run --judge
```

The evaluator passes only the question to the reporting agent. Checks and
interpretations are available solely to the separate evaluator/judge. Results
include answers, full traces/history, trace failures, optional answer verdicts,
model configuration, source hashes and frozen source files. Existing output
directories are never overwritten. `--scenario ID` selects individual scenarios;
`OPENAI_JUDGE_MODEL` configures the judge (default `gpt-4o-mini`). A judge verdict
is explicitly uncalibrated automated review, not human validation or held-out
accuracy. Without `--judge`, a passed trace is not reported as an accepted answer.

OF date is the first TV-O02/YZ control, calculated before inclusive date filters.
All eligible partials and YZ error records of selected OF are included at the
snapshot. Defect rate is **affected occurrences / recorded TE passes × 100**,
can exceed 100%, and is null when TE is zero. It is not the percentage of
distinct defective boards. Rejection is additive by its unique defect
attribution: 8807 uses `erx_f_per`, other codes use `erx_f_prt`; internal records
are excluded. Programming quantities remain a reference, not actual production.

Minimal async usage (inside an async function):

```python
from est_prog.capstone_reporting import (
    analyze_quality, get_quality_evidence, find_quality_precedents,
)

report = await analyze_quality(
    period={"date_from": "2026-03-01", "date_to": "2026-03-31"},
    comparison_period={"date_from": "2026-02-01", "date_to": "2026-02-28"},
    metrics=["affected_occurrences", "defect_rate_pct", "removed_boards"],
    breakdowns=["code", "article"],
)
detail = await get_quality_evidence(
    report["query_ref"], selection={"fitxes": [900009], "code": 5222},
)
previous = await find_quality_precedents(900009, defect_code=5222)
```

Omitting `period` selects all eligible OF in the snapshot, and supports direct
OF queries with `filters={"fitxes": [900016]}`. Population filters are `fitxes`
and `article` (the exact `fit_cli`, `fit_pla`, `fit_ver` tuple). Contribution
filters are `codes`, `families`, `sections`; use `sections=[None]` for unmapped
codes. Contribution filters preserve the entire selected population's TE.
Breakdowns support `code`, `family`, `section`, `article`, `fitxa`, and `month`.
Article/OF/month rates use their local TE; `global_rate_contribution_pct` uses
population TE. Compare those global contributions to explain rate changes;
local rate deltas are not additive. A contribution breakdown repeats population
TE as a denominator; do not sum those repeated denominators or OF counts.

Evidence labels denominator, numerator, and context rows separately and preserves
original ERP keys, conversion factors, and rejection source fields. Follow
`next_cursor` until null. Selection narrows contributions while keeping original
denominator evidence. `scope="coverage"` exposes OF without eligible TE outside
period totals; `side="baseline"` selects comparison evidence. Query references
and cursors are short opaque identifiers bound to rules and all three source
file hashes, not authorization tokens. Their normalized descriptions are held
in a thread-safe bounded registry (4096 entries) in the running process. They
expire on process restart or eviction: rerun analysis/pagination to recover.
Changing any source also invalidates old references. Sorting and full
totals/remainders are independent of `top_n`.

Precedents rank same article/version/code first, then article/code with another
version, then family; ties use most recent OF date and then OF ID. Default
`before` is the target's first TE date, exclusive; precedent document creation
dates also precede it. Target documents reflect the current snapshot. Historical
status and revisions are unavailable, and matching codes do not establish a
shared cause. Document text is returned as untrusted evidence. No model is
involved in this backend.

The fixed oracle and eight agent scenarios are copied unchanged into
`evaluations/quality_reporting/`, outside runtime data. They are never loaded
by the backend. Run the backend contract and edge-case checks with:

```sh
uv run --locked pytest tests/test_quality_backend.py -q
```

These tests exercise implemented tools and their PydanticAI registration offline.
They do not constitute a real-model evaluation. Invalid source keys, missing
factors, orphan links, negative quantities, invalid units, and circular document
references fail explicitly; known catalog mapping gaps remain visible.
`evaluations/quality_reporting/package_manifest.json` preserves the original
package hashes so the copied JSON files can be checked without keeping the input
package directory. Neither execution nor tests require the original input bundle.

## Setup

1. Install uv if you don't have it yet: https://docs.astral.sh/uv/getting-started/installation/

2. Clone this repository (or download the zip and extract it).

3. Create a `.env` file from the template and add your API key:

       cp .env.example .env

4. Install dependencies:

       uv sync

5. Start Jupyter:

       uv run jupyter notebook

## Streamlit app

Launch the industrial reporting chat from the repository root:

```sh
uv sync
uv run streamlit run app.py
```

Set `OPENAI_API_KEY` in `.env`; `OPENAI_MODEL` optionally overrides
`gpt-4o-mini`. The app calls `run_quality_agent`, with catalog search, quality
analysis, evidence retrieval and documentary precedents. Cases and documents
are synthetic; the catalog comes from the development ERP. The data snapshot
is 2026-04-02. Questions make real model API calls.

The Catalan interface keeps session chat history, shows an expanded tool trace
with arguments and results as tools execute, and displays the model,
reference date (Europe/Madrid), and source dataset. Related-question buttons
reuse the full filters and explicit dates from one successful analysis; they
are omitted for comparisons and ambiguous selections.
The sidebar clears both the displayed history and the context sent to the model.
Existing sessions from the earlier agent start a fresh conversation on migration
to avoid reusing incompatible tool history.
Sections, periods and metrics can be carried forward in follow-ups and short
clarification replies during the same session.

Each completed answer has thumbs-up/down feedback. A negative vote can include
an optional comment, and votes can be changed or withdrawn. Feedback is saved
locally in `data/user_feedback.sqlite3` (override with `CAPSTONE_FEEDBACK_DB`),
alongside the question, answer, visible context, model and tool trace. Clearing
the conversation preserves saved feedback. Voting does not call the model or
change its conversation history. Export saved votes as JSON lines with:

```sh
uv run python -m est_prog.capstone_reporting.feedback
```

The Streamlit entry point runs the asynchronous agent with `asyncio.run`:
text appears progressively with a cursor, and tool activity updates live.
The final answer replaces provisional text and removes the cursor. Tool traces
remain visible after reruns. If a stream fails, partial answer text is discarded
and the error and available tool activity persist without repeating the request.
The UI displays source metadata rather than confidence scores. No search index is needed.
The history sent to the model includes questions, assistant outputs and completed
tool calls/results. Related questions are deterministic shortcuts built from the previous selection, rather than
follow-up questions generated by the model. No index cache is required for
the small local JSON fixture.

Run the UI checks without model calls:

```sh
uv run pytest tests/test_app.py tests/test_feedback.py tests/test_feedback_app.py -q
```

## PydanticAI runtime

`est_prog/capstone_reporting/agent.py` is the single reporting runtime.
PydanticAI derives tool schemas from typed functions, validates arguments,
handles retries and the model/tool cycle, serializes conversation history,
limits requests with `UsageLimits` and instruments model/tool activity.
The agent's async context manages provider resources, including cancellation.
There is no manual OpenAI loop, dispatcher or runtime selector.

The Streamlit investigator policy lives in `quality_instructions.py`; calculations
and data access live in `quality.py` and the async `tools.py` facade.
The earlier three-tool agent remains available as `run_agent` for legacy callers
and historical experiments (`instructions.py` and `defects.py`). The application
adapter preserves Streamlit's live events and the per-run/session cost fields.
An output validator requests a corrected answer if a dataset ID from this turn's
tool results is missing; it does not prove numerical or semantic correctness.

Launch normally with `uv run --locked streamlit run app.py`. `OPENAI_MODEL`
accepts a bare model name (default `gpt-4o-mini`), resolved to PydanticAI's
OpenAI Responses provider. `run_quality_agent(..., model=...)` also accepts a PydanticAI
model for offline tests. The judge uses a separate PydanticAI agent with typed
`JudgeFeedback` output. The SDK is supplied by `pydantic-ai-slim[openai]`.
Notebooks 01/02 retain their independent SDK examples as historical baselines.

```sh
# Offline PydanticAI, domain, monitoring and UI regression checks.
uv run --locked pytest -m 'not integration and not judge_calibration' -q
```

Unit tests disable external model requests and use `FunctionModel` with the real
fixture tools. They cover invalid calls, native history, streaming, output
correction, request limits, resource cleanup and session accounting. The
[exploration report](submissions/pydanticai-exploration.md) preserves the earlier
comparison with the manual implementation; that implementation is now removed.

## Week 5: monitoring and session costs

The reference files were reviewed before implementation:
`course_repository/ai-engineering-buildcamp-code/documentation-agent/otel_test.py`
and `cost_tracker.py`. The application retains the course's `LogfireQueryClient` and
`CostAccumulator` patterns for trace inspection and session accounting.
PydanticAI supplies native model/tool instrumentation; explicit application
spans group these under `reporting_session` and `agent_run`.

Set `LOGFIRE_TOKEN` in the environment or `.env` to a write token from your
Logfire project. `LOGFIRE_READ_TOKEN` is only required for remote trace queries.
Neither token belongs in committed files. Logfire is configured once, with
`send_to_logfire="if-token-present"`; without credentials you can inspect the
optional local export. Setup follows the
[Logfire configuration documentation](https://pydantic.dev/docs/logfire/manage/configuration/).

Run one real query from the repository root:

```sh
uv sync --locked
uv run --locked python -m est_prog.capstone_reporting.monitoring_demo
# Use the same streaming path as Streamlit:
uv run --locked python -m est_prog.capstone_reporting.monitoring_demo --stream
```

The default query asks for TE removals between September 1 and 30, 2026, using
only the synthetic fixture. It makes paid requests to OpenAI. The command prints
the answer, tool calls, token counts, estimated USD cost and `trace_id`, and
appends completed spans to `tmp/monitoring/trace.jsonl` (gitignored).
Without a write token this does not verify dashboard ingestion.

To inspect the result:

1. Copy the printed `trace_id`. In your Logfire project's Live view, filter by
   that trace ID (SQL filter: `trace_id = 'YOUR_TRACE_ID'`).
2. Expand `reporting_session`, then `agent_run`, and the native PydanticAI agent,
   model and tool spans. Inspect model input/output/usage and tool arguments/results.
   Failures appear on their enclosing spans. Historical exports from the manual
   runtime instead use `llm_call` and `tool_call`.
3. Read the session's token counts and `estimated_cost_usd`. Run and request
   spans repeat usage at different levels: sum **one level only**.
4. Alternatively, inspect the local OpenTelemetry JSON or query completed spans
   remotely using the course query-client pattern:

```sh
uv run --locked python -m est_prog.capstone_reporting.inspect_trace YOUR_TRACE_ID
uv run --locked python -m est_prog.capstone_reporting.inspect_trace YOUR_TRACE_ID --remote
```

The remote query requires the read token and searches the last two days (UTC).
The inspector returns span data directly rather than reconstructing an
`AgentRunResult`. Traces contain prompts, answers and tool data; the current backend is
synthetic.

A default `run_agent()` call creates one session covering the whole query,
including all model rounds and tools. Streamlit uses this boundary per submitted
question and displays its usage estimate and trace ID. Conversation history
continues to work, but a Streamlit conversation is not one continuous trace.
To group multiple awaited turns under one trace with cumulative session costs:

```python
from est_prog.capstone_reporting.agent import run_agent
from est_prog.capstone_reporting.monitoring import monitoring_session

# Inside an async function:
with monitoring_session(model="gpt-4o-mini") as session:
    first = await run_agent("Resum de TE de setembre de 2026")
    second = await run_agent("I a l’octubre?", message_history=first["message_history"])
print(session.as_dict())
```

The accumulator adds each API response's `usage.input_tokens` and
`usage.output_tokens` exactly once, in both streaming and non-streaming paths.
It retains known usage when a later step fails. Missing usage or an unpriced
model produces an unknown estimate (`None`), rather than a misleading zero.
One grouped session uses one model.

For `gpt-4o-mini`, the rate table uses $0.15 per million input tokens and $0.60
per million output tokens, verified against the
[OpenAI model pricing](https://developers.openai.com/api/docs/models/gpt-4o-mini)
on November 4, 2026. The estimate uses standard input rates without cache or
batch discounts; it is not an invoice reconciliation. The trivia homework's
5,692 input and 816 output tokens reproduce $0.00134340 with this formula;
these are historical homework figures, not measurements of the capstone.

Monitoring regression checks use offline PydanticAI models and actual exported spans:

```sh
uv run --locked pytest tests/test_monitoring.py -q
```

They verify shared trace IDs and parent spans across turns, request usage counted
once, streaming parity, partial failures, unknown prices, and completed local
span export. A historical manual-runtime run was recorded on November 4, 2026 in
[`submissions/week5-monitoring-run.json`](submissions/week5-monitoring-run.json):
3 model requests and 2 tool calls, 6,853 input tokens and 394 output tokens,
estimated at $0.00126435 USD. The answer reported 12 synthetic removed-board
occurrences for TE in September 2026. The local trace hierarchy and usage sums
were verified. Dashboard ingestion remains unverified because no write token
was configured. The agent also requested a Pareto despite a count-only question;
this is visible extra tool activity to consider in a later routing evaluation.

A second run, after configuring the Logfire write and read tokens, was verified
by querying the stored trace with `LogfireQueryClient`. All 7 local span IDs
were found remotely: 1 session, 1 agent run, 3 model calls and 2 tool calls.
This run used 6,853 input tokens and 343 output tokens, estimated at
$0.00123375 USD. See
[`submissions/week5-logfire-run.json`](submissions/week5-logfire-run.json).
In the project's Live view, filter by
`trace_id = '01a1a7e00c28b18f10ed8d7cb11b5f8e'` and expand `reporting_session`.
The remote inspector uses the records table's `kind = 'span'` filter.

The November 6 collection added ten real interactions through Streamlit AppTest
using the current PydanticAI runtime. The
[session statistics](submissions/week5-usage-data/summary.json) and
[Week 5 reflection](capstone_monitoring_reflection.md) describe the measured
usage, validation retries and two observed answer-quality issues.

## Notebooks

- `notebooks/01-setup.ipynb` - smoke test that confirms your environment works
- `notebooks/02-rag.ipynb` - original minimal RAG baseline
- `notebooks/03-defect-retrieval.ipynb` - deterministic retrieval of synthetic defect records; no RAG or LLM
- `notebooks/04-reporting-agent.ipynb` - week 3 tool-calling agent with eleven business queries including Pareto, visible tool traces and checks against the synthetic fixture

## Week 3: tool-calling agent

Three deterministic tools are implemented: `get_defect_summary` for totals,
`get_defect_detail` for source controls and defect rows, and `get_defect_pareto`
for ranking defect codes by a selected metric. All three take `section`,
`date_from`, and `date_to`, and return the applied filters,
synthetic source, and provisional metric semantics. A document search tool
would not add value for these structured reporting queries.

`est_prog/capstone_reporting/agent.py` registers the three tools with PydanticAI.
The model selects tools; PydanticAI validates arguments and returns their results.
The application keeps a tool trace and defaults to at most eight model requests.
The original RAG notebook remains a baseline; the deterministic backend has no
model dependency. This capstone requires Python 3.13 or later. Python 2.7 is a
constraint of the external ERP environment, not a local runtime requirement.

Open notebook 04 and run all cells with `OPENAI_API_KEY` configured in `.env`.
It uses the baseline model `gpt-4o-mini`; set `OPENAI_MODEL` to override it.
Running the notebook makes paid API calls. The evaluation fixes the reference
date at `2026-10-16` to make relative-month queries reproducible.

```python
import asyncio
from dotenv import load_dotenv
from est_prog.capstone_reporting.agent import run_agent

load_dotenv()
result = asyncio.run(run_agent("Show the defect summary for TE in September 2026."))
print(result["answer"])
print(result["tool_calls"])
```

In Jupyter or another async function, use `await run_agent(...)` instead of
`asyncio.run`. `run_agent` is a coroutine. Inject models with `model=...`;
PydanticAI manages provider resources through the agent's async context.

`est_prog/capstone_reporting/tools.py` exposes the three awaitable reporting
tools. It currently delegates fixture file access to `asyncio.to_thread`.
The deterministic functions in `defects.py` and the package's root exports
remain synchronous for offline analysis and the terminal demonstration. A
future API backend can implement awaited HTTP requests behind the tool signatures;
no real ERP/API connection is configured yet. Model rounds and tool calls retain
their existing order; async does not automatically introduce parallel queries.

Without `message_history`, a call starts a fresh conversation. For follow-ups,
pass the previous result's `message_history`, as Streamlit does. API failures propagate;
invalid tool arguments are returned to the model for correction. No matching
records do not establish zero production or complete data coverage. Rates
and job aggregation remain unsupported until their definitions and
dedicated deterministic tools are validated. Natural-language answers still
need review against the traces; the notebook checks routing, filters and facts,
not every claim in the prose. No ERP connection is made.

## Week 4: agent behavior tests

`tests/test_agent.py` follows the course's pytest pattern: call the real agent,
inspect its tool trace and arguments, and assert specific answer content.
The module-scoped `agent` fixture in `tests/conftest.py` loads `.env`, uses
`OPENAI_MODEL` (default `gpt-4o-mini`), and fixes the reference date to
`2026-10-16` by default. Queries are independent unless a test explicitly passes
`message_history`; conversation tests also set a fixed reference date when needed.

The 14 cases cover summaries, Pareto metric selection, source references,
comparisons, inclusive dates, missing filters, empty results, zero removals
with existing defect records, and unsupported defect rates. The zero-removal
case is a regression test for the week 3 misinterpretation of existing records
as missing data. Assertions on natural-language answers are deliberately
limited checks, not a complete semantic evaluation.

```sh
# Real model calls: requires OPENAI_API_KEY and incurs API usage costs.
uv run pytest tests/test_agent.py -v -s

# Existing deterministic tests only; no API calls.
uv run pytest -m "not integration" -q
```

Integration tests are skipped if no API key is configured. API errors and
behavioral assertion failures otherwise fail the tests. Use `-s` to inspect
the answers and tool traces; these are also captured in failure reports.
Results can vary between model runs. These tests describe the expected behavior
and may fail against the current agent; they do not modify its instructions.

`tests/test_judge.py` adds a course-style `assert_criteria` evaluation using the
helper in `tests/judge.py`. A separate LLM judges the final answer and full tool
trace against three concrete criteria for October's zero-removal Pareto: exact
filters/metric, existing records despite zero removals, and undefined percentages
without a defect rate. The helper follows the structured feedback pattern from
the course, using a PydanticAI agent with `JudgeFeedback` as its structured
output type. A validator requires exactly the requested criterion in each
verdict. Tests use `pytest-asyncio` and await the reporting agent and judge.

```sh
# Calls the agent and judges each of the three criteria separately; incurs costs.
uv run pytest tests/test_judge.py -v -s
```

Set `OPENAI_JUDGE_MODEL` to override the judge's default `gpt-4o-mini` independently
of `OPENAI_MODEL`. Failure reports include evidence for every failed criterion;
missing or duplicate verdicts also fail. Judge results can vary and complement
the deterministic assertions in `tests/test_agent.py`.

Before evaluating agent changes, calibrate the judge with fixed answers:

```sh
# Six fixed examples, twice each: 36 judge calls, no reporting-agent calls.
uv run pytest tests/test_judge_calibration.py -v -s
```

`tests/fixtures/judge_zero_removals.json` stores fixed tool evidence, answers,
and human-assigned C1/C2/C3 labels. Cases include correct answers without
percentages, undefined percentages, the historical missing-records error,
an incorrect numeric percentage, an unsupported defect rate, and a wrong
end date. Expected labels are never sent to the judge. The shared rubric in
`tests/judge_criteria.py` explicitly accepts answers that omit percentages.
`evaluate_criteria` returns individual verdicts so calibration can verify
both accepted and rejected answers; `assert_criteria` still fails on any
rejected criterion when testing the actual agent. Each criterion is evaluated
in a separate request to limit interference between verdicts; the judge explains
its evidence before returning the boolean verdict. The final answer is sent
as readable text, separately from the JSON tool trace.

This small calibration set checks known failure modes; it does not establish
general judge accuracy. It follows the principle of calibrating automated
scores against human labels in the
[official OpenAI evaluation guidance](https://developers.openai.com/api/docs/guides/evaluation-best-practices).

The agent instructions now distinguish a nonempty zero-total Pareto from an
empty result, require a summary before interpreting an empty Pareto, and reserve
unknown-coverage wording for a summary with zero matching controls. The
[calibration and correction report](submissions/week4-judge-improvements.md)
preserves the iterations, final configuration, and full test logs alongside
the original failure evidence.

## Async migration

The migration changes execution, while preserving the existing queries, tool
schemas, metric definitions, criteria and answer/trace result shape. The agent,
tools and judge helpers must be awaited. Streamlit is the synchronous
boundary; it creates a fresh event loop per query and does not cache async clients
between reruns. The async migration itself did not add streaming or memory;
streaming and optional session context have since been added as described below.

```sh
# Offline regression, client cleanup, cancellation, awaitable tools and UI checks.
uv run pytest -m "not integration" -q

# Real agent and judge; incurs API usage.
uv run pytest tests/test_judge.py -v -s
```

Historical week 3/4 outputs, reflection and evidence reports describe their saved
executions. Notebook 04 source cells now await the agent, with their old outputs
retained and labelled as historical. They have not been regenerated by the
migration. The [async migration report](submissions/async-migration.md) records
the changes and their separate validation.

## Streaming responses and tool activity

Supply an async `on_event` callback to `run_agent` to stream model text
and report tool execution while retaining the same final result. Streamlit
enables this mode. Callers without a callback continue to receive a completed
result through the non-streaming request path.

```python
async def show_event(event):
    if event["type"] == "text_delta":
        print(event["delta"], end="", flush=True)
    elif event["type"] == "tool_start":
        print("\nTool:", event["name"], event["arguments"])

result = await run_agent(question, on_event=show_event)
```

| Event | Fields | Meaning |
|---|---|---|
| `round_start` | `round` | A new model round begins; reset provisional answer text. |
| `text_delta` | `round`, `delta` | Append newly received text for this round. |
| `tool_start` | `call_id`, `name`, `arguments` | The complete call is ready and the tool is about to execute. |
| `tool_end` | `call_id`, `call` | The tool finished; `call` has the same shape as a trace entry. |
| `completed` | `result` | The validated complete response and trace, also returned by `run_agent`. |

Text in rounds that call tools is provisional. The UI replaces it on the next
round; only the final assembled answer is saved as a completed answer. Complete
PydanticAI messages preserve model context and tool-call IDs between rounds.
Tools never execute partial argument fragments. PydanticAI closes provider
resources on errors, cancellation and callback failures; failed runs never emit
`completed`.

```sh
# Streaming protocol and UI regression, without API calls.
uv run pytest tests/test_reporting_agent.py tests/test_streaming_agent.py tests/test_app.py -m "not integration" -q

# Actual streamed tool call and text fragments; incurs API usage.
uv run pytest tests/test_streaming_agent.py -m integration -v -s
```

PydanticAI manages the provider streaming protocol. The historical
[streaming report](submissions/streaming.md) preserves the earlier manual-runtime
validation and the API protocol issue found during its first live check.

## Conversation context

```python
first = await run_agent("Mostra les plaques afectades de TE i TV de setembre de 2026.")
second = await run_agent("I a l'octubre?", message_history=first["message_history"])
```

The result now also includes replayable `message_history`. The agent copies
caller-provided history, appends the current question once, and preserves
assistant messages, reasoning context, tool calls and tool outputs in order.
The current turn's `tool_calls` still contains only that turn's calls. Requests
continue using `store=False`; the application manages context explicitly rather
than using server-side response IDs.

Streamlit keeps this state per session, including clarification turns, and
clears it with the conversation. Failed requests retain the question and a
generic error in session context but never replay unfinished tool calls or
partial answer text. Existing UI sessions can recover their visible transcript;
old assistant wording is not evidence of correct metric meanings, so operational
facts must still be supported by tools.

The state is in session memory, not durable storage across devices or sessions.
History grows with the conversation; there is currently no summarization or
automatic truncation. Other API callers and integration fixtures remain independent
by default unless they explicitly pass history. The original week 4 tests and
reports describe the earlier independent-query design.

```sh
uv run pytest tests/test_conversation.py -m "not integration" -q
uv run pytest tests/test_conversation.py -m integration -v -s
```

The [conversation-context report](submissions/conversation-context.md) records
historical validation and remaining model limitations. Current history uses
PydanticAI's native serialized messages, including tool evidence.

## Defect Pareto

```python
from est_prog.capstone_reporting import get_defect_pareto

pareto = get_defect_pareto(
    section="TE", date_from="2026-09-01", date_to="2026-09-30",
    metric="removed_boards",
)
```

Allowed metrics are `errors`, `affected_boards`, `repaired_boards`, and
`removed_boards` (the default). The response includes the common metadata,
`metric`, `total_quantity`, and `items` ranked by descending quantity, with
ascending defect codes breaking ties. Each item includes its quantity, share,
cumulative share, and original job/control/record references. Shares are
contributions to the selected metric, not defect rates or evidence of causes.
Percentages are unrounded; zero totals produce `null` percentages and retain
observed codes and source rows. No defect rows produces an empty list.
For TE in September 2026, removals rank C=8, A=3, B=1 (total 12).
The Python function defaults to `removed_boards`; the agent's strict tool
schema requires an explicit `metric` and instructs the model to select that
default when the user does not specify one.

Run the summary → Pareto → detail demonstration without API calls:

```sh
python3 -m est_prog.capstone_reporting
python3 -m unittest discover -s tests -v
```

## Data

The fixed synthetic fixture is
`data/synthetic_defects.json`: 258 controls, 434 defect rows, 130 jobs,
two sections (TE/TV), and five defect codes (A–E), spanning January 1, 2024
through November 6, 2026. Every month has records, including leap day 2024;
November 2026 is partial. The original six controls from August–October 2026
remain unchanged, with no extra controls in those months, preserving the
reference examples and their intentionally sparse coverage. Added periods
include healthy controls, fully repaired defects, and mixed outcomes.
Records retain the original six controls first, followed by the additions;
the complete file is not globally sorted by date. Load and filter it
with the standard-library retrieval functions:

```python
from est_prog.capstone_reporting import load_defects, filter_defects

dataset = load_defects()  # or load_defects("path/to/dataset.json")
records = filter_defects(
    dataset, section="TE", date_from="2026-09-01", date_to="2026-09-30"
)
```

This returns three controls with their nested defect rows, including the control
without defects. Filters combine with AND, section matches exactly, and date
limits are inclusive. Empty selections return `[]`; invalid filters raise
`ValueError`. Records retain source order. Loading reads fresh objects; filtering
does not mutate them, but the returned records reference the loaded dataset.
The default data path works independently of the current working directory.
No API key is needed for this notebook. Existing summary/detail functions remain
available; the retrieval layer itself does not calculate metrics.

Run the retrieval checks with:

```sh
uv run python -m unittest discover -s tests -v
```
