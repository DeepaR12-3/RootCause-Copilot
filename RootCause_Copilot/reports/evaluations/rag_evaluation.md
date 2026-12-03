# RAG evaluation

Generated 2026-11-02 14:13 UTC by `scripts/evaluate_rag.py` from stored rows. Batch `05dca1f7`, model `llama3.2:1b`, 10 saved incidents, one per scenario.

Retrieval and citations are scored separately. Root-cause ranking still comes from the rules, so neither score says anything about top-1 accuracy.

## Retrieval accuracy

Did the search find the guide a person would pick for the known cause? No model is involved.

| Query | Right guide first | Right guide in top 3 | Right section in top 3 | Mean reciprocal rank |
|---|---|---|---|---|
| After, evidence only (rules' answer hidden) | 6/10 (60%) | 8/10 (80%) | 8/10 (80%) | 0.683 |
| After (v4-rules-rank), as used in combined mode | 7/10 (70%) | 9/10 (90%) | 9/10 (90%) | 0.8 |

### By incident

| Scenario | Expected | Before: first result | After, evidence only: first result | After, with rules: first result | Right guide in top 3 (before / evidence only / with rules) |
|---|---|---|---|---|---|
| pod_crash | pod_terminated | not run | test > Common causes | test > Common causes | not run / no / no |
| container_restart | app_crash | not run | CrashLoopBackOff troubleshooting > How to investigate | CrashLoopBackOff troubleshooting > Common causes | not run / yes / yes |
| database_failure | db_unavailable | not run | test > Common causes | test > Common causes | not run / yes / yes |
| cpu_pressure | cpu_saturation | not run | High CPU and CPU saturation > How to investigate | High CPU and CPU saturation > How to investigate | not run / yes / yes |
| memory_pressure | memory_exhaustion | not run | OOMKilled and memory exhaustion > What it means | OOMKilled and memory exhaustion > How to investigate | not run / yes / yes |
| network_latency | network_latency | not run | Network latency and packet loss between services > Resolution | Network latency and packet loss between services > Latency | not run / yes / yes |
| packet_loss | packet_loss | not run | HTTP 500 error spikes > How to investigate | Network latency and packet loss between services > Packet loss | not run / no / yes |
| invalid_config | invalid_config | not run | CrashLoopBackOff troubleshooting > How to investigate | CrashLoopBackOff troubleshooting > How to investigate | not run / yes / yes |
| http_500 | application_error | not run | HTTP 500 error spikes > Resolution | HTTP 500 error spikes > How to investigate | not run / yes / yes |
| readiness_failure | readiness_failure | not run | Readiness and liveness probes > Readiness failures | Readiness and liveness probes > Readiness failures | not run / yes / yes |

## Citation accuracy

What the model did with the retrieved sections. Only the model's own citations count, not evidence the rules attached.

| Version | Analyses | Model answered | Model failed (fell back to rules) | Analyses keeping a citation | Guides cited | Valid (retrieved section) | Rejected, section doesn't fit the cause | **Relevance: right guide for the cause, of those kept** | Right guide for the incident, of those cited | Right section for the incident | Evidence citations valid | Mean analysis time |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v4-rules-rank | 10 | 9 | 1 | 9/10 (90%) | 18 | 18/18 (100%) | 1 | 14/17 (82%) | 14/18 (78%) | 14/18 (78%) | 100.0% | 2105.447 s |

Citations by result position, in the newest version: D1: 8, D2: 9, D3: 0. 30 sections were shown to the model across 10 analyses. Citing only the first results would mean the model is following position, not reading for relevance.

### What the model cited

| Scenario | Model | Prompt / output tokens | Time | Top cause | Retrieved | Cited, with the cause it was cited for | Rejected |
|---|---|---|---|---|---|---|---|
| pod_crash | ok | 719 / 85 | 27.4 s | pod_terminated | D1 test > Common causes<br>D2 CrashLoopBackOff troubleshooting > How to investigate<br>D3 Invalid application configuration > How to investigate | D2 CrashLoopBackOff troubleshooting > How to investigate (for pod_terminated) | D1 |
| container_restart | ok | 768 / 150 | 36.6 s | app_crash | D1 CrashLoopBackOff troubleshooting > Common causes<br>D2 CrashLoopBackOff troubleshooting > How to investigate<br>D3 Invalid application configuration > Symptoms | D1 CrashLoopBackOff troubleshooting > Common causes (for app_crash)<br>D2 CrashLoopBackOff troubleshooting > How to investigate (for app_crash) | none |
| database_failure | ok | 700 / 98 | 33.8 s | db_unavailable | D1 test > Common causes<br>D2 Database connection failures > How to investigate<br>D3 Database connection failures > Symptoms | D1 test > Common causes (for db_unavailable)<br>D2 Database connection failures > How to investigate (for db_unavailable) | none |
| cpu_pressure | failed | None / None | 10806.7 s | cpu_saturation | D1 High CPU and CPU saturation > How to investigate<br>D2 High CPU and CPU saturation > Resolution<br>D3 Database connection failures > Symptoms | none | none |
| memory_pressure | ok | 795 / 88 | 9947.2 s | memory_exhaustion | D1 OOMKilled and memory exhaustion > How to investigate<br>D2 OOMKilled and memory exhaustion > What it means<br>D3 CrashLoopBackOff troubleshooting > How to investigate | D1 OOMKilled and memory exhaustion > How to investigate (for memory_exhaustion)<br>D2 OOMKilled and memory exhaustion > What it means (for memory_exhaustion) | none |
| network_latency | ok | 714 / 90 | 36.0 s | network_latency | D1 Network latency and packet loss between services > Latency<br>D2 Network latency and packet loss between services > Resolution<br>D3 High CPU and CPU saturation > How to investigate | D1 Network latency and packet loss between services > Latency (for network_latency)<br>D2 Network latency and packet loss between services > Resolution (for network_latency) | none |
| packet_loss | ok | 726 / 87 | 38.0 s | packet_loss | D1 Network latency and packet loss between services > Packet loss<br>D2 Network latency and packet loss between services > How to investigate<br>D3 HTTP 500 error spikes > How to investigate | D1 Network latency and packet loss between services > Packet loss (for packet_loss)<br>D2 Network latency and packet loss between services > How to investigate (for packet_loss) | none |
| invalid_config | ok | 706 / 184 | 49.3 s | invalid_config | D1 CrashLoopBackOff troubleshooting > How to investigate<br>D2 Invalid application configuration > Resolution<br>D3 CrashLoopBackOff troubleshooting > Common causes | D1 CrashLoopBackOff troubleshooting > How to investigate (for invalid_config)<br>D2 Invalid application configuration > Resolution (for invalid_config) | none |
| http_500 | ok | 686 / 104 | 43.4 s | application_error | D1 HTTP 500 error spikes > How to investigate<br>D2 HTTP 500 error spikes > Resolution<br>D3 test > Symptoms | D1 HTTP 500 error spikes > How to investigate (for application_error)<br>D2 HTTP 500 error spikes > Resolution (for application_error) | none |
| readiness_failure | ok | 536 / 93 | 36.1 s | readiness_failure | D1 Readiness and liveness probes > Readiness failures<br>D2 Readiness and liveness probes > How to investigate<br>D3 Database connection failures > Resolution | D1 Readiness and liveness probes > Readiness failures (for readiness_failure)<br>D2 Readiness and liveness probes > How to investigate (for readiness_failure) | none |

## How to read this

- Ten incidents, one per scenario, from one laptop. Treat these as counts, not general accuracy figures.
- The retrieval changes were adjusted while looking at batch `cc1e01d4`, so its "after" retrieval figures are optimistic for unseen failures. Batch `05dca1f7` was held back from tuning, but it repeats the same 10 fault scenarios with different saved evidence, so it is not a test on new kinds of failure.
- `citation_experiment.md` shows relevance falling when the same sections are shown in reverse order: the model cites by position, so its relevance mostly reflects retrieval order.
- These rows were written to a throwaway database copy, not to the demonstration data.
- "After, with rules" puts the rule engine's answer in the query, and the rules are correct on all 10 of these incidents. Where the rules are wrong, retrieval would follow them. "Evidence only" is the fairer measure of the search itself.
- In the new version the output schema limits IDs to those shown to the model, so "valid" is close to guaranteed by construction and says little.
- "Right guide for the cause it was cited for" is the meaningful citation score. "Right guide for the incident" counts a guide as right even if the model used it to support an unrelated cause, and it rises whenever retrieval improves, whatever the model does.
- The section targets accept several sections where a guide's sections all help, so the section columns are a lenient test and may match the guide columns.
- The right guide for each cause is a fixed hand-written mapping (`RELEVANT_DOCUMENTS` in `backend/app/services/evaluation.py`), written by the same author as the guides.
- Older results did not record how many evidence citations the model made, so their evidence validity shows n/a.
