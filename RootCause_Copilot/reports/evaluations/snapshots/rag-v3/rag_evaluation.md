# RAG evaluation

Generated 2026-11-02 06:41 UTC by `scripts/evaluate_rag.py` from stored rows. Batch `cc1e01d4`, model `llama3.2:1b`, 10 saved incidents, one per scenario.

Retrieval and citations are scored separately. Root-cause ranking still comes from the rules, so neither score says anything about top-1 accuracy.

## Retrieval accuracy

Did the search find the guide a person would pick for the known cause? No model is involved.

| Query | Right guide first | Right guide in top 3 | Right section in top 3 | Mean reciprocal rank |
|---|---|---|---|---|
| Before (v2-rules-rank), as saved | 6/10 (60%) | 6/10 (60%) | 6/10 (60%) | 0.6 |
| After, evidence only (rules' answer hidden) | 6/10 (60%) | 8/10 (80%) | 8/10 (80%) | 0.683 |
| After (v3-rules-rank), as used in combined mode | 7/10 (70%) | 10/10 (100%) | 10/10 (100%) | 0.817 |

### By incident

| Scenario | Expected | Before: first result | After, evidence only: first result | After, with rules: first result | Right guide in top 3 (before / evidence only / with rules) |
|---|---|---|---|---|---|
| pod_crash | pod_terminated | Unexpected pod termination > What it looks like | OOMKilled and memory exhaustion > What it means | OOMKilled and memory exhaustion > What it means | yes / yes / yes |
| container_restart | app_crash | CrashLoopBackOff troubleshooting > Resolution | CrashLoopBackOff troubleshooting > How to investigate | CrashLoopBackOff troubleshooting > Common causes | yes / yes / yes |
| database_failure | db_unavailable | Invalid application configuration > Symptoms | test > Common causes | test > Common causes | no / yes / yes |
| cpu_pressure | cpu_saturation | High CPU and CPU saturation > What it looks like | High CPU and CPU saturation > How to investigate | High CPU and CPU saturation > Resolution | yes / yes / yes |
| memory_pressure | memory_exhaustion | OOMKilled and memory exhaustion > What it means | OOMKilled and memory exhaustion > What it means | OOMKilled and memory exhaustion > What it means | yes / yes / yes |
| network_latency | network_latency | High CPU and CPU saturation > What it looks like | Network latency and packet loss between services > Resolution | Network latency and packet loss between services > Resolution | no / yes / yes |
| packet_loss | packet_loss | HTTP 500 error spikes > How to investigate | HTTP 500 error spikes > Resolution | Network latency and packet loss between services > Resolution | no / no / yes |
| invalid_config | invalid_config | CrashLoopBackOff troubleshooting > Resolution | CrashLoopBackOff troubleshooting > How to investigate | CrashLoopBackOff troubleshooting > How to investigate | no / no / yes |
| http_500 | application_error | HTTP 500 error spikes > How to investigate | HTTP 500 error spikes > Resolution | HTTP 500 error spikes > Resolution | yes / yes / yes |
| readiness_failure | readiness_failure | Readiness and liveness probes > Readiness failures | Readiness and liveness probes > Readiness failures | Readiness and liveness probes > Readiness failures | yes / yes / yes |

## Citation accuracy

What the model did with the retrieved sections. Only the model's own citations count, not evidence the rules attached.

| Version | Analyses | Model answered | Model failed (fell back to rules) | Analyses citing a guide | Guides cited | Valid (retrieved section) | **Right guide for the cause it was cited for** | Right guide for the incident | Right section for the incident | Evidence citations valid | Mean analysis time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| v2 | 10 | 8 | 2 | 0/10 (0%) | 0 | n/a | n/a | n/a | n/a | n/a | 64.73 s |
| v2-rules-rank | 10 | 8 | 2 | 0/10 (0%) | 0 | n/a | n/a | n/a | n/a | n/a | 71.344 s |
| v3-rules-rank | 10 | 10 | 0 | 10/10 (100%) | 30 | 30/30 (100%) | 9/30 (30%) | 25/30 (83%) | 25/30 (83%) | 100.0% | 63.16 s |

Citations by result position, in the newest version: D1: 15, D2: 15, D3: 0. 30 sections were shown to the model across 10 analyses. Citing only the first results would mean the model is following position, not reading for relevance.

### What the model cited

| Scenario | Model | Prompt / output tokens | Time | Top cause | Retrieved | Cited, with the cause it was cited for | Rejected |
|---|---|---|---|---|---|---|---|
| pod_crash | ok | 950 / 161 | 59.9 s | pod_terminated | D1 OOMKilled and memory exhaustion > What it means<br>D2 CrashLoopBackOff troubleshooting > How to investigate<br>D3 Unexpected pod termination > What it looks like | D1 OOMKilled and memory exhaustion > What it means (for pod_terminated)<br>D2 CrashLoopBackOff troubleshooting > How to investigate (for pod_terminated) | none |
| container_restart | ok | 1054 / 307 | 75.6 s | app_crash | D1 CrashLoopBackOff troubleshooting > Common causes<br>D2 CrashLoopBackOff troubleshooting > How to investigate<br>D3 Invalid application configuration > Symptoms | D1 CrashLoopBackOff troubleshooting > Common causes (for app_crash)<br>D2 CrashLoopBackOff troubleshooting > How to investigate (for app_crash)<br>D1 CrashLoopBackOff troubleshooting > Common causes (for dependency_failure)<br>D2 CrashLoopBackOff troubleshooting > How to investigate (for dependency_failure) | none |
| database_failure | ok | 1010 / 169 | 49.1 s | db_unavailable | D1 test > Common causes<br>D2 Database connection failures > How to investigate<br>D3 Database connection failures > Symptoms | D1 test > Common causes (for db_unavailable)<br>D2 Database connection failures > How to investigate (for db_unavailable) | none |
| cpu_pressure | ok | 1020 / 237 | 66.2 s | cpu_saturation | D1 High CPU and CPU saturation > Resolution<br>D2 High CPU and CPU saturation > How to investigate<br>D3 Database connection failures > Symptoms | D1 High CPU and CPU saturation > Resolution (for db_unavailable)<br>D2 High CPU and CPU saturation > How to investigate (for db_unavailable) | none |
| memory_pressure | ok | 1100 / 217 | 60.9 s | memory_exhaustion | D1 OOMKilled and memory exhaustion > What it means<br>D2 OOMKilled and memory exhaustion > How to investigate<br>D3 CrashLoopBackOff troubleshooting > How to investigate | D1 OOMKilled and memory exhaustion > What it means (for memory_exhaustion)<br>D2 OOMKilled and memory exhaustion > How to investigate (for memory_exhaustion)<br>D1 OOMKilled and memory exhaustion > What it means (for network_latency)<br>D2 OOMKilled and memory exhaustion > How to investigate (for network_latency) | none |
| network_latency | ok | 1026 / 262 | 59.1 s | network_latency | D1 Network latency and packet loss between services > Resolution<br>D2 Network latency and packet loss between services > How to investigate<br>D3 High CPU and CPU saturation > How to investigate | D1 Network latency and packet loss between services > Resolution (for network_latency)<br>D2 Network latency and packet loss between services > How to investigate (for network_latency)<br>D1 Network latency and packet loss between services > Resolution (for cpu_saturation)<br>D2 Network latency and packet loss between services > How to investigate (for cpu_saturation) | none |
| packet_loss | ok | 1059 / 334 | 68.2 s | packet_loss | D1 Network latency and packet loss between services > Resolution<br>D2 Network latency and packet loss between services > How to investigate<br>D3 HTTP 500 error spikes > How to investigate | D1 Network latency and packet loss between services > Resolution (for packet_loss)<br>D2 Network latency and packet loss between services > How to investigate (for packet_loss)<br>D1 Network latency and packet loss between services > Resolution (for memory_exhaustion)<br>D2 Network latency and packet loss between services > How to investigate (for memory_exhaustion) | none |
| invalid_config | ok | 1034 / 210 | 54.1 s | invalid_config | D1 CrashLoopBackOff troubleshooting > How to investigate<br>D2 CrashLoopBackOff troubleshooting > Common causes<br>D3 Invalid application configuration > Resolution | D1 CrashLoopBackOff troubleshooting > How to investigate (for invalid_config)<br>D2 CrashLoopBackOff troubleshooting > Common causes (for invalid_config) | none |
| http_500 | ok | 1035 / 534 | 88.9 s | application_error | D1 HTTP 500 error spikes > Resolution<br>D2 HTTP 500 error spikes > How to investigate<br>D3 test > Symptoms | D1 HTTP 500 error spikes > Resolution (for memory_exhaustion)<br>D2 HTTP 500 error spikes > How to investigate (for memory_exhaustion) | none |
| readiness_failure | ok | 835 / 224 | 49.4 s | readiness_failure | D1 Readiness and liveness probes > Readiness failures<br>D2 Readiness and liveness probes > How to investigate<br>D3 Database connection failures > Resolution | D1 Readiness and liveness probes > Readiness failures (for dependency_failure)<br>D2 Readiness and liveness probes > How to investigate (for dependency_failure)<br>D1 Readiness and liveness probes > Readiness failures (for memory_exhaustion)<br>D2 Readiness and liveness probes > How to investigate (for memory_exhaustion) | none |

## How to read this

- Ten incidents, one per scenario, from one laptop. Treat these as counts, not general accuracy figures.
- The retrieval changes were adjusted while looking at these same 10 incidents, so the "after" retrieval figures are optimistic for unseen failures.
- "After, with rules" puts the rule engine's answer in the query, and the rules are correct on all 10 of these incidents. Where the rules are wrong, retrieval would follow them. "Evidence only" is the fairer measure of the search itself.
- In the new version the output schema limits IDs to those shown to the model, so "valid" is close to guaranteed by construction and says little.
- "Right guide for the cause it was cited for" is the meaningful citation score. "Right guide for the incident" counts a guide as right even if the model used it to support an unrelated cause, and it rises whenever retrieval improves, whatever the model does.
- The section targets accept several sections where a guide's sections all help, so the section columns are a lenient test and may match the guide columns.
- The right guide for each cause is a fixed hand-written mapping (`RELEVANT_DOCUMENTS` in `backend/app/services/evaluation.py`), written by the same author as the guides.
- Older results did not record how many evidence citations the model made, so their evidence validity shows n/a.
