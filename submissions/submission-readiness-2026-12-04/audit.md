# Submission readiness audit — 4 December 2026

This review evaluates the files selected for the GitHub submission commit.
The committed repository is the sole supported source of code and documentation. It uses
[the supplied rubric](criteria.md), code inspection,
frozen run manifests, current validation and historical execution evidence.
The rubric extraction is the user-supplied course criterion, not a freshly
retrieved course policy. The [README](../../README.md) is the single delivery entry point.

## 1. Executive finding

The source has a coherent supported path: Streamlit/CLI/batch -> PydanticAI
quality agent -> four tools -> deterministic JSON backend. Separate programs
collect scenarios, preserve evidence, label saved responses, judge them and
process current-contract monitoring. Historical agents survive only as reference
helpers, notebooks or frozen provenance; they are not active alternatives.

The selected agent is `quality-baseline-01` with GPT-4o mini by default. The
current judge is executor v4, verdict schema v2 and rubric v2; its default model
is still GPT-4o mini. The best recorded baseline judge result used GPT-6.2 Sol
explicitly with executor v3. Documentation now makes this distinction explicit.
No fresh live quality run is claimed after baseline restoration.

## 2. Base criteria

| Criterion | Assessment | Evidence and remaining boundary |
| --- | ---: | --- |
| Problem description | 2/2 supported | README explains dependence on IT for ad hoc quality questions, target users, workflows and the controlled reporting solution. |
| Knowledge base and retrieval | 1/2 supported | Three validated sources, catalog search, evidence retrieval, linked documents and ordered precedents. Oracle/edge tests establish deterministic behavior; no benchmark compares relevance/ranking alternatives, so the second point is not claimed. |
| Agents and LLM | 3/3 supported | Four typed, documented async tools registered in `create_quality_agent`, observed in saved real traces. No free-SQL or write tool in this source. |
| Code organization | 2/2 supported | Modular Python package; separate policy, backend, view, runtime, UI, feedback, evaluators and monitoring; active path documented. Historical helper tests/notebooks are labeled. |
| Testing | 2/2 supported | Offline backend/oracle/edge, agent validators, runtime, UI, feedback, collector, labeling, judge and monitoring tests; one live test is excluded from offline execution. Saved real-agent and LLM-judge runs complement simulated-model tests. |
| Evaluation | 3/3 defensible | Human-labeled dataset and LLM judge; recorded prompt/schema/executor/model tuning, actual fixed disagreement, rejected prompt iteration and measured agent experiments. Tuning need not imply an accepted quality gain; no overall improvement of the selected agent is claimed. |
| Monitoring | 2/2 supported | Per-turn traces, usage/cost/status/retries/latency, 81 saved real spans, local/remote reconciliation, dashboard SQL and separate owner dashboard confirmation. No new dashboard inspection is claimed today. |
| Reproducibility | 2/2 supported | Bundled demo data, Python/uv lock/template, explicit app/test/evaluation commands; tests and validations from the exact commit candidate. No company infrastructure is required. |

Supported base estimate: **17/18**, or **16/18** under a more restrictive reading
of the tuning criterion. This is an evidence-based estimate, not an official
grading decision or a guarantee. No minimum agent-accuracy threshold appears in
the supplied rubric. Report failures and measured limits rather than implying
that rubric completion establishes industrial reliability.

## 3. Bonus criteria

| Bonus | Assessment | Reason |
| --- | ---: | --- |
| Hand-crafted ground truth | 0–2/2, interpretation dependent | Human Good/Bad decisions are manual; scenarios and expected-behavior references used coding assistance. Do not claim wholly manually authored scenarios. |
| Manual evaluation against ground truth | 2/2 supported | All 54 attempted turns manually reviewed with categories, notes and exact evidence bindings. |
| User feedback | 1/1 supported | Persistent controls/storage/export and UI tests; aggregate evidence includes a real negative vote for `quality-v1`, separate from an older positive `v2` vote. Private content/database are not bundled. |
| Logs -> ground truth -> automatic evaluation | 0/2 | Pieces exist, but no demonstrated automatic candidate extraction plus human approval and evaluation pipeline. |
| Containerization | 0/1 | No project Dockerfile. |
| Compose | 0/2 | No project Compose setup. |
| Makefile | 1/1 supported | Setup, app, tests, validation, review and combined checks. |
| Dependency management | 1/1 supported | Python project, uv lock and virtual environment workflow. |
| CI/CD | 0/2 | No project CI/CD workflow. Running the tests manually is not CI. |
| UI | 1/1 supported | Streamlit chat and CLI. |
| Cloud deployment | 0/2 evidenced | No public cloud agent deployment is evidenced. Logfire cloud monitoring is not an agent hosting URL. |

Supported bonus estimate: **6–8/17**. Combined estimate: **22–25/35**, allowing
both interpretation ranges. This avoids claiming missing infrastructure or
reinterpreting human-label provenance to obtain points.

