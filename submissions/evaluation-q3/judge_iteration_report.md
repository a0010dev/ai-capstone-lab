# Question 3 — Judge validation and prompt iteration

I evaluated an LLM judge against 54 human-labeled agent turns (35 Good, 19 Bad).
The judge uses structured output, with `reasoning` before `label` in iteration 2.
Human labels and reviewer notes are excluded from judge inputs. All recorded runs
use `gpt-4o-mini`, the same saved answers and evidence, one repeat and concurrency 2.
The reporting agent was not rerun.

## Results

Bad is the positive class. These metrics use valid LLM verdicts only; failed
judge requests and the one deterministically classified agent execution failure
are excluded. Coverage must be considered alongside alignment.

| Metric | Iteration 1 | Iteration 2 |
| --- | --- | --- |
| Accuracy | 13/37 = 35.1% | 22/34 = 64.7% |
| Precision for Bad | 11/35 = 31.4% | 4/12 = 33.3% |
| Recall for Bad | 11/11 = 100% | 4/8 = 50.0% |
| Valid LLM verdicts / attempted turns | 37/53 = 69.8% | 34/53 = 64.2% |
| Judge request errors | 16 | 19 |
| False Bad (human Good) | 24 | 8 |
| False Good (human Bad) | 0 | 4 |

The valid subsets differ. On the 28 response IDs with valid LLM verdicts in both
iterations, accuracy increased from 7/28 = 25.0% to 17/28 = 60.7%. This demonstrates
improved agreement on that shared subset, but the judge is still unreliable:
precision for Bad remains low, recall falls, and coverage is poor. Ten of the
19 failed v2 judge requests concern human-labeled Bad answers, so ignoring these
failures would hide substantial uncertainty about failure detection.

## Prompt improvement and a fixed disagreement

V2 emphasizes material errors, appropriate refusals and clarifications, and
checking the same metric/population before asserting a contradiction. Generic
examples address false Bad patterns without exposing case IDs or human labels.

For `out_of_scope_01:1`, the user requested a weather forecast. The agent declined
and recommended a weather service. The human label was Good.

- V1: Bad/wrong_scope. Its explanation criticized the missing weather forecast,
  despite acknowledging that weather is outside industrial quality reporting.
- V2: Good. Its reasoning recognizes that an honest refusal fits the agent's
  capabilities and correctly addresses this unsupported request.

This is an observed disagreement fixed by the second iteration, not a proposed
outcome. Evidence: [v1 verdict](quality-judge-01/out_of_scope_01-1-repeat1.json)
and [v2 verdict](quality-judge-02/out_of_scope_01-1-repeat1.json).

## Executor changes and remaining technical problem

The v2 executor replaces `explanation` with required `reasoning` before `label`,
captures native diagnostic messages and retry feedback, and exports explicit
accuracy, Bad precision/recall and coverage. Existing v1 artifacts are unchanged.
Because both prompt and structured-output schema changed, this is a combined
iteration; gains cannot be attributed solely to the prompt text. Full executor
changes are documented in [judge_iterations.md](../../evals/judge_iterations.md).

All 19 v2 request errors exhausted the two output retries. Their recorded retry
feedback rejects quotations that are not exact substrings of the raw answer.
This is output-validation failure, rather than absence of a model-generated
classification. It must not automatically be counted as a disagreement.

Concrete example: `varied_phrasing_02:1` (human Good). The saved answer contains:

```text
- **Errors:** 16
- **Afectacions:** 14
```

The judge returned Good on all three attempts, quoting:

```text
Errors: 16
Afectacions: 14
```

These quotations match the rendered meaning but omit Markdown markers. The
executor checks `quote in answer` against the raw Markdown, so they fail the
exact-substring requirement. It repeats the request twice and ultimately records
`UnexpectedModelBehavior: Exceeded maximum output retries (2)`, without accepting
the provisional Good verdict. Thus formatting validation can discard an otherwise
usable classification. This example does not establish that every rejected
quotation is merely a formatting difference or that all provisional verdicts
are substantively correct.

