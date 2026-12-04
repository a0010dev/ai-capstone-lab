# Current quality-agent monitoring report

Generated: 2026-12-02T19:16:58.591484+00:00

Source: **logfire_api**. Trace reconciliation: **True**.
Dashboard UI inspection: **not performed by this verifier**.

9 turns across 8 conversations; 8 completed, 1 failed.
Estimated total cost: $0.03363855 USD.

| Metric | Known sum | Mean | Median | P95 | Unknown |
| --- | ---: | ---: | ---: | ---: | ---: |
| input_tokens | 194697 | 21633 | 15928 | 81454 | 0 |
| output_tokens | 7390 | 821.1111111111111 | 500 | 2687 | 0 |
| requests | 32 | 3.5555555555555554 | 2 | 9 | 0 |
| estimated_cost_usd | 0.03363855 | 0.0037376166666666668 | 0.0026723999999999997 | 0.0138303 | 0 |
| duration_ms | 151077.64162200148 | 16786.40462466683 | 10808.888821999972 | 56767.46657900003 | 0 |
| first_text_ms | 34094.895799999904 | 3788.3217555555448 | 3869.806615000016 | 6579.888397999639 | 0 |
| tool_retries | 2 | 0.2222222222222222 | 0 | 1 | 0 |
| output_retries | 7 | 0.7777777777777778 | 0 | 3 | 0 |

Instrumented tool attempts: {"analyze_quality": 11, "get_quality_evidence": 5, "find_quality_precedents": 4, "search_defect_catalog": 2}

| Turn | Status | Trace ID | Verified |
| --- | --- | --- | --- |
| march_summary:1 | completed | `01a2382d97efdaab31e62c407337a74c` | True |
| comparison:1 | completed | `01a2382dba8641b059e915587831dd65` | True |
| case_evidence:1 | completed | `01a2382de66c349c5584488aad06a837` | True |
| precedents:1 | failed | `01a2382e33b9181f209b4b4673292ca2` | True |
| catalog:1 | completed | `01a2382f13890c956dd719d4c0b1742b` | True |
| conversation:1 | completed | `01a2382f35577b2c2d2a22397451620d` | True |
| conversation:2 | completed | `01a2382f72f31612db43bfda6ed2c740` | True |
| zero_te:1 | completed | `01a2382f9582df576ddfef984fae0d9b` | True |
| out_of_scope:1 | completed | `01a2382fee0d1505dfa068041aacae35` | True |

Not graded; completed means a response was collected, not correct.

Repository estimates, not invoices. Missing usage or unpriced models give unknown totals.

Session duration is end-to-end per turn; first_text_ms is first streamed text, possibly provisional. P95 uses nearest rank; this small smoke set is not a performance benchmark.
