# Submission evidence

Start with the repository README and its three technical guides. This directory
contains supporting evidence rather than another set of setup instructions.

| Evidence to review | Location |
| --- | --- |
| Application screenshot with bundled JSON data | [README demo](../README.md#demo) |
| Visual monitoring evidence, separate from the saved run | [Dashboard screenshot](../monitoring/README.md#dashboard-screenshot) |
| Additional SQL Server experiment screenshots | [Architecture](../docs/architecture.md#sql-server-experiment) |
| Selected agent: 50 scenarios / 54 turns | [Baseline batch](evaluation-q1/quality-baseline-01/) |
| Human gold: 35 Good / 19 Bad | [Baseline labels](evaluation-q2/quality-baseline-01-095e18322dc1/labels.csv) |
| Judge prompt, executor and model iterations | [Runs 01–05 and reports](evaluation-q3/), [assignment answers](evaluation_submission.md) |
| Why the improved agent was rejected | [Selection report](agent_selection.md), linking the complete before/after evidence |
| Current-contract monitoring | [Verified run](monitoring-quality-2026-12-02/run-01/monitoring_review.md) |
| Selected source identity | [Restoration record](baseline-restoration-2026-12-03/README.md) |
| Rubric and integrity checks | [Submission audit](submission-readiness-2026-12-04/audit.md) |

The five judge runs are retained because they show different prompt/schema,
executor and model changes, including a fixed refusal disagreement and a rejected
prompt. Their frozen sources and inputs remain intact. Baseline and improved
human labels are preserved. The improved agent's complete batch/judge results
support the selection decision without relying on partial candidate experiments.

Preliminary agent runs, intermediate diagnostics and superseded audits are
excluded. Small earlier coursework records remain only where historical
reflection documents reference them; they are not the active implementation.
New runs require new directories. Never copy human labels onto changed answers
without checking their evidence bindings.
