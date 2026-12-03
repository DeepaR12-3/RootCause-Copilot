# Evaluation results

Generated 2026-11-02 06:45 UTC by `scripts/run_evaluation.py` from stored experiment rows.

**Runtime: local.** `local` means real processes and real failures under a supervisor that imitates Kubernetes. **Nothing here has run on Kubernetes.** Latency and packet loss are injected in the application's HTTP client, not on the network.

## Detection

| Batch | Detected | Missed | Mean delay | Median delay | Invalid or failed |
|---|---|---|---|---|---|
| Before the fixes (05dca1f7) | 10/10 | 0 | 12.356 s | 13.343 s | 0 |
| After the fixes (cc1e01d4) | 10/10 | 0 | 15.965 s | 18.913 s | 0 |

Requiring a soft signal to persist across two polls makes some detections slower. That is the known cost of the false-alarm fix.

## Diagnosis on saved evidence

Every mode below analysed the same frozen evidence, from the batch after the fixes, one incident per scenario.

| Mode | Model and version | Analysed | Top-1 | Top-3 | Undetermined | Model failed | No valid answer | Citations rejected | Evidence relevance | Mean analysis time |
|---|---|---|---|---|---|---|---|---|---|---|
| combined | llama3.2:1b v2 | 10 | 7/10 (70.0%) | 10/10 (100.0%) | 0 | 2 | 0 | 1 | 81.7% | 64.73 s |
| combined | llama3.2:1b v2-rules-rank | 10 | 10/10 (100.0%) | 10/10 (100.0%) | 0 | 2 | 0 | 1 | 79.2% | 71.344 s |
| combined | llama3.2:1b v3-rules-rank | 10 | 10/10 (100.0%) | 10/10 (100.0%) | 0 | 0 | 0 | 0 | 74.0% | 63.16 s |
| combined | qwen2.5:1.5b v2-rules-rank | 10 | 10/10 (100.0%) | 10/10 (100.0%) | 0 | 1 | 7 | 76 | 86.3% | 57.585 s |
| llm | llama3.2:1b v2 | 10 | 3/10 (30.0%) | 5/10 (50.0%) | 0 | 0 | 0 | 1 | 58.3% | 53.935 s |
| llm | qwen2.5:1.5b v2 | 10 | 1/10 (10.0%) | 1/10 (10.0%) | 7 | 0 | 7 | 92 | 13.2% | 43.308 s |
| rules | rules-v2 | 10 | 10/10 (100.0%) | 10/10 (100.0%) | 0 | 0 | 0 | 0 | 94.0% | 0.018 s |

## Retrieval and citation accuracy

Scored separately, because a model can cite badly from good results or honestly from poor ones. See `rag_evaluation.md` for the incident-level detail.

| Model and version | Right guide first | Right guide in top 3 | Right section in top 3 | Mean reciprocal rank | Analyses citing a guide | Guides cited | Valid | Right guide for the cause cited | Right guide for the incident | Right section for the incident | Evidence citations valid |
|---|---|---|---|---|---|---|---|---|---|---|---|
| llama3.2:1b v2 | 6/10 | 6/10 | 6/10 | 0.6 | 0/10 | 0 | n/a | n/a | n/a | n/a | n/a |
| llama3.2:1b v2-rules-rank | 6/10 | 6/10 | 6/10 | 0.6 | 0/10 | 0 | n/a | n/a | n/a | n/a | n/a |
| llama3.2:1b v3-rules-rank | 7/10 | 10/10 | 10/10 | 0.817 | 10/10 | 30 | 100.0% | 30.0% | 83.3% | 83.3% | 100.0% |
| qwen2.5:1.5b v2-rules-rank | 6/10 | 6/10 | 6/10 | 0.6 | 0/10 | 3 | 0.0% | 0.0% | 0.0% | 0.0% | n/a |

## Top-1 by scenario

| Scenario | combined (llama3.2:1b v2) | combined (llama3.2:1b v2-rules-rank) | combined (llama3.2:1b v3-rules-rank) | combined (qwen2.5:1.5b v2-rules-rank) | llm (llama3.2:1b v2) | llm (qwen2.5:1.5b v2) | rules (rules-v2) |
|---|---|---|---|---|---|---|---|
| container_restart | 0/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 |
| cpu_pressure | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 |
| database_failure | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 |
| http_500 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 |
| invalid_config | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 |
| memory_pressure | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 |
| network_latency | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | 1/1 |
| packet_loss | 0/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 |
| pod_crash | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 |
| readiness_failure | 0/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 |

