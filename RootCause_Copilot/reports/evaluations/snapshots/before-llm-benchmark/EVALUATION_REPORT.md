# Evaluation results

Generated 2026-11-01 08:22 UTC by `scripts/run_evaluation.py` from stored experiment rows.

**Runtime: local.** `local` means real processes and real failures under the local supervisor, not Kubernetes.

## Detection

| Measure | Result |
|---|---|
| Faults injected | 11 |
| Detected | 11 |
| Missed | 0 |
| Mean detection delay | 14.155 s |
| Median detection delay | 14.191 s |
| Control runs (no fault) | 1 |
| False alarms in control runs | 0 |
| Invalid or failed runs (excluded) | 0 |

## Diagnosis

| Mode | Model | Analysed | Top-1 | Top-3 | Evidence relevance | Mean analysis time |
|---|---|---|---|---|---|---|
| rules | - | 11 | 11/11 (100.0%) | 11/11 (100.0%) | 94.5% | 0.026 s |

## By scenario

| Scenario | Injected | Detected | Top-1 correct by mode |
|---|---|---|---|
| container_restart | 1 | 1 | rules: 1/1 |
| cpu_pressure | 1 | 1 | rules: 1/1 |
| database_failure | 1 | 1 | rules: 1/1 |
| http_500 | 2 | 2 | rules: 2/2 |
| invalid_config | 1 | 1 | rules: 1/1 |
| memory_pressure | 1 | 1 | rules: 1/1 |
| network_latency | 1 | 1 | rules: 1/1 |
| packet_loss | 1 | 1 | rules: 1/1 |
| pod_crash | 1 | 1 | rules: 1/1 |
| readiness_failure | 1 | 1 | rules: 1/1 |

## How to read this

- These are small samples from one laptop, so treat them as counts and not as general accuracy figures.
- The rule engine and these faults were written by the same author, so rules-mode accuracy is optimistic: it shows the rules recognise these faults, not that they would handle unseen failures.
- Different modes may cover different numbers of runs; compare the Analysed column before comparing percentages.
- Evidence relevance is the share of the top hypothesis's cited evidence matching patterns expected for that fault.
