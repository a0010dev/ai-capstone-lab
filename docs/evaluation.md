# Evaluation of the selected version

This guide distinguishes agent quality, judge agreement and execution success.
See the [README version table](../README.md#version) for executable defaults and
historical model configurations.

## Dataset, human review and provenance

[Scenarios](../evals/scenarios.csv): 50 English scenarios derived from eight use
cases. Four have two turns, giving 54 attempted turns. Types: 16 happy path,
eight varied phrasing, ten edge, six out of scope and ten breaking. Reference
date: 2026-04-15. Every scenario starts a fresh conversation; follow-ups preserve
native history only within that scenario.

[Expected-behavior references](../evals/scenario_reference.csv) were proposed with
coding assistance using the supplied business contract, deterministic oracle
and source documents. These are review aids, not human gold and not agent input.
The [54 human labels](../submissions/evaluation-q2/quality-baseline-01-095e18322dc1/labels.csv)
are the manually reviewed gold decisions, bound to exact answers/evidence.
Neither the judge nor this preparation changes them.

| Selected baseline measure | Result | Meaning |
| --- | ---: | --- |
| Attempted turns | 54 | All 50 scenarios attempted |
| Collected final answers | 53 | Successful collection, not necessarily correct |
| Execution errors | 1 | Retained and human-labeled Bad |
| Human Good / Bad | 35 / 19 | 64.8% accepted including the execution error |
| Human acceptance among final answers | 35/53 = 66.0% | Development-set acceptance, not held-out accuracy |

Bad categories: ten misinterpretation, four wrong scope, three incomplete,
one hallucination and one execution error. Failures include cause/action
confusion, unsupported closure dates, incorrect withdrawal interpretation,
scope/denominator mistakes and omissions. This is a working prototype with
measured limitations, not a validated industrial decision system.

## Judge results and iteration

The current executor is v4 with structured `reasoning`, `label`, failure category,
answer quotations and minor issues. Prompt v2 is selected. Quote matching is an
audit warning rather than a reason to discard a schema-valid verdict. Default
calibration requires complete human labels; `--allow-unlabeled` enables automatic
review without creating gold. Alignment uses only labeled valid LLM verdicts.

The judge loads `evals/business_contract.txt` as evaluation input. The
[architecture guide](architecture.md#data-and-metric-interpretation) summarizes
those business rules for readers; the contract file is an internal evaluation
resource, not an additional setup guide.

| Recorded run | Prompt / executor / model | Valid LLM verdicts | Agreement | Bad precision | Bad recall |
| --- | --- | ---: | ---: | ---: | ---: |
| 01 | v1 / v1 / GPT-4o mini | 37/53 | 35.1% | 31.4% | 100% |
| 02 | v2 / v2 / GPT-4o mini | 34/53 | 64.7% | 33.3% | 50.0% |
| 03 | v2 / v3 / GPT-4o mini | 53/53 | 66.0% | 50.0% | 61.1% |
| 04 | v3 / v3 / GPT-4o mini | 53/53 | 66.0% | 50.0% | 38.9% |
| 05 | v2 / v3 / GPT-6.2 Sol | 53/53 | 81.1% | 64.3% | 100% |

Bad is positive. The agent execution error is classified deterministically and
excluded from LLM alignment. Judge failures are excluded too, so early low
coverage matters. Run 05 contains 25 accepted Good, 18 detected Bad, ten false
Bad relative to original labels and zero false Good. The ten disagreements
still require human adjudication; disagreement alone does not establish which
party is wrong. Continuation records preserve the interrupted run without
counting resumed cases twice.

An actual fixed disagreement is `out_of_scope_01:1`: prompt v1 penalized a correct
weather refusal; v2 explicitly recognized appropriate out-of-scope refusal and
returned Good. Run 02 also changed schema; run 03 separately improved executor
coverage. The shorter v3 lost failure recall and was rejected. Run 05 changes
model configuration, including provider-default sampling/reasoning. These are
development comparisons, not held-out validation or isolated causal estimates.

[Detailed judge iterations](../submissions/evaluation-q3/judge_iteration_report.md)
and the
[run-05 model comparison](../submissions/evaluation-q3/model_comparison_05.md)
contain detailed provenance and before/after examples.

## Agent experiments and selected baseline

A later candidate received 20 automatic Good verdicts out of 54 attempted turns,
versus 25 for the baseline under the same judge. It did not establish an overall
improvement, so the baseline was retained. Only 23 candidate answers had inherited
human labels; the automatic counts are not a fresh human quality measurement.
The [full comparison](../submissions/evaluation-q3/quality-improved-01/README.md)
and [paired answers](../submissions/evaluation-q2/quality-improved-01-d33bbcb187cb/baseline-comparison/review.md)
preserve the evidence.

The reported quality results correspond to the selected baseline policy and the
original evaluation snapshot. The bundled catalog now contains only demo codes
and family headings; published historical catalogs also retain matches present
in saved tool results. Each affected run's `catalog_excerpt.json` records the
original and published hashes. Answers, tool results, labels and run manifests
are unchanged. No full live evaluation was repeated after the catalog reduction
or the later runtime and UI changes.

## Reproduce the workflow

```sh
# Offline tests, input validation and audits of all saved results; no API requests.
make check
# Inspect saved baseline answers, labels and evidence without calling a model.
make review
```

The tests exercise calculations, data validation, conversations, streaming,
failure handling, feedback, human-label bindings and judge behavior using local
models. The separate saved-evidence audit verifies source hashes (including the
declared catalog excerpts), recomputes all six judge runs and reconciles the
recorded local/remote monitoring spans. It reads committed artifacts without
contacting the model provider or Logfire or overwriting the reports.

Without Make, the equivalent commands are:

```sh
uv run --locked pytest -m "not integration and not judge_calibration" -q
uv run --locked python -m evals.scenario_batch --validate-only
uv run --locked python -m evals.judge --validate-only
uv run --locked python -m monitoring.collect --validate-only
uv run --locked python -m evals.verify_saved
uv run --locked streamlit run label_evals.py --server.port 8502
```

To repeat the LLM judge on the already labeled baseline, without recollecting
agent responses:

```sh
# Paid current judge on saved baseline responses.
uv run --locked python -m evals.judge --prompt evals/judge_prompt_v2.txt \
  --model gpt-6.2-sol --output submissions/evaluation-q3/new-judge-run
```

To evaluate a new agent collection, first collect answers, then review that exact
run and judge it against its new labels:

```sh
# Paid agent collection: new directory, fixed baseline evaluation model.
uv run --locked python -m evals.scenario_batch --model gpt-4o-mini \
  --output submissions/evaluation-q1/new-agent-run

# Human review of the new answers, with a separate labels file.
CAPSTONE_LABEL_RUN=submissions/evaluation-q1/new-agent-run \
  CAPSTONE_LABELS_CSV=submissions/evaluation-q2/new-agent-run/labels.csv \
  uv run --locked streamlit run label_evals.py --server.port 8502

# Offline check after all attempted answers have complete human labels.
uv run --locked python -m evals.judge \
  --run submissions/evaluation-q1/new-agent-run \
  --labels submissions/evaluation-q2/new-agent-run/labels.csv --validate-only

# Paid judge on this new collection and its labels.
uv run --locked python -m evals.judge --prompt evals/judge_prompt_v2.txt \
  --run submissions/evaluation-q1/new-agent-run \
  --labels submissions/evaluation-q2/new-agent-run/labels.csv \
  --model gpt-6.2-sol --output submissions/evaluation-q3/new-agent-judge
```

In PowerShell, set `$env:CAPSTONE_LABEL_RUN` and `$env:CAPSTONE_LABELS_CSV`
to those paths before launching the review app. The sidebar displays the active
run and labels path. Existing environment variables override `.env`; set
`OPENAI_JUDGE_MODEL` or pass `--model` to select a different judge.

Each new collection requires evidence-bound human review. Labels are tied to
exact answers and cannot be transferred to changed evidence without review.
Judge verdicts support triage; agreement alone does not validate the reasoning
or replace human review.
