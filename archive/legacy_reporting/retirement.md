# Legacy agent retirement and compatibility inventory

Status: 2026-12-02. This record documents removal of the old agent, retention
of the quality agent and compatibility limits of the archived programs.
The pre-removal checkpoint is commit **`5ed6251`**. This cleanup does not claim
a new real-model evaluation, new dashboard evidence or an improvement in quality.

## Current execution path

```text
app.py / package CLI / evals.scenario_batch / evaluations.quality_reporting.run
  -> quality_agent.run_quality_agent
     -> runtime._run_with_agent (history, streaming, lifecycle, usage, traces)
     -> QUALITY_TOOLS (catalog, analysis, evidence, precedents)
        -> QualityBackend -> three quality JSON sources
```

Removed from the active package:

- `agent.py`: old `create_agent` / `run_agent` and three-tool registration.
- `instructions.py`: old policy for `synthetic-defects-v1`.
- `tools.get_defect_summary`, `tools.get_defect_detail`, `tools.get_defect_pareto`.
- The corresponding package exports, plus `load_defects` / `filter_defects` exports.
- The old deterministic `__main__.py` demo; the package CLI now calls the quality agent.
- `monitoring_demo.py`: retired source is preserved as reference text below.

Shared execution code was extracted into `runtime.py`; the quality policy,
validators, calculations and four-tool signatures remain in place. There is no
`run_agent` compatibility alias in the package. Replacing imports alone would
leave old query scopes, result fields and metric semantics incorrect.

## Monitoring follow-up

The maintained replacement for the retired monitoring demo and Week 5 collector/
verifier is now [`monitoring/`](../../monitoring/README.md). It uses the current
Streamlit app and four tools, separate output directories, per-turn traces with
conversation identity, local/remote reconciliation and latency/retry/error reports.
The original Week 5 scripts stay frozen as historical evidence; do not rerun them
for current-agent monitoring. Dashboard visual inspection remains separate from
read-API verification. The inventory below records compatibility at removal;
the replacement covers the former monitoring gaps.