## No-fault control runs

| Scenario | Started (IST) | Result | Host CPU mean / max | Peak p95 latency | Crossed the 0.5 s alarm level? |
|---|---|---|---|---|---|
| control | 13:33:09 | clean | None / None | 0.3 s | no |
| control | 14:53:01 | clean | 19.4 / 65.3 | 0.25 s | no |
| control_host_load | 14:57:41 | clean | 93.1 / 100.0 | 0.481 s | no |
| control_host_load | 15:02:21 | clean | 92.6 / 100.0 | 0.484 s | no |
| control_host_load | 15:07:02 | clean | 92.3 / 100.0 | 0.482 s | no |
| control | 15:11:42 | clean | 68.3 / 100.0 | 0.489 s | no |

**Limit:** latency never crossed the alarm level in these runs, so the old code would not have alarmed either. They do not prove the false-alarm fix. The evidence for that fix is the regression tests and re-scoring the saved false alarms.

## Model benchmark

Model-only prompt on real saved evidence, backend and services stopped. Failed runs are included.

| Prompt | Model | Requests | Valid JSON | Top-1 | Top-3 | Citations rejected | Mean time | Load time | Generation | Peak RAM |
|---|---|---|---|---|---|---|---|---|---|---|
| v1 | llama3.2:1b | 3 | 2/3 | 0/3 | 1/3 | 3 | 76.8 s | 6.14-6.72 s | 6.7-6.8 tokens/s | 1.56 GB |
| v1 | qwen2.5:1.5b | 3 | 0/3 | 0/3 | 0/3 | 0 | 79.1 s | not recorded | not recorded | 1.23 GB |
| v2 | llama3.2:1b | 5 | 5/5 | 1/5 | 2/5 | 0 | 55.5 s | 2.86-10.45 s | 7.4-7.8 tokens/s | 1.55 GB |
| v2 | qwen2.5:1.5b | 5 | 4/5 | 1/5 | 1/5 | 26 | 53.0 s | 2.97-5.97 s | 9.0-9.2 tokens/s | 1.2 GB |

With prompt v1, invalid JSON was caused by an output limit of 350 tokens set too low, which cut answers off. The failed runs are kept in `snapshots/`.

## What the model added in combined mode, prompt v2

| Model | Analyses | Answer usable | Cut off or failed | No valid citation | Explanation added to top cause | Retrieved documents the model cited | Extra model-only ideas |
|---|---|---|---|---|---|---|---|
| llama3.2:1b | 10 | 8 | 2 | 0 | 6 | 0 | 5 |
| qwen2.5:1.5b | 10 | 2 | 1 | 7 | 1 | 0 | 0 |

With prompt v2, retrieval returned 3 documents for every combined analysis and they are recorded with each result, but the model did not cite them. Prompt v3 is scored in the section above.

## Incidents with no fault injected

| Detected (IST) | Incident | Diagnosis when recorded |
|---|---|---|
| 12:53:48 | High response latency on inventory | network_latency |
| 13:02:02 | High response latency on storefront | network_latency |

## How to read this

- These are small samples from one laptop, one incident per scenario, so treat them as counts and not as general accuracy figures.
- The rules and the faults have the same author, and the rules were adjusted after seeing these failures. Rules accuracy shows they recognise these faults, not that they would handle unseen ones.
- Combined mode with rules ranking gets its top answer from the rules whenever the rules have one, so it can't beat rules-only on top-1. What it adds is the model's explanation and document citations.
- The prompt was improved using some of these same scenarios, so LLM results may be slightly optimistic.
- Evidence relevance is the share of the top hypothesis's cited evidence matching patterns written for each fault, which makes it a weak measure.
- Results labelled `v2` in combined mode are from the earlier design, where the model chose the order. They are kept deliberately.
- Results labelled `v3-rules-rank` add the improved retrieval query and citable documents. Retrieval and citation scores use a hand-written mapping from each cause to its guide, and the retrieval changes were adjusted on these same incidents, so they may be optimistic.

See also `rag_evaluation.md`, `llm_benchmark.md`, `rules_regrade.md`, and `snapshots/` for archived earlier runs, including failed ones.