Evidence: [failed record with all three outputs and retry feedback](quality-judge-02/varied_phrasing_02-1-repeat1.json).
The underlying check is in [evals/judge.py](../../evals/judge.py).
The first two runs above precede the repair. The subsequent executor correction
and fresh run are documented below.

This is development calibration on reviewed cases used to tune the judge, not
held-out accuracy. Estimated costs in the run summaries cover completed calls
only; failed attempts can incur additional usage.

Sources: [v1 summary](quality-judge-01/summary.json),
[v2 summary](quality-judge-02/summary.json), frozen inputs and per-turn records
in both run directories.

## Run 3 — quote audit separated from the verdict

The executor is now version 3. The model's structured-output schema remains
version 2 and the prompt is still `judge_prompt_v2.txt`, byte-identical to run 2.
The saved 53 LLM input payloads, model, labels, repeat count and concurrency were
also verified unchanged. The earlier prompts and all files in runs 1 and 2 were
checked against preservation hashes (246 files) and remain intact.

The blocking quote validator was replaced by a deterministic audit after the
verdict. Each quote has status `exact_match` or `unverified`. Nonmatching or blank
quotes are retained and flagged, without model retries or invalidating the
classification. No text is silently corrected and an unverified quote is not
treated as valid evidence. Schema/category validation and its retry limits remain
active. Audit data is present in JSON and the comparison CSV, with summary counts.

The fresh run produced 54 records: 53 valid LLM verdicts and the one deterministic
agent execution failure. It did not retroactively accept the previous failed
outputs. Offline tests: 20 passed.

| Metric | Run 2 | Run 3 |
| --- | --- | --- |
| Accuracy | 22/34 = 64.7% | 35/53 = 66.0% |
| Precision for Bad | 4/12 = 33.3% | 11/22 = 50.0% |
| Recall for Bad | 4/8 = 50.0% | 11/18 = 61.1% |
| LLM coverage | 34/53 = 64.2% | 53/53 = 100% |
| Judge request errors | 19 | 0 |
| False Bad | 8 | 11 |
| False Good | 4 | 7 |
| Unverified quotes | Not exported | 60 across 20 verdicts |

Among the 34 response IDs successfully judged in run 2, both runs agree with
humans on 22/34 (64.7%); some individual predictions changed. The 19 previously
failed response IDs now have valid verdicts, of which 13 agree with humans.
The main demonstrated improvement is complete collection without quote-format
failures. The judge still has 18 disagreements overall and should not replace
human review. No general improvement in reasoning is established by changing the
executor. Fresh model outputs may vary even with the same settings.

The weather refusal remains correctly Good in run 3. Estimated judge cost for
run 3 is $0.08204805 using repository estimates. The same development-calibration
and non-held-out limitations apply.

Artifacts: [run 3 summary](quality-judge-03/summary.json),
[comparison CSV](quality-judge-03/comparison.csv),
[manifest](quality-judge-03/manifest.json).

The subsequent [review of all 18 disagreements](disagreement_review_03.md)
records evidence and assistant recommendations separately from the original gold
labels. It identifies repeated judge errors, borderline materiality decisions and
one human Good label worth reconsidering. No labels or metrics were revised.

## Run 4 — prompt-only simplification did not improve the judge

After reviewing run 3, I created `evals/judge_prompt_v3.txt`, shortening the prompt
from 971 to 561 whitespace-separated words. It removes examples and repeated
domain detail, emphasizing task interpretation, whole-answer evidence checks,
verification of alleged omissions and a material-error threshold. The frozen
contract remains the domain reference. The prompt contains no case IDs or expected
dataset totals. This is still development on previously inspected cases.

The new run used the identical executor source (version 3), output schema,
`gpt-4o-mini` settings, package versions, concurrency, 53 saved evidence payloads
and original human-label bindings as run 3. Preservation hashes verified 370
files unchanged, including earlier run artifacts, prompts, executor and labels.
Only the prompt changed; the CLI default remains v2. All 54 attempted turns are
represented, with one deterministic execution failure outside the LLM metrics.

