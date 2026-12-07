# Monitoring the current quality agent

The collector drives `app.py` through Streamlit AppTest with real model requests
and records quality-agent traces locally and, by default, in Logfire.

## Collect and verify

The environment must provide `OPENAI_API_KEY` and `LOGFIRE_TOKEN`. Set
`LOGFIRE_READ_TOKEN` for verification through the read API. GitHub/Codespaces
secrets exported into the environment work; a local `.env` is optional.
No tokens are copied into manifests or reports.

To verify the committed monitoring and evaluation results without API keys or
project access, run `make verify-evidence` (or
`uv run --locked python -m evals.verify_saved`). This reads the saved local and
remote spans and leaves the historical reports unchanged.

```sh
# Offline scenario validation: eight conversations, nine user turns.
uv run --locked python -m monitoring.collect --validate-only

# Real model requests and Logfire export. Choose a NEW output directory.
uv run --locked python -m monitoring.collect \
  --output submissions/monitoring-quality/my-run

# Rebuild a local report without model requests.
uv run --locked python -m monitoring.report submissions/monitoring-quality/my-run

# Read the same traces back from Logfire and reconcile their usage and hierarchy.
uv run --locked python -m monitoring.report submissions/monitoring-quality/my-run --remote
```

`--model`, repeatable `--scenario`, `--scenarios` and `--timeout` configure the
collector. `--local-only` disables remote export. Existing output directories
are rejected; each completed/failed UI turn is checkpointed. There is currently
no resume command. After an interruption, preserve that directory and use a new
run or select remaining scenarios in a separate run. A failed turn ends that
scenario's scripted follow-ups, and an incomplete collection is explicitly
reported as incomplete. No judge or gold labeling runs during collection.

## Trace identity and metrics

Each user turn produces one `reporting_session` with an `agent_run` child and
native PydanticAI model/tool spans. Follow-ups have distinct trace IDs and share
a `conversation_id`; a Streamlit rerun does not issue another model request.
Spans identify `agent_contract=quality-v1` and the `streamlit` entry point.
Resource attribute `agent.contract` also identifies the contract.

- Per-turn and per-session tokens, requests and repository cost estimates.
- Completed/failed/cancelled status; failed UI turns retain a trace ID, error
  class, partial tool evidence and available usage, without displaying provider details.
- Session duration and time to first streamed text. First text may be provisional;
  this is not a guarantee of time to a correct final answer.
- Tool retries and output retries counted from explicit PydanticAI feedback,
  scoped to the current turn; they are not guessed from answer text.
- Native tool-span frequency includes rejected attempts. An `execute_tool` span
  does not by itself prove a successful backend call. The raw tool trace retains
  successful results and retry errors separately.

Errors without returned usage are marked with `missing_usage`; the full cost is
unknown. Unpriced models also have unknown cost. Reports expose known subtotals
and unknown counts, never treating missing cost as zero. Estimates are not invoices.

## Troubleshooting a failed query

