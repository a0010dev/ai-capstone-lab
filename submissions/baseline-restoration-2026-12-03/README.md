# Selected capstone submission version

On 2026-12-03, the evaluated **quality-baseline-01** was selected for submission.
The later availability feature and prompt iterations did not establish a reliable
overall improvement. The [retained comparison](../agent_selection.md) documents
the decision to keep the baseline. Those changes are not enabled in the delivered
agent. The default remains **gpt-4o-mini**; an explicit
`OPENAI_MODEL` or CLI `--model` setting still overrides it.

## What was restored

The authoritative source is the frozen
[baseline batch](../evaluation-q1/quality-baseline-01).
Its manifest hashes were checked before restoration.

- `quality.py`, `quality_instructions.py` and `quality_view.py` are byte-identical
  to that snapshot.
- `quality_agent.py` matches the snapshot except for importing the shared runtime
  from `runtime.py`, rather than the removed legacy `agent.py`.
- All four registered tool functions have the same Python AST as the baseline.
  The module keeps the removal of the three legacy tools.
- The three source JSON files and `quality_models.py` match baseline hashes.

The current runtime retains streaming, native conversation history, resource
cleanup and monitoring. The current Streamlit app retains feedback and evidence
views. Existing browser conversations reset once when switching to this revision,
so experimental tool calls cannot leak into the baseline history.

This restores the evaluated business policy and tool contract, not a byte-identical
historical deployment. It does not promise identical regenerated model answers.
No paid model rerun was performed for this restoration.

## Evidence retained

The baseline batch contains 50 scenarios and 54 attempted turns: 53 collected
responses and one execution error. Its human review records 35 Good and 19 Bad
labels; the error remains part of that denominator. These are historical baseline
results, not newly measured production accuracy.

The final baseline judge report remains in
[quality-judge-05](../evaluation-q3/quality-judge-05).
Later full improved runs, human labels, judge results, prompt iterations and model
comparisons remain unchanged under `submissions/`. Human labels were not relabeled
or copied to a new run as part of this restoration.

The [restoration artifact](.)
contains the previous active source, the archived availability tests, hashes,
intentional adaptations and offline verification. The archived tests specify an
experimental API that the selected baseline does not provide; they remain
available for future development rather than running against the baseline.

For the current judge and defaults, see the [active version map](../../README.md#version).
The committed JSON implementation is the supported submission backend.

## Known limitations and verification

Dataset-wide availability questions remain a known baseline limitation. There
is no `overview_only` parameter. Quantity interpretation and other failures found
during human review remain documented; selecting the baseline does not resolve
them. The app displays the fixed snapshot coverage and asks for a period or OF.

`make check` verifies the deterministic backend, oracle cases, agent validators,
streaming and conversation handling, app, feedback, monitoring and saved evaluation
inputs without model calls. The exact outcome is recorded in the restoration
artifact's `validation.txt`. The dashboard and previous remote traces remain
historical evidence; no new remote trace verification is claimed here.