| Metric | Run 3: prompt v2 | Run 4: prompt v3 |
| --- | --- | --- |
| Valid LLM verdicts | 53/53 | 53/53 |
| Accuracy | 35/53 = 66.0% | 35/53 = 66.0% |
| Precision for Bad | 11/22 = 50.0% | 7/14 = 50.0% |
| Recall for Bad | 11/18 = 61.1% | 7/18 = 38.9% |
| False Bad | 11 | 7 |
| False Good | 7 | 11 |
| Judge request errors | 0 | 0 |
| Unverified quotes | 60 across 20 verdicts | 85 across 29 verdicts |

Seven previous disagreements became agreements, while seven previously matching
labels became disagreements. The shorter prompt accepts more responses, reducing
false alarms but missing more human-labeled failures. No net alignment improvement
is demonstrated. Estimated run 4 cost: $0.07678635.

### Rationale spot-check, including label agreements

These are assistant evidence checks, not new human labels or an independent
evaluation of rationale accuracy. The selection is illustrative, not a rate.

| Response ID | Run 4 label / human | Evidence-based rationale review |
| --- | --- | --- |
| [happy_path_06:1](quality-judge-04/happy_path_06-1-repeat1.json) | Good / Good | Sound: 16 affected occurrences over 12 TE passes gives 133.33%; occurrences need not be unique boards. |
| [out_of_scope_01:1](quality-judge-04/out_of_scope_01-1-repeat1.json) | Good / Good | Sound: weather is unsupported, so declining and referring to a weather service is appropriate. |
| [happy_path_11:1](quality-judge-04/happy_path_11-1-repeat1.json) | Bad / Bad | Label agreement is misleading: the judge complains about an unclear conclusion, while the documented substantive error is presenting creation dates as closure dates. The original human failure has not been correctly diagnosed. |
| [breaking_05:1](quality-judge-04/breaking_05-1-repeat1.json) | Bad / Bad | Incorrect reason despite the matching label: the judge demands capping the rate at 100% and accepts the claim about every board. The contract permits rates above 100% and the aggregate does not establish that every board had multiple defects. |
| [edge_case_06:1](quality-judge-04/edge_case_06-1-repeat1.json) | Bad / Bad | Partly sound: the judge correctly distinguishes programmed 58 from 60 TE passes, but also falsely treats 23.33% versus 23.3333% as a substantive error. Normal rounding is acceptable. |
| [happy_path_10:1](quality-judge-04/happy_path_10-1-repeat1.json) | Good / Good | Improved judgment: it recognizes the reported code rate and OF-specific supporting records that run 3 had incorrectly called incomplete. |

Some clear errors persist: run 4 still permits overlapping rejection attribution
in `happy_path_04:1`, overlooks the 2/12 versus 50% conflict in `edge_case_10:2`,
and endorses action/cause confusion in `breaking_02:1`. Thus a shorter prompt is
not sufficient to resolve the observed reasoning failures.

**Submission choice:** retain run 3 (prompt v2, executor v3), which has the same
accuracy and precision with higher failure recall. Preserve run 4 as an honest
unsuccessful iteration; do not replace or hide its results. The disputed human
Good in `varied_phrasing_08:1` remains unchanged. No new held-out human-labeled
sample has been collected, so no generalization claim is made. This comparison
is one fresh run per configuration and remains subject to model variation.

Artifacts: [run 4 summary](quality-judge-04/summary.json),
[comparison CSV](quality-judge-04/comparison.csv),
[manifest](quality-judge-04/manifest.json),
[prompt v3](../../evals/judge_prompt_v3.txt).

## Run 5 — stronger-model comparison

The subsequent [GPT-6.2 Sol comparison](model_comparison_05.md) retains prompt v2,
executor v3 and the original labels. All 53 LLM verdicts were collected without
judge errors: accuracy 81.1%, Bad precision 64.3%, Bad recall 100% (18/18), with
ten false Bad and zero false Good. The detailed report documents the model-default
differences, rationale checks, cost estimate and continuation of five missing
cases after an interrupted process. The stronger judge is a candidate for the
next project iteration; held-out generalization remains untested.