The app displays the error type and trace ID alongside a failed query. An
authentication error points to the API key or model access; a connection/timeout
error points to the provider request. `UnexpectedModelBehavior` can mean that
tool or output validation exhausted its retry budget; it does not establish a
connection failure. The saved [monitoring incident](../submissions/monitoring-quality-2026-12-02/run-01/monitoring_review.md#incident-exposed-by-monitoring)
shows this distinction with actual traces.

To see the full exception, repeat the question through the
[CLI](../docs/architecture.md#cli-and-python-api), using the same model and
reference date shown in the app. This makes a new paid agent request. Without
Logfire export or a configured local exporter, a trace ID alone does not imply
that a trace file was saved; the collector's `--local-only` option persists local
spans for new runs.

## User feedback

Streamlit collects optional thumbs-up/down feedback and comments alongside the
response's model, source, tool evidence and trace ID. Feedback persists in the
ignored local database `data/user_feedback.sqlite3`; it is separate from the
human labels used to calibrate the judge.

The committed [feedback summary](../submissions/feedback_summary.json) contains
counts only: one negative vote for `quality-v1` and one positive vote for the
earlier `v2` backend. No questions, answers, comments or conversation identifiers
are included. These two votes do not constitute a user-satisfaction benchmark.

## Saved evidence and reconciliation

Each new collection saves:

- `manifest.json`, frozen selected `scenarios.json` and code/data under
  `source_snapshot/`, with hashes and package versions.
- `interactions.json`: questions, prior conversation context, responses, tool
  evidence, outcome, trace/conversation IDs and usage, checkpointed after each turn.
- `spans.jsonl`: completed OpenTelemetry spans, including failure spans.
- `summary_local.json` / `report_local.md`: local reconciliation and statistics.
- After `--remote`: `remote_spans.json`, `summary_remote.json` and `report_remote.md`.

Reports validate frozen sources and scenarios, collection completeness, distinct
turn trace IDs, conversation identity, session/run hierarchy, saved usage,
model-span requests/tokens and presence of successful tool spans. Errors are
included in reconciliation. A failed agent response can have a correctly verified
trace. Reporting exits unsuccessfully if trace reconciliation is incomplete.

The published 2 December source catalog is an excerpt retaining codes used by the
cases and saved tool results. Its [excerpt record](../submissions/monitoring-quality-2026-12-02/run-01/catalog_excerpt.json)
binds the published hash to the original manifest hash. The verifier checks that
published hash and all other original source hashes; recorded traces are unchanged.

Remote verification queries the collection's actual timestamps and trace IDs,
rather than an arbitrary last-two-days window. If ingestion is still pending,
rerun the **report**, not the collector. A remote result at the query row limit
is rejected as incomplete. Remote verification confirms stored traces through
the API; it does not inspect the dashboard UI or grade answer correctness.

## Dashboard demonstration

Use the Logfire project associated with the configured token. In the dashboard:

1. Select the collection's date/time range and service `industrial-reporting-agent`.
2. Locate a trace ID from `report_remote.md` and expand its session, agent, model
   and tool spans. Check the four current tool names across the collected traces.
3. Inspect status, duration, tokens, estimated cost and retry attributes. Link the
   two `conversation` turns using their shared `conversation_id`.

[`dashboard.sql`](dashboard.sql) lists current-contract sessions;
[`dashboard_metrics.sql`](dashboard_metrics.sql) aggregates status, latency, tokens
and known costs alongside unknown-cost counts. Both can be used in the dashboard
SQL view. The session attributes contain the operational metrics.

### Dashboard screenshot

The image shows Logfire with a **4 December 2026** session selected.
Expand the image to read the `reporting_session` -> `agent_run` -> agent/model/tool
hierarchy and the session attributes for status, requests, tokens, duration and
estimated cost. The session list also retains failed interactions.

[![Logfire dashboard showing session history, an expanded analyze_quality trace and token, cost, duration and completion attributes](../docs/images/logfire_dashboard.png)](../docs/images/logfire_dashboard.png)

The selected session is separate from the JSON demo in the repository README
and from the verified 2 December run below. Its values describe that individual
interaction; the screenshot supplies visual dashboard evidence alongside the
saved trace reconciliation. It does not establish answer correctness or a new
full evaluation. The app's trace ID links a response to its Logfire session.

For a single older trace, use explicit bounds:

```sh
uv run --locked python -m est_prog.capstone_reporting.inspect_trace TRACE_ID \
  --remote --since 2026-12-02T00:00:00+00:00 --until 2026-12-03T00:00:00+00:00
```

The scenario set covers period totals, comparison, evidence, precedents, catalog,
follow-up context, missing TE denominator and scope refusal. It is a monitoring
smoke set authored with coding assistance, not an independent quality benchmark.
Successful collection does not establish correct industrial advice. P95 latency
uses nearest rank; nine turns are too few for a representative performance claim.

## Offline checks

```sh
uv run --locked pytest tests/test_monitoring.py tests/test_monitoring_pipeline.py \
  tests/test_app.py tests/test_reporting_agent.py -q
```

Pipeline tests drive the actual UI with local FunctionModel responses and actual
JSON-backed tools. They cover multi-turn traces, argument/output retries, provider
failure after known usage, unknown total cost, missing/tampered traces, source
hash checks and a stubbed remote query. Stubbed remote results are test evidence
only; they are not the saved real Logfire demonstration.

## Verified current-agent run

[Run 01, 2026-12-02](../submissions/monitoring-quality-2026-12-02/run-01/monitoring_review.md)
collected nine turns in eight conversations: eight completed and one failed. All
nine traces reconcile locally and through the real Logfire read API (81 spans).
The four tools were observed; estimated cost including the failed turn was
$0.03363855. The failure exhausted output corrections and remains in the saved
evidence. SQL listing/aggregation were verified by API. The manual dashboard
check is recorded in `dashboard_review.json`, separately from automated
verification. The review links the dashboard and gives the fixed time range for
revisiting the run.
