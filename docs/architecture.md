# Architecture and business contract

## Execution path

```text
Streamlit / CLI / batch collector
  -> quality_agent.run_quality_agent
     -> runtime: native history, streaming, request budgets, usage and traces
     -> four typed tools
        -> QualityBackend: validated local sources and deterministic calculations
     -> compact evidence view and output validators
  -> answer, tool trace, sources, usage and persistent optional feedback

Saved batch -> human labeling -> run-bound labels
Saved answers + evidence + rubric -> separate judge -> verdicts and alignment
```

The model selects tools and explains results. Python calculates the quantities;
the agent has no free-SQL tool, database credentials or write tool in this version.
The judge evaluates saved responses independently and never writes human labels.

## Four tools

| Tool | Inputs and purpose | Output / boundary |
| --- | --- | --- |
| `search_defect_catalog` | Text, codes, family, section, active flag and limit | Normalized catalog matches and attribution; section is not proof of cause |
| `analyze_quality` | Period/comparison, metrics, population/contribution filters, breakdowns, top N | Totals, rates, comparisons and query reference; no `overview_only` argument |
| `get_quality_evidence` | Query reference, narrower selection and pagination | Denominator controls, contributions and linked documents; same original scope |
| `find_quality_precedents` | OF, optional defect code/cutoff and limit | Earlier matching article/version/code or family cases; no inferred common cause |

Exact signatures and descriptions are in
[`tools.py`](../est_prog/capstone_reporting/tools.py). Query references are
bounded, process-local handles. They expire after restart/eviction; rerun the
analysis rather than treating them as permanent database keys.

## Data and metric interpretation

The reproducible snapshot contains 16 OFs, 28 controls, 873 catalog codes and ten
quality documents. `quality_models.py` validates records; `quality.py` validates
cross-record identifiers, links, dates, units and business constraints.

- OF cohorts use the first eligible external TV-O02/YZ control date. Later
  eligible partials of selected orders are included at the snapshot.
- Defect occurrence rate = affected occurrences / recorded TE passes × 100.
  It can exceed 100%; zero TE gives a null rate. It does not count unique boards.
- F/E/P quantities use the documented board/panel/lot conversions.
- Withdrawals have one defect attribution per board. Code 8807 uses `erx_f_per`;
  other codes use `erx_f_prt`; internal records are excluded from this metric.
- Programming quantities are reference quantities. They do not prove actual
  manufactured output, and repeated TE passes do not prove unique production.
- Contribution filters preserve the selected population denominator. Pareto
  shares use the whole filtered contribution total, including truncated remainder.
- An attributed section or matching earlier code does not prove root cause.
  Observations, actions, hypotheses and established causes must remain distinct.

These rules are tested against the original oracle and edge cases. They describe
the demo contract; their applicability to real records requires separate review.

## Conversations, safeguards and monitoring

The runtime preserves native tool history across turns, streams provisional text
and replaces it with the accepted final answer. Retry/request limits constrain
execution. Heuristic validators check retrieved source metadata, certain evidence
sequences, invented fixture citations and displayed percentages; they cannot
prove semantic correctness or repair all interpretation failures.

The app displays full tool results and collects optional positive/negative
feedback with comments in ignored local SQLite storage. Monitoring wraps each
turn in a session trace; model/tool spans expose usage, latency, retries and
errors. Logfire is optional for normal execution. See the
[monitoring guide](../monitoring/README.md) for processing, dashboard access and SQL.

## CLI and Python API

```sh
# Paid model query; fixed reference date for the demo snapshot.
uv run --locked python -m est_prog.capstone_reporting \
  "Compare January and February 2026 defect rates and rejected boards." \
  --today 2026-04-15 --json
```

Omit the question for an interactive conversation. The API accepts `today`,
`message_history`, `on_event`, `model` and `max_rounds` (default 16). Relative
language otherwise uses the current Europe/Madrid date.

```python
from est_prog.capstone_reporting import analyze_quality, get_quality_evidence

# Inside an async function; these deterministic tool calls do not use an LLM.
report = await analyze_quality(
    period={"date_from": "2026-03-01", "date_to": "2026-03-31"},
    metrics=["affected_occurrences", "removed_boards", "defect_rate_pct"],
    breakdowns=["code"],
)
evidence = await get_quality_evidence(report["query_ref"])
```
