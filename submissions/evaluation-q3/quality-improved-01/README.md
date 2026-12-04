# Automatic evaluation of the improved agent

3 December 2026. Executor v4, automatic mode (`--allow-unlabeled`).

## What changed

The judge can now evaluate an attempted answer without prior human labeling.
Calibration remains strict by default. In automatic mode, complete run-bound
human labels are optional and remain separate from model verdicts. Missing
labels yield `human_label=null` and `agrees=null`, not a disagreement. No judge
invocation writes human labels or reviewer names.

The structured verdict, judge prompt and model behavior were not changed. This
run uses the frozen `quality-judge-05/prompt.txt`, model `gpt-6.2-sol`, one repeat
and concurrency two. Executor changes affect label admission, summary denominators
and provenance only. Inputs use the new agent's saved answers/evidence; the
reporting agent was not rerun. Prompt identity and response evidence bindings are
checked by the offline comparison script.

## Results

| Measure | Result |
| --- | ---: |
| Attempted agent turns evaluated | 54 |
| Valid LLM judge verdicts | 53/53 |
| Judge request errors | 0 |
| Automatic Good | 20 |
| Automatic Bad from LLM | 33 |
| Deterministic Bad for agent execution error | 1 |
| Total automatic Bad | 34 |
| Available inherited XP labels | 23 |
| Unlabeled turns at evaluation time | 31 |
| Alignment on the 23 inherited labels | 20/23 = 86.96% |
| Bad precision on that subset | 6/9 = 66.67% |
| Bad recall on that subset | 6/6 = 100% |
| Input / output tokens | 489,219 / 10,820 |
| Unverified answer quotations | 0 |

The 31 unlabeled turns comprise 30 LLM verdicts and one deterministic execution
failure. They are not counted in alignment metrics. The three disagreements with
inherited labels are positions **24, 28 and 32**; all are inherited Good versus
judge Bad. No human labels were replaced. These are a selected development
subset, with equivalence assessed by the coding assistant at the user's request,
not 23 new independent human reviews. The 86.96% cannot be compared directly with
run 05's 81.13% on a different, larger labeled population. Neither is agent accuracy.

The repository does not price this model: `estimated_cost_usd` remains null.
The saved usage is available for a separately sourced billing estimate.

## Comparison and review priorities

Run 05 judged the baseline as 25 Good and 29 Bad (including its execution error).
With the same judge prompt/model, the new answers have:

- 10 automatic Good-to-Bad changes.
- 5 automatic Bad-to-Good changes.
- 39 unchanged automatic labels.

The automated distribution has worsened; this single development run does not
isolate the availability change from other source changes since the older batch,
generation variation or judge variation. It does not establish a causal effect
or a human-validated quality change. The previous source-level comparison and
human labels remain available separately.

The [review queue](review_queue/README.md) flags 18 turns. Two (**34 and 45**) are
already covered by an inherited XP label agreeing with the new judge; they do
not require a new label just because the automatic label changed. The remaining
**16 priorities** are:

**1, 2, 7, 8, 13, 16, 24, 28, 30, 32, 41, 46, 50, 51, 53, 54.**

Of these, 13 are unreviewed and three have inherited labels that disagree with
the judge. The other 36 turns have no priority signal and can remain automatic
results. Stable labels do not prove equivalent quality: failures may persist,
and a small spot sample remains useful. The queue also explicitly watches
positions 51/53/54 because the assistant's prior comparison found metadata
substituted for requested monthly metrics, including when a Bad label stays Bad.

Important findings for adjudication:

- **2 and 8:** wrong lamination filter and an unsupported confirmed cause.
- **13:** tool-retry exhaustion replaces a previously complete TE-conversion answer.
- **16:** remainder share is wrong (8.33% instead of 37.5%).
- **46 and 50:** the judge now accepts distinguishing cause/action and refusing
  an invented confirmation, respectively.
- **51, 53 and 54:** source-wide metadata replaces the requested January summary
  or verified rejection count; synthetic provenance is sometimes incorrectly used
  as a reason that available operational metrics cannot be calculated.

Open the saved answers for adjudication:

```sh
CAPSTONE_LABEL_RUN=submissions/evaluation-q1/quality-improved-01 make review
```

Use the positions above in the response selector. Only your Good/Bad actions
create or update human labels. Do not copy the judge's verdicts into XP labels
without adjudicating them. After adjudication, the saved model verdicts can be
compared offline with the updated labels; re-calling the model is not necessary
just to update alignment metrics.

The run-specific, read-only script regenerates the queue from saved results:

```sh
.venv/bin/python submissions/evaluation-q3/quality-improved-01/build_review_queue.py
```

It updates queue reports, not labels or verdicts. It requires completed summary
and checkpoint files, checks run IDs and evidence hashes, and compares only
repeat 1. Historical baseline run 05 is already complete, so its continuation
subdirectory is not counted again.

## Reproduction and integrity

The paid command used was:

```sh
.venv/bin/python -B -m evals.judge \
  --run submissions/evaluation-q1/quality-improved-01 \
  --allow-unlabeled --model gpt-6.2-sol \
  --prompt submissions/evaluation-q3/quality-judge-05/prompt.txt \
  --output submissions/evaluation-q3/quality-improved-01 --concurrency 2
```

That output directory now exists and must not be reused for a new experiment.
The manifest freezes executor v4, prompt, contract, available labels, source
artifacts and dependencies. Label-free `inputs.json`, per-turn verdicts and
native diagnostic messages, `comparison.csv` and `summary.json` are preserved.
The offline review queue contains additional record hashes for both judge runs.

Validation: `make check` passed **301 tests**, one deselected test and seven
subtests, plus batch/label/monitoring validations. Focused judge tests cover
unlabeled/mixed inputs, stale bindings, non-human/incomplete annotations, null
metrics when gold is absent, deterministic failures and absent-label snapshots.
Final artifact integrity checks are recorded in `validation.json`.
