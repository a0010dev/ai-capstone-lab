# Model comparison — GPT-4o mini versus GPT-6.2 Sol

GPT-6.2 Sol improves development-set alignment substantially on this experiment,
especially failure detection. It remains a review aid, with ten disagreements
against original human Good labels, rather than a replacement for human review.

## Controlled inputs

Run 5 uses prompt v2 and unchanged executor v3, matching run 3. Prompt bytes,
all 53 evidence payloads, original human-label bindings, source hashes for the
executor/resolver/cost module, package versions, schema, repeat count and
concurrency were checked. Only the selected model configuration changes. Model
provider defaults differ: the executor explicitly sets temperature 0 only for
GPT-4o mini, and leaves GPT-6.2 Sol's sampling/reasoning settings at provider
defaults. This is a practical configuration comparison, not an isolation of model
weights under identical sampling settings. The reporting agent is not rerun.

All 54 attempted turns are represented: 53 LLM-judged final answers and one
deterministic agent execution failure, excluded from the LLM metrics.

## Results against original human labels

| Metric | Run 3: GPT-4o mini | Run 5: GPT-6.2 Sol |
| --- | ---: | ---: |
| Accuracy | 35/53 = 66.0% | 43/53 = 81.1% |
| Bad precision | 11/22 = 50.0% | 18/28 = 64.3% |
| Bad recall | 11/18 = 61.1% | 18/18 = 100% |
| Correctly accepted Good | 24 | 25 |
| False Bad | 11 | 10 |
| False Good | 7 | 0 |
| Valid LLM verdicts | 53/53 | 53/53 |
| Judge request errors | 0 | 0 |
| Unverified quotes | 60 | 0 |

Bad is the positive class. Accuracy increases by 15.1 percentage points; all
18 human-labeled failures with a saved final answer are detected in this run.
This 100% recall is conditional on these 18 development cases, not a guarantee
for new failures. No original human label has been changed, including the disputed
Good in `varied_phrasing_08:1`.

## Evidence-based rationale checks

The new judge correctly identifies the one-code-per-rejected-board violation in
`happy_path_04:1`, document creation dates mislabeled as closure dates in
`happy_path_11:1`, and the unsupported inference of different causes in
`varied_phrasing_05:1`. These are substantive improvements over the weaker model's
explanations, not just matching labels.

Remaining disagreement needs human adjudication. For example, in
`happy_path_10:1` it acknowledges both cited defect records but demands underlying
TE control records for denominator support. The original human review accepted
the supplied breakdown and defect IDs. That is a completeness/materiality
threshold disagreement, rather than an invented claim that no IDs appear.

The remaining ten disagreements, their reasons and the evidence are retained in
the comparison CSV and per-turn records. They include strict evidence requirements,
causal sufficiency and scope/terminology caveats. They must not automatically be
treated as ten proven judge errors or used to overwrite the gold labels.

## Cost and execution provenance

Official documentation checked on 2026-12-01 lists GPT-6.2 Sol short-context
Standard rates of $2/M input tokens and $10/M output tokens:
[model documentation](https://developers.openai.com/api/docs/models/gpt-6.2-sol),
[pricing](https://developers.openai.com/api/docs/pricing).

The saved calls report 508,105 input and 9,859 output tokens. Applying those rates
without cache billing adjustments gives a **base estimate of $1.1148**. This is
not an invoice; cache reads/writes and uncollected attempts can change the bill.
The unchanged repository cost module has no price for this model, so the native
summary cost remains null. A separate `cost_estimate.json` preserves the rates,
formula, sources and available cache metadata without rewriting the summary.

The initial process stopped before aggregate export with 49 checkpoint records.
Only the five missing cases were continued using the same source hashes,
configuration and evidence. The 49 existing records were retained; the five new
records were copied from the documented `continuation-01` run and combined for
the final summary/CSV. Earlier in-flight calls without saved outputs may still
have incurred usage. `continuation.json` and the saved recovery driver document
this distinction; this was not a second full run or best-of selection.

## Project decision

Retain GPT-6.2 Sol with prompt v2/executor v3 as the stronger judge candidate for
the next measured agent-improvement iteration. Do not automatically relabel data
or change the deployed reporting agent. Validate the candidate with new
independently human-labeled cases before claiming generalization or using it as
an autonomous acceptance gate. All five runs remain available, including the
unsuccessful prompt simplification. This is one observed run per configuration.

Artifacts: [summary](quality-judge-05/summary.json),
[comparison CSV](quality-judge-05/comparison.csv),
[manifest](quality-judge-05/manifest.json),
[cost estimate](quality-judge-05/cost_estimate.json),
[continuation provenance](quality-judge-05/continuation.json).
