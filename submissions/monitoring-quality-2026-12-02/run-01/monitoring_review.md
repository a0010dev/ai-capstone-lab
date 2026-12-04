# Current-agent monitoring evidence — 2 December 2026

This run replaces the old-agent Week 5 demonstration with evidence from the
current quality agent and its four tools. The repository workspace is the source
for the eventual submission; a clean-checkout validation is deferred until the
remaining work is complete. Collection, reports and frozen sources are stored
separately from all earlier evaluation/monitoring evidence.

## Result

| Measure | Observed |
| --- | ---: |
| Conversations / user turns | 8 / 9 |
| Completed / failed turns | 8 / 1 |
| Local and remote trace reconciliation | 9/9 verified |
| Completed spans retrieved from Logfire | 81 |
| Model requests | 32 |
| Input / output tokens | 194,697 / 7,390 |
| Estimated cost, including failed turn | $0.03363855 USD |
| Mean / median session duration, all turns | 16.79 s / 10.81 s |
| Mean duration, completed turns | 11.79 s |
| First streamed text, mean | 3.79 s |
| Explicit tool / output retry feedback | 2 / 7 |

Both local JSONL and real Logfire read-API reports reconcile saved usage with
session/model spans, session/run hierarchy, conversation identity and tool spans.
The two follow-up turns have different trace IDs and share one conversation ID.
All four registered tools appear in the real remote traces:

| Native tool span name | Attempts |
| --- | ---: |
| `analyze_quality` | 11 |
| `get_quality_evidence` | 5 |
| `find_quality_precedents` | 4 |
| `search_defect_catalog` | 2 |

Native `execute_tool` spans include rejected attempts; this is not a count of
successful backend calls. Explicit feedback counts represent retry messages
available to the model, rather than every terminal validator failure.

## Incident exposed by monitoring

Question: “Find earlier cases of defect 5222 for OF 900009. Can we conclude the
cause is the same?” (`precedents:1`).

- Trace: `01a2382e33b9181f209b4b4673292ca2`.
- Error class: `pydantic_ai.exceptions.UnexpectedModelBehavior`.
- Recorded terminal error: `Exceeded maximum output retries (3)`.
- Nine model requests and nine tool attempts; 1 tool retry and 3 output-retry
  feedback messages. Session duration: 56.77 seconds.
- Usage remained available: 81,454 input and 2,687 output tokens, with estimated
  cost $0.01383030. This accounts for about 41% of this small run's estimated cost.

Model-input trace evidence contains validation feedback requiring the retrieved
dataset/snapshot and an investigation sequence with `analyze_quality` followed
by `get_quality_evidence` for its exact query reference. Later feedback still
requires the matching investigation evidence. The agent kept requesting tools
but did not satisfy the validator within its correction budget.

This supports a diagnosis of an agent/validation-loop failure, rather than a
Logfire export or network failure. It does not establish whether the best fix is
in the prompt, investigation strategy or validator: inspect the original trace
before choosing a measured agent improvement. No prompt, backend business rule
or evaluation label was changed to remove this failure. The unsuccessful turn
is retained and reconciled, rather than retried until a successful sample appears.

The UI preserves a generic error message, trace ID, error class, partial tool
activity and usage; it does not display the provider exception details. Other
monitoring turns continue and the report includes the failed turn's cost.

## Dashboard evidence and limits

The listing in `dashboard.sql` and the status/latency/token/cost aggregation in
`dashboard_metrics.sql` were both executed successfully through the real read
API. Their check files preserve query hashes and results. The aggregate query
returns 8 completed and 1 failed sessions, matching the trace reconciliation.

**Human dashboard check reported OK on 2 December 2026.** The user opened the
[Logfire dashboard](https://logfire-eu.pydantic.dev/a0010dev/capstone?last=%221h%22) and reported that it appears OK. This confirmation is
recorded separately in `dashboard_review.json`; no detailed visual checklist or
screenshot was supplied. The automated verifier checked the read API and SQL,
not an authenticated dashboard UI. Its `dashboard_ui_verified=false` remains
unchanged to preserve that distinction.

The link uses a rolling one-hour range. To revisit this run, select 2 December
2026, approximately **20:14–20:17 Europe/Madrid** (19:14–19:17 UTC), service
`industrial-reporting-agent`, and the trace IDs above.

These are operational smoke results, not quality labels or a new held-out agent
evaluation. Eight completed turns do not mean eight correct answers. The nine
turns are too few for performance/generalization claims; cost is a repository
estimate without invoice or cache-discount reconciliation.

## Reproduce the analysis without model calls

```sh
uv run --locked python -m monitoring.report submissions/monitoring-quality-2026-12-02/run-01
uv run --locked python -m monitoring.report submissions/monitoring-quality-2026-12-02/run-01 --remote
```

The remote command requires `LOGFIRE_READ_TOKEN` and uses the collection's actual
time range. To collect new answers, use a new directory with `monitoring.collect`;
do not overwrite this run. The maintained workflow is in `monitoring/README.md`.

Offline verification after implementation: **282 passed, 1 deselected,
7 subtests passed**, with external model requests disabled for the offline suite.
