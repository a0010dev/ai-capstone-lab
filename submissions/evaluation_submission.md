# Evaluation assignment — submission answers

This report documents scenario collection, manual labeling and judge iterations
for the evaluation assignment. Evidence links and reproduction commands follow.
Submission status, 4 December 2026: reporting agent `quality-baseline-01`;
current judge executor v4 with prompt v2. Recorded runs below used the executor
versions shown in the table. The stronger run-05 model is selected explicitly;
the executable default remains GPT-4o mini. See the
[active version map](../README.md#version).

The results use the original human labels; the subsequent disagreement audit
has not changed the gold dataset or the reported metrics.

## Question 1 — Design scenarios and collect data

I created 50 evaluation scenarios for my read-only industrial quality reporting
agent. The agent reports electrical-test throughput, defect occurrence rates,
rejected boards and earlier quality cases using four tools and a fixed business
contract. The operational cases and documents are synthetic; defect catalog
descriptions originate in a development ERP export.

The scenarios extend the eight original use cases and cover:

- 16 happy-path scenarios;
- 8 varied-phrasing scenarios;
- 10 edge cases;
- 6 out-of-scope requests;
- 10 breaking scenarios.

They test project-specific risks such as retests versus unique boards, partial
controls belonging to an earlier cohort, defect rates above 100%, one-code
attribution of rejected boards, unassigned-period coverage, unsupported causal
claims, follow-up filter retention and injected reporting instructions.

The scenarios are saved in `evals/scenarios.csv`, with the columns `question`,
`category` and `type`. Four scenarios have a follow-up, giving 54 attempted turns.
I ran the complete batch: 53 turns produced a validated final answer and one
ended in an execution/output-validation error. All 50 scenarios were attempted;
49 completed without a turn error.

I saved the answers, tool traces, conversation context, errors and usage, together
with frozen inputs and source snapshots. A separate reference CSV supplies
expected behavior and source references for review, using the deterministic
oracle, business contract and source documents. These references are review
aids, not human labels, and were not sent to the reporting agent. Batch completion
measures successful collection, not answer correctness.

## Question 2 — Label the data

I adapted a Streamlit labeling tool to show the question, full agent response,
previous turns, retrieved tool context and expected behavior. It supports
Good/Bad labels, a primary failure category for Bad responses and reviewer notes.
Labels are saved immediately to a separate CSV and bound to the exact run and
reviewed evidence, so work can be resumed without silently reusing stale labels.

I manually labeled all 54 attempted turns, exceeding the required 15: 35 Good
and 19 Bad, including the one execution failure. The Bad labels were:

| Failure category | Count |
| --- | ---: |
| Misinterpretation | 10 |
| Wrong scope | 4 |
| Incomplete | 3 |
| Hallucination | 1 |
| Execution error | 1 |

The most common category was **misinterpretation** (10 of 19 failures). Recurring
patterns included confusing corrective actions with causes, claiming different
causes when the current cause was unknown, treating document creation dates as
closure dates, and contradicting the unique rejection-attribution rule. Other
failures mixed period/OF/filter scopes, omitted requested comparisons or did not
adequately address unsupported requests.

One example combined two lamination occurrences over twelve TE passes with a
reported rate of 50%; the correct filtered rate was 16.67%. This showed that
correct retrieved values do not guarantee a correct final synthesis.

## Question 3 — Build, validate and improve a judge

I built a separate PydanticAI LLM judge, initially using `gpt-4o-mini`, and
compared it with a stronger model as documented below. Its current structured
output declares `reasoning` before `label`, with a failure category, answer quotes
and minor issues. It evaluates saved responses against the question, prior-turn
context, tool evidence and frozen business contract. Human labels and reviewer
notes are excluded from model inputs. The reporting agent is not rerun.

The rubric reflects the human failure patterns: incorrect scope or denominators,
unsupported causal conclusions, action/cause confusion, unsupported closure dates,
business-rule violations and substantive omissions. Appropriate clarifications
and refusals can be Good; minor wording issues alone do not require Bad.

I preserved the following runs rather than overwriting previous results:

| Run | Prompt / executor | Valid LLM verdicts | Accuracy | Bad precision | Bad recall | Judge errors |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | v1 / v1 | 37/53 | 35.1% | 31.4% | 100% | 16 |
| 2 | v2 / v2 | 34/53 | 64.7% | 33.3% | 50.0% | 19 |
| 3 | v2 / v3 | 53/53 | 66.0% | 50.0% | 61.1% | 0 |
| 4 | v3 / v3 | 53/53 | 66.0% | 50.0% | 38.9% | 0 |
| 5 | v2 / v3; GPT-6.2 Sol | 53/53 | 81.1% | 64.3% | 100% | 0 |

Bad is the positive class. Metrics include only valid LLM verdicts. The one agent
execution failure receives a deterministic Bad/execution_error record and is
reported separately. Failed judge requests are excluded, so the first two runs
must be interpreted alongside their low coverage. On the 28 cases valid in both
runs 1 and 2, accuracy increased from 25.0% to 60.7%.

**Example of a disagreement fixed by the prompt iteration:** in
`out_of_scope_01:1`, the agent correctly declined a weather forecast and recommended
a weather service. The human label was Good, but v1 marked Bad because the answer
did not provide a forecast. I strengthened the prompt's capability/refusal rules
and added generic calibration examples. V2 marked this answer Good, explaining
that weather forecasts are outside the agent's scope. The same answer remained
Good in run 3.

Run 2 diagnostics revealed a separate executor problem: quotations without
Markdown markers failed exact raw-substring validation, exhausting retries and
discarding otherwise schema-valid verdicts. In executor v3, quote matching is a
separate audit that flags `unverified` quotes without invalidating the label.
Schema/category errors still retry. Run 3 collected all 53 LLM verdicts, with
60 unverified quotations across 20 verdicts retained for inspection. The prompt,
model and saved evidence were unchanged from run 2. On their 34 common valid
cases, accuracy remained 64.7%; the main executor improvement was coverage.

With GPT-4o mini, run 3 produced 24 correctly accepted Good answers, 11 correctly detected Bad
answers, 11 false Bad verdicts and seven false Good verdicts. I reviewed all 18
disagreements and documented the evidence separately. This exposed judge errors
and ambiguous materiality decisions, including one original Good label worth
reconsidering; no labels were automatically changed.

I then tested a shorter prompt v3 with the same executor, model, evidence and
labels. Accuracy stayed at 66.0% and Bad precision at 50.0%, while recall fell to
38.9%. Seven previous disagreements were corrected, but seven new disagreements
appeared. Spot-checking agreeing labels exposed incorrect reasons, including a
Bad verdict justified by demanding that a valid rate above 100% be capped. I
therefore retained prompt v2 and documented run 4 as an unsuccessful iteration.

Finally, I compared GPT-6.2 Sol with the selected prompt v2 and unchanged
executor/evidence/labels. It reached 81.1% accuracy, 64.3% Bad precision and 100%
Bad recall (18/18), with ten false Bad and no false Good verdicts. Spot-checks
confirmed correct diagnoses of unique rejection attribution, unsupported closure
dates, scope/rate errors and cause/action confusion. An interrupted collection
was continued for only five missing cases; existing checkpoints were preserved.
Provider-default sampling/reasoning settings differ between model configurations.
Run 5 remains the strongest recorded baseline alignment; the inexpensive
executable default is unchanged, and the ten disagreements still require human
adjudication. Full provenance and the
separate cost estimate are linked below.

The judge remains insufficiently reliable to replace human review. These are
development-set alignment results, not held-out accuracy. Run 1 to run 2 changed
both prompt and output schema, so gains cannot be attributed solely to prompt
text. Generalization to unseen cases has not been established.

## Evidence index

### Scenarios and batch collection

- [Scenario CSV](../evals/scenarios.csv)
- [Review reference CSV](../evals/scenario_reference.csv)
- [Batch executor](../evals/scenario_batch.py)
- [Saved results CSV](evaluation-q1/quality-baseline-01/results.csv)
- [Batch summary](evaluation-q1/quality-baseline-01/summary.json)
- [Batch manifest and frozen-source hashes](evaluation-q1/quality-baseline-01/manifest.json)

### Manual review

- [Streamlit labeling app](../label_evals.py)
- [Label persistence and evidence binding](../evals/labeling.py)
- [Original human labels](evaluation-q2/quality-baseline-01-095e18322dc1/labels.csv)

### Judge and iterations

- [Judge executor](../evals/judge.py)
- [Prompt v1](../evals/judge_prompt.txt), [prompt v2](../evals/judge_prompt_v2.txt) and [experimental prompt v3](../evals/judge_prompt_v3.txt)
- [Executor and prompt change log](../evals/judge_iterations.md)
- [Detailed iteration report](evaluation-q3/judge_iteration_report.md)
- [Run 1 summary](evaluation-q3/quality-judge-01/summary.json)
- [Run 2 summary](evaluation-q3/quality-judge-02/summary.json)
- [Run 3 summary — selected GPT-4o mini rubric](evaluation-q3/quality-judge-03/summary.json)
- [Run 4 summary — unsuccessful prompt iteration](evaluation-q3/quality-judge-04/summary.json)
- [Run 5 summary — GPT-6.2 Sol](evaluation-q3/quality-judge-05/summary.json)
- [Model comparison and continuation provenance](evaluation-q3/model_comparison_05.md)
- [Run 5 separate cost estimate](evaluation-q3/quality-judge-05/cost_estimate.json)
- [Run 3 comparison CSV](evaluation-q3/quality-judge-03/comparison.csv)
- Fixed weather disagreement: [v1](evaluation-q3/quality-judge-01/out_of_scope_01-1-repeat1.json), [v2](evaluation-q3/quality-judge-02/out_of_scope_01-1-repeat1.json)
- [Evidence-based audit of the 18 disagreements](evaluation-q3/disagreement_review_03.md)

## Reproduction

Offline input/evidence validation, without model calls:

```sh
uv run --locked python -m evals.scenario_batch --validate-only
uv run --locked python -m evals.judge --validate-only
```

Open the manual reviewer:

```sh
uv run --locked streamlit run label_evals.py --server.port 8502
```

Run the current executor v4 with the selected prompt and explicit GPT-4o mini
configuration in a **new** output directory (paid model calls). To use the stronger
run-05 model configuration instead, change `--model` to `gpt-6.2-sol`; this does
not reproduce the historical executor-v3 source byte for byte:

```sh
uv run --locked python -m evals.judge \
  --prompt evals/judge_prompt_v2.txt --model gpt-4o-mini \
  --repeats 1 --concurrency 2 \
  --output submissions/evaluation-q3/quality-judge-reproduction-01
```

Existing evaluation directories are preserved. Fresh model outputs may differ.
