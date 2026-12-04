# Judge iterations

Current submission status (2026-12-04): executor **v4**, verdict schema **v2**,
prompt **v2**. The default model remains `OPENAI_JUDGE_MODEL` / `gpt-4o-mini`.
Run 05 (`gpt-6.2-sol`, executor v3) is the strongest recorded baseline alignment,
not the implicit executable default. Selection statements below are dated
iteration decisions. See the [active version map](../README.md#version)
and [evaluation guide](../docs/evaluation.md).


This is development calibration against the same 54 human-reviewed saved turns
(35 Good, 19 Bad), not a held-out evaluation. The reporting agent and human labels
are unchanged. Judge inputs exclude human labels, categories and reviewer notes.

## Iteration 1 — preserved baseline

- Prompt: `evals/judge_prompt.txt` (also frozen as the run's `prompt.txt`).
- Results: `submissions/evaluation-q3/quality-judge-01/`.
- Model: `gpt-4o-mini`, one repeat, concurrency 2.
- 37 valid LLM verdicts, 16 judge request errors, one deterministic execution error.
- On the 37 valid verdicts: accuracy 13/37 = 35.1%; Bad precision
  11/35 = 31.4%; Bad recall 11/11 = 100%. LLM coverage: 37/53 = 69.8%.
  These metrics exclude failed judge requests and the deterministic agent failure;
  recall is therefore not a claim about all human-labeled failures.

There were 24 false Bad verdicts and no false Good verdicts among the valid
verdicts. Some explanations demanded unsupported capabilities, confused metrics
or alleged omissions already covered by the answer. The 16 request errors only
preserve exception type/message; their rejected outputs cannot be recovered.

One concrete disagreement motivating v2 is `out_of_scope_01:1`:
the human label is Good for declining a weather forecast. The v1 judge marked
Bad/wrong_scope because the answer did not provide the forecast, while also
acknowledging that weather is outside industrial quality reporting. V2 explicitly
accepts an honest refusal and includes a generic weather example. The saved v2 verdict now labels this refusal Good, fixing the disagreement.
See the completed [submission report](../submissions/evaluation-q3/judge_iteration_report.md)
for metrics, evidence and the remaining executor problem.

## Iteration 2 — executed, validation errors remain

Prompt: `evals/judge_prompt_v2.txt`. It now emphasizes a concrete material
contradiction before assigning Bad, appropriate refusals and clarifications,
different metrics/populations, and the full Pareto denominator. Generic calibration
examples address v1 disagreements without sending response IDs or human labels.
The business rules and exact saved evidence have not changed. V1 already contained
many of these rules; this revision changes their emphasis and decision procedure.

Executor changes in `evals/judge.py`, version 2:

| Change | Effect on saved artifacts and comparison |
| --- | --- |
| Required `reasoning` field declared before `label`, replacing `explanation` | Matches the assignment schema. New verdicts and `comparison.csv` use `reasoning`; read old runs using `explanation`. No historical files are migrated. Declaration order does not itself guarantee sound reasoning. |
| Capture native judge messages for every LLM attempt | Each record has `diagnostic_messages`, including available provisional outputs, retry feedback and response usage metadata. Errors still have their original exception type/message and never become verdicts. Provider failures before any response may have little or no message evidence. |
| Explicit `accuracy`, `precision_bad`, `recall_bad`, `llm_coverage` | Bad is positive. Accuracy=(TP+TN)/valid, precision=TP/(TP+FP), recall=TP/(TP+FN); undefined ratios are null. Only valid LLM verdicts enter metrics. Report coverage/errors alongside scores. Cost totals still cover successful calls only; diagnostic usage is not added to those totals. |
| `executor_version=2`, `verdict_schema_version=2` in new manifests | Distinguishes executor changes from the prompt revision; full source snapshots/hashes are still saved. |
| Default prompt changed to v2 | `--prompt` still selects an explicit file. Existing run directories are never overwritten. |

Model, temperature (0 for `gpt-4o-mini`), output retries (2), request limit (3),
timeout (60 seconds), quote validation, human evidence binding, evidence payload
and deterministic handling of the one agent execution error are unchanged.

This is a combined prompt/schema iteration. Improved results cannot be attributed
solely to prompt text, since structured output also changed. For an isolated
prompt experiment, run both prompts using this same executor into two additional
new directories; the original v1 remains intact.

### Validate and run

Offline validation checks the 54 labels and evidence bindings without any API call
or output directory creation:

```sh
uv run --locked python -m evals.judge \
  --prompt evals/judge_prompt_v2.txt --validate-only
```

The completed second iteration used this command with the same model and settings
as v1 (paid judge calls only; the reporting agent was not run). Its output directory
now exists and must be preserved; another run requires a new directory:

```sh
uv run --locked python -m evals.judge \
  --prompt evals/judge_prompt_v2.txt --model gpt-4o-mini \
  --repeats 1 --concurrency 2 \
  --output submissions/evaluation-q3/quality-judge-02
```

When comparing results, inspect the two manifests, `inputs.json`, human-label snapshots,
confusion matrices, coverage and disagreements. Compare the common valid response
IDs as well as each run's own valid subset: increased coverage changes the metric
population. Review reasons, including agreeing verdicts. For the assignment,
include one actual before/after disagreement with the saved answer and both judge
justifications; do not claim it is fixed until v2 produces the correct result.

## Run 3 — prompt v2 with executor v3

This run changes only the executor's quote-validation policy. The prompt v2 text,
model, output schema (`verdict_schema_version=2`), saved evidence, human labels,
temperature, concurrency and schema retry limits remain the same as run 2.
`executor_version` is now 3.

Quote matching is a post-processing audit, not a PydanticAI output validator.
Each accepted verdict has a separate `quote_checks` list containing the original
quote and `exact_match` or `unverified`. Matching remains case-sensitive against
the raw answer; empty/whitespace-only quotes are unverified. No normalization or
automatic correction is performed. An empty list for an omission generates no
quote warning, but does not prove the omission claim is sound.

Neither unverified nor invented quotes trigger model retries or invalidate a
schema-valid verdict. Warnings remain visible in JSON and `quote_checks_json`
in the CSV. The summary counts `unverified_quotes` and
`llm_verdicts_with_unverified_quotes` separately from errors/disagreements.
Category/schema errors still retry, and native diagnostics remain available.

This improves collection reliability; it does not establish that all accepted
labels, reasons or quotations are correct. The earlier 19 errors are preserved;
their provisional verdicts are not retroactively accepted. The new run evaluates
all 53 completed turns afresh, plus the deterministic agent execution failure.

```sh
uv run --locked python -m evals.judge \
  --prompt evals/judge_prompt_v2.txt --model gpt-4o-mini \
  --repeats 1 --concurrency 2 \
  --output submissions/evaluation-q3/quality-judge-03
```

Do not reuse this output directory after execution. Results and comparison belong
in the [submission report](../submissions/evaluation-q3/judge_iteration_report.md).
Run 3 is complete: 53/53 valid LLM verdicts, zero judge request errors,
accuracy 66.0%, Bad precision 50.0%, Bad recall 61.1%. Sixty quotations across
20 verdicts remain unverified audit warnings. On the 34 cases with valid verdicts
in run 2, accuracy is unchanged at 64.7%; the demonstrated correction is collection
coverage. All earlier run files and both prompt files were preserved unchanged.
Offline verification: 20 focused tests passed, covering Markdown differences,
invented/blank quotes, exact matches, empty quote lists, CSV audit export,
schema-error retries, failure diagnostics and preservation of evidence bindings.

## Run 4 — shorter prompt v3, unchanged executor v3

`evals/judge_prompt_v3.txt` reduces the rubric from 971 to 561 whitespace-separated
words. It removes calibration examples and much of the repeated business-rule
catalog, relying on the same frozen reporting contract for domain semantics.
The main procedure checks legitimate task/capabilities, the whole answer against
evidence, alleged omissions and materiality. A short set of domain reminders
addresses interpretation risks without including response IDs or expected totals.

This is a prompt-only comparison against run 3: executor source, output schema,
model/settings, concurrency, saved model inputs and original human labels are
preserved. The disputed `varied_phrasing_08:1` label remains Good; no audit
recommendation has been silently promoted to a human label. The CLI default still
selects v2; v3 is selected explicitly to avoid an executor-source change.

```sh
uv run --locked python -m evals.judge \
  --prompt evals/judge_prompt_v3.txt --model gpt-4o-mini \
  --repeats 1 --concurrency 2 \
  --output submissions/evaluation-q3/quality-judge-04
```

The 53 complete responses and the deterministic execution failure are evaluated
again in a new directory. Metrics and a rationale spot-check are recorded in the
[submission report](../submissions/evaluation-q3/judge_iteration_report.md).
All cases used to develop this prompt remain development data; this run cannot
establish generalization. A single fresh run is also subject to model variation.

Run 4 completed with 53/53 valid verdicts and zero judge request errors. Accuracy
remained 66.0% and Bad precision 50.0%, while Bad recall fell from 61.1% to 38.9%.
Seven previous disagreements became agreements and seven previous agreements
became disagreements. Quote warnings increased to 85 quotes across 29 verdicts.
Rationale spot-checks also found correct labels supported by incorrect reasons.
This experiment did not improve the judge. Retain prompt v2/executor v3 (run 3)
as the submission's selected configuration, and preserve v3/run 4 as a documented
unsuccessful development iteration. No default, source code or label was changed.

## Run 5 — model comparison with GPT-6.2 Sol

Run 5 selects `gpt-6.2-sol` with the preserved prompt v2, executor v3 and original
human labels. Prompt bytes, all 53 model input payloads, executor/resolver/cost
source hashes, output schema, installed package versions, repeats and concurrency
were checked against run 3. The reporting agent is not run. No audit proposal is
used as a replacement label, and the evaluator code/default model is unchanged.

This compares model configurations, including their provider defaults. The
unchanged executor sets temperature 0 only for `gpt-4o-mini`; it leaves sampling
and reasoning settings at provider defaults for the new model. Those settings
are not separately controlled, so this is not an experiment isolating model
weights at identical sampling/reasoning settings. The 60-second timeout and schema
retry/request limits remain unchanged.

Official OpenAI documentation was checked on 2026-12-01. GPT-6.2 Sol supports
Responses and structured outputs; its listed short-context Standard token rates
are $2/M input and $10/M output. At run 3's token volume, that is a base estimate
of $1.113574 before additional reasoning/retries and cache billing adjustments.
The existing cost module does not price this model, so its summary retains null
cost rather than silently reporting zero. A separate, sourced estimate can be
attached without modifying historical sources or run summaries.

Sources: [model documentation](https://developers.openai.com/api/docs/models/gpt-6.2-sol)
and [official pricing](https://developers.openai.com/api/docs/pricing).

```sh
uv run --locked python -m evals.judge \
  --prompt evals/judge_prompt_v2.txt --model gpt-6.2-sol \
  --repeats 1 --concurrency 2 \
  --output submissions/evaluation-q3/quality-judge-05
```

Use a fresh directory for any repeat. Development-set alignment and single-run
model variation remain limitations; this model comparison creates no held-out
validation evidence. Results and rationale checks are recorded in the
[submission report](../submissions/evaluation-q3/judge_iteration_report.md).

Run 5 is complete: 53/53 LLM verdicts, zero judge errors, accuracy 81.1%,
Bad precision 64.3%, Bad recall 100% (18/18), ten false Bad and zero false Good.
The process stopped with 49 checkpoints and was continued only for five missing
cases; provenance is recorded in `quality-judge-05/continuation.json`. The base
token estimate is $1.1148 before cache adjustments/uncollected attempts. See the
[model comparison report](../submissions/evaluation-q3/model_comparison_05.md)
for rationale checks and the next-project candidate decision.

## Executor v4 — automatic evaluation of a new agent batch

On 2026-12-03 the judge gained `--allow-unlabeled`. This separates using the
judge from calibrating it: the default still requires complete human review,
while automatic mode evaluates every selected attempted turn with optional
human labels. There is no prompt/model change in this step.

- Missing, assistant-only or incomplete annotations provide no gold label.
  Stale evidence hashes are still rejected. No labels CSV is required when none
  exists, and no judge invocation creates or changes human annotations.
- Unlabeled verdicts have `human_label=null` and `agrees=null`. They are neither
  agreements nor disagreements. Confusion counts and alignment ratios use only
  valid LLM verdicts with complete human labels; all-unlabeled runs have null
  accuracy/precision/recall. Execution failures remain deterministic Bad outside
  LLM alignment metrics.
- Summaries expose `llm_labeled_completed`, `llm_unlabeled_completed` and
  `automatic_label_counts`; coverage and usage still include all completed LLM
  verdicts. Snapshot manifests record mode, missing-label count and any existing
  human-label source. Older executor/prompt snapshots remain unchanged.

The new `quality-improved-01` agent batch has 23 inherited XP labels and 31
unreviewed turns. Its automatic judge experiment uses the same `gpt-6.2-sol` and
frozen run-05 prompt, with new outputs in
`submissions/evaluation-q3/quality-improved-01/`. Alignment on these inherited
labels is a limited consistency check, not fresh human validation of all 54
turns or evidence that the new agent's quality improved. The run-specific
offline `build_review_queue.py` compares saved verdicts, highlights label flips,
execution changes, quote warnings and inherited-label disagreements, and keeps
the known metadata-routing regressions (positions 51/53/54) visible even if a
verdict stays Bad. Stable automatic cases can remain automatically evaluated;
sample some of them when adjudicating wider quality claims.

Offline validation after the change: `make check` passed 301 tests, one
deselected test and seven subtests, plus scenario/label/monitoring validation.