## 4. Quality and iteration evidence

Selected baseline: 50 scenarios, 54 turns, 53 collected final answers and one
execution error. Human labels: 35 Good and 19 Bad. Acceptance is 35/54 = 64.8%
including the error, or 35/53 = 66.0% among final answers. These are different
denominators and neither is held-out production accuracy.

Human Bad categories: ten misinterpretation, four wrong scope, three incomplete,
one hallucination and one execution error. They expose quantity/denominator,
causality, closure-date, scope and omission failures. The backend can return
correct values while the final synthesis remains wrong.

Judge run 05: 53 valid LLM verdicts, zero judge errors; 43 agreements, 18 detected
Bad, ten false Bad relative to unchanged human labels, zero false Good. Accuracy
81.13%, Bad precision 64.29%, Bad recall 100%. The one agent execution error is
handled deterministically outside LLM alignment. The continuation directory is
not counted as a second independent run. Disagreements are not automatically
errors of the judge or a reason to overwrite the original human gold.

Prompt v2 repaired the weather-refusal disagreement; earlier quote substring
validation caused discarded verdicts and was replaced with a separate audit.
Shorter prompt v3 lost recall and was rejected. The stronger model comparison
improved development alignment, with provider-default settings as a limitation.
The current executor v4 adds optional unlabeled evaluation; it has no fresh
full-baseline live quality measurement in this preparation.

The full improved-agent batch received 20 automatic Good versus baseline 25
under the same stronger judge, with failures retained. Its inherited-label
subset is not independent new human evaluation of all 54 turns. The retained before/after comparison exposes changed failures and regressions. Returning
to the baseline is a documented measured selection, not an assertion that
no tuning was attempted or that the selected agent improved.

## 5. Integrity and monitoring checks

[Snapshot checks](snapshot_checks.json) verified **465 frozen files in 10
manifests**, with zero missing files or mismatches for manifests with source
snapshots. The repository contains other manifests for diagnosis/restoration
metadata; these are not falsely counted as validated source snapshots.
Baseline restored-source hashes and baseline/improved human label hashes match
the restoration record. Four exported tool names and absence of imports of the
retired agent/prompt were checked. The reporting policy, backend and runtime remain unchanged. A conditional
rendering expression in the labeling UI was replaced with explicit branches
after a fresh-environment check exposed unwanted Streamlit magic rendering;
the existing five labeling-UI regressions pass with the correction.

The runtime sources load: 16 manufacturing orders, 28 controls, 873 catalog codes
and ten documents. Programming/control/defect/link validation runs in the backend.
This checks the supplied snapshot's structure and contract, not external real-data
semantics or retrieval relevance.

Saved monitoring was recomputed without overwriting historical reports: all nine
turns reconcile against 81 local spans and 81 previously retrieved real Logfire
rows. Original run: eight completed turns, one failure, eight conversations.
The dashboard confirmation is owner-supplied and remains separate from
automated API evidence. No new model or remote Logfire calls were made.

The commit candidate passed **288 tests, one deselected test and seven subtests**
in a separate environment containing only indexed source files. All scenario,
label and monitoring validations passed. No untracked input or additional
application implementation was needed.

Fresh test/validation outcomes, documentation links and credential exclusion
checks for the commit candidate are recorded in [verification.json](verification.json).
[Feedback aggregates](feedback_aggregate.json) disclose only contract/rating
counts, without questions, comments, answers or identifiers. Feedback is distinct
from manually labeled evaluation responses.

## 6. Documentation corrections and deployment

Delivery-facing documentation is in English with an explicit reading route:
README -> architecture/evaluation/monitoring.
Local `.env` variants and workstation credential/configuration directories are
also excluded from Git publication; `.env.example` remains distributable.
Redundant setup, version, reviewer and extended-reference guides were removed.
Historic course reports, old audits,
notebooks and frozen snapshots retain their dates and provenance. The three technical guides
distinguish agent quality from judge alignment, live defaults from selected
recorded models, and executor v4 from historical v3 measurements.

The [application configuration](../../README.md#run) describes only the
committed JSON implementation. The submission requires no additional application
source or company database. Publication uses the reviewed Git commit; setup and
evaluation instructions refer to the repository contents.

## 7. Remaining limitations and next work

- Retrieval relevance/ranking benchmark and justified comparison of approaches.
- New manually reviewed or held-out cases, particularly representative real data.
- Clearer tool-level separation of programming reference, TE passes and unique
  production; current prompt/validators do not resolve all interpretation errors.
- Reviewed feedback/trace candidates promoted into new evaluation cases, preserving
  provenance rather than automatically treating model verdicts as gold.
- Optional CI and container infrastructure, not prerequisites invented for this
  preparation and not claimed as already implemented.

These are explicit product/evidence gaps. This submission preserves the current
working prototype, documents both successful and unsuccessful experiments and
provides reproducible synthetic evidence without claiming production readiness.
