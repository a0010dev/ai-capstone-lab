# Agent selection — baseline versus improved

The selected reporting agent is `quality-baseline-01`. A later availability/prompt
variant was run on the same 50 scenarios / 54 turns and assessed with the same
stronger judge model and frozen rubric. It did not establish an overall quality
gain, so its reporting policy was not promoted. Current app/runtime observability
is retained separately from that policy decision.

| Measure | Baseline | Improved |
| --- | ---: | ---: |
| Collected final answers | 53/54 | 53/54 |
| Automatic Good | 25 | 20 |
| Automatic Bad, including one execution error | 29 | 34 |
| Available human labels | 54 | 23 inherited, 31 pending |

These automatic counts are judge decisions, not fresh human acceptance of every
improved response. The 86.96% judge agreement on 23 inherited labels must not be
compared as overall quality against the baseline's 81.13% agreement on 53 answers.
Execution errors also moved between cases despite equal totals.

The retained evidence is sufficient to inspect the comparison:

- [Baseline batch](evaluation-q1/quality-baseline-01/) and [improved batch](evaluation-q1/quality-improved-01/): full questions, answers, tools, manifests and frozen source/data.
- [Baseline human labels](evaluation-q2/quality-baseline-01-095e18322dc1/labels.csv) and [improved labels](evaluation-q2/quality-improved-01-d33bbcb187cb/labels.csv): original decisions and inherited-label provenance, unchanged.
- [Paired answer review](evaluation-q2/quality-improved-01-d33bbcb187cb/baseline-comparison/review.md): answer changes, label transfer limits and execution differences.
- [Baseline judge summary](evaluation-q3/quality-judge-05/summary.json) and [improved judge report](evaluation-q3/quality-improved-01/README.md): same model/rubric and explicit metric denominators.
- [Restoration record](baseline-restoration-2026-12-03/README.md): selected files and retained runtime adaptations.

An important regression involved `breaking_07:1`, `breaking_09:1` and
`breaking_10:1`: mixed overview/report requests could lose the requested scope.
The [review queue](evaluation-q3/quality-improved-01/review_queue/) keeps these
cases visible alongside other changed verdicts. This comparison supports retaining
the baseline; it does not prove generalization or resolve its known failures.

Only the full comparison that supports the delivery decision is included here.
Intermediate diagnostics, partial candidates and preliminary eight-case runs
are not required to reproduce the retained batch, review, judge or monitoring.