The [current run](../../submissions/monitoring-quality-2026-12-02/run-01/monitoring_review.md)
now verifies all nine turns against Logfire (81 spans), including one agent failure.
All four tools were observed. The dashboard SQL queries also execute against real
data. The user subsequently reported the dashboard appears OK; that human
confirmation and the dashboard link are recorded in the current run review,
separately from automated verification. No screenshot accompanied that
confirmation. A separate 4 December screenshot is included in the
[monitoring guide](../../monitoring/README.md#dashboard-screenshot).

The cleanup verification at the end describes the initial extraction. Subsequent
monitoring work adds operational attributes to `runtime.py` and session handling
to the UI; those changes are covered by the current monitoring/pipeline tests.
The committed repository is the source of truth. Current verification is recorded
in the [submission audit](../../submissions/submission-readiness-2026-12-04/audit.md);
the removal-time checks below are historical.

## Archived program compatibility

| Program/material | Status | Compatibility with the supported version |
| --- | --- | --- |
| Former `est_prog/capstone_reporting/monitoring_demo.py`, reference at `archive/legacy_reporting/monitoring_demo.py.txt` | Removed from the runnable package | Imports the removed agent and uses September legacy-data questions; current monitoring is implemented in `monitoring/` |
| `submissions/week5-usage-data/collect.py` + `queries.json` | Historical collector and query set | Uses legacy queries and the original evidence directory; superseded by `monitoring.collect` |
| `submissions/week5-usage-data/verify.py` | Historical Logfire verifier | Uses the old collection dates and field assumptions; superseded by `monitoring.report` |
| `capstone_monitoring_reflection.md`, `submissions/week5-usage-data/` reports/dashboard evidence | Historical monitoring results | Describes the old agent; current-agent evidence is dated separately under `submissions/monitoring-quality-2026-12-02/` |
| `notebooks/04-reporting-agent.ipynb`, `notebooks/04-reporting-agent-en.ipynb` | Historical saved notebook outputs | Imports the removed `capstone_reporting.agent`; prompts and metric semantics also differ from the current contract |
| `notebooks/03-defect-retrieval.ipynb` | Historical retrieval notebook | Imports removed root-level legacy backend exports and uses the older data contract |
| Retired integration contracts in `archive/legacy_reporting/tests/` | Reference text, excluded from active pytest collection | Specifies the retired three-tool contract; does not test the current four-tool agent |
| `est_prog/capstone_reporting/defects.py`, `data/synthetic_defects.json` | Historical deterministic helper and fixture | No current agent/tool imports these files; their sample-based metrics differ from quality-agent metrics |
| `tests/test_capstone_defects.py`, `tests/test_defect_retrieval.py` | Runnable backend-only tests of `defects` | Verifies the historical helper, not the current agent |
| `tests/judge.py`, `tests/judge_criteria.py`, `tests/fixtures/judge_zero_removals.json` | Earlier per-criterion judge helper and fixtures | Generic structured-output tests still use the helper; the maintained holistic evaluator is `evals/judge.py` |

The Week 5 scripts are retained in their original evidence directory and have
not been run or rewritten. They are orphaned from the current workflow even
though they may still execute: execution would not make the old query set a
valid current-agent monitoring evaluation.

## Programs retained and adapted

| Program | Status after cleanup |
| --- | --- |
| `app.py` | Already calls `run_quality_agent`; chat, evidence, feedback and monitoring retained |
| `quality_agent.py` | Imports shared adapter from `runtime.py`; four-tool factory retained |
| `__main__.py` | Current quality-agent CLI, including help and interactive mode |
| `evals/scenario_batch.py` | Current quality-agent batch; source snapshot discovers `runtime.py` automatically |
| `evaluations/quality_reporting/run.py` | Current eight-case runner; explicit source hash list now includes `runtime.py` |
| `label_evals.py`, `evals/labeling.py` | Review frozen baseline evidence and save bound labels; independent of removed agent |
| `evals/judge.py` | Judges saved responses and frozen source contract; independent of removed agent |
| `monitoring.py`, `cost_tracker.py`, `inspect_trace.py`, `feedback.py` | Shared services retained; monitoring docstring corrected to current entry point |
| `tests/test_reporting_agent.py`, `test_conversation.py`, `test_monitoring.py`, `test_async_runtime.py`, `test_streaming_agent.py`, `conftest.py` | Runtime/history/cost/streaming/trace tests and live fixture adapted to current agent/tool contract |

The remaining live streaming test targets the current March Pareto. It has not
been run during cleanup. Archived old integration tests and judge calibration
are deliberately not silently repointed to the new data. Current backend,
agent, UI, batch, labeling and holistic judge tests remain in the offline suite.

## Historical documentation and frozen evidence

The root and package READMEs now describe only the supported execution path.
`notebooks/README.md` marks each notebook's status. Root Week 3–5 reflections
carry a historical-status notice. These documents under `submissions/` retain
their historical execution results and context:

- `async-migration.md`, `conversation-context.md`, `streaming.md` and
  `pydanticai-exploration.md`: earlier runtime experiments and contracts.
- `week4-judge-improvements.md`, `week4-llm-judge-evidence.md`: old zero-removal judge.
- `week5-usage-data/`: old-agent interactions, remote trace checks and report.

All saved `source_snapshot/` trees remain unchanged, including their copies of
`agent.py` and old tools. Those are immutable provenance for collected answers,
not additional maintained agents. Baseline answers, labels, scenario CSVs,
judgments, manifests and numerical evaluation results were not modified.

A new batch after this refactor must use a **new output directory**: runtime
source hashes changed. Resuming a pre-removal run against changed source remains
invalid. Existing baseline review and judge validation continue using frozen
sources, without rerunning the reporting agent. Exact pre-removal execution can
be inspected/restored in a separate checkout of checkpoint `5ed6251`.

## Cleanup verification

- Offline suite: **277 passed, 1 deselected, 7 subtests passed**. The deselected
  test makes real model calls; archived old-contract tests are outside collection.
- Scenario validation: 50 scenarios, 54 turns, unchanged category counts.
- Saved-label/judge validation: 54 human labels (35 Good, 19 Bad), one recorded
  execution error, 53 planned judge calls. Validation made no model calls.
- Package CLI help loads successfully through the new entry point.
- AST comparison with the checkpoint confirms `_history` and `_run_with_agent`
  were extracted without behavior changes.
- Maintained Python modules contain no imports of the removed agent/prompt.
- Git comparison confirms submissions, runtime data and scenario CSVs are unchanged.
- Maintained guide links and `git diff --check` pass.
