# Submission evidence

Start with the repository README and its three technical guides. This directory
contains supporting evidence rather than another set of setup instructions.

`make verify-evidence` audits the saved runs offline: source hashes, human-label
bindings, judge metrics and local/remote trace reconciliation. It reads these
artifacts without API keys or changes to the recorded results.

| Evidence to review | Location |
| --- | --- |
| Application screenshot with bundled JSON data | [README demo](../README.md#demo) |
| Visual monitoring evidence, separate from the saved run | [Dashboard screenshot](../monitoring/README.md#dashboard-screenshot) |
| Local SQL Server implementation screenshots | [Architecture](../docs/architecture.md#local-sql-server-implementation) |
| Selected agent: 50 scenarios / 54 turns | [Baseline batch](evaluation-q1/quality-baseline-01/) |
| Human gold: 35 Good / 19 Bad | [Baseline labels](evaluation-q2/quality-baseline-01-095e18322dc1/labels.csv) |
| Judge prompt and executor iterations, including a corrected disagreement | [Iteration report](evaluation-q3/judge_iteration_report.md), [runs 01–05](evaluation-q3/) |
| Stronger-judge model comparison and continuation provenance | [Run-05 comparison](evaluation-q3/model_comparison_05.md) |
| Detailed audit of judge/human disagreements | [Disagreement analysis](evaluation-q3/disagreement_review_03.md) |
| Why the baseline was retained | [Selection summary](../docs/evaluation.md#agent-experiments-and-selected-baseline), [full comparison](evaluation-q3/quality-improved-01/README.md) |
| Current-contract monitoring | [Verified run](monitoring-quality-2026-12-02/run-01/monitoring_review.md) |
| Collected feedback, counts only | [Feedback summary](feedback_summary.json) |
| Criterion-by-criterion assessment | [README self-evaluation](../README.md#self-evaluation) |

The five judge runs are retained because they show different prompt/schema,
executor and model changes, including a fixed refusal disagreement and a rejected
prompt. Their recorded inputs, answers and verdicts remain intact. Baseline and
improved human labels are preserved. The improved agent's complete batch/judge results
support the selection decision without relying on partial candidate experiments.

The three published source catalogs contain only codes referenced by the demo
cases or saved catalog matches, plus family headings and associated sections.
Each affected run has a `catalog_excerpt.json` recording original and published
hashes, such as the [baseline excerpt record](evaluation-q1/quality-baseline-01/catalog_excerpt.json).
Original run manifests and other frozen sources remain unchanged.

The retained reports explain the measured quality, judge calibration, source
identity and selection decision. Batch answers, labels, verdicts, traces and their
frozen source snapshots preserve the evidence behind those reports. New runs
require new directories; labels remain bound to the exact reviewed answers.
