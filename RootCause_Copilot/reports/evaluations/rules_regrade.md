# Rules v1 compared with rules v2, on the same saved evidence

Evidence from before the fix has no host metrics, so v2 can't see host pressure in these rows.

| Time (UTC) | Scenario | Expected | Before | After |
|---|---|---|---|---|
| 12:45:37 | http_500 | application_error | application_error (strong), dependency_failure (strong) | application_error (strong), dependency_failure (strong) |
| 12:53:48 | NO FAULT (false alarm) | - | network_latency (weak) | undetermined |
| 13:02:02 | NO FAULT (false alarm) | - | network_latency (weak) | undetermined |
| 13:03:50 | pod_crash | pod_terminated | pod_terminated (moderate) | pod_terminated (strong) |
| 13:06:38 | container_restart | app_crash | app_crash (strong), network_latency (weak), packet_loss (moderate) | app_crash (strong) |
| 13:09:26 | database_failure | db_unavailable | db_unavailable (strong), app_crash (moderate), packet_loss (moderate), network_latency (weak) | db_unavailable (strong) |
| 13:12:41 | cpu_pressure | cpu_saturation | cpu_saturation (moderate), network_latency (weak) | cpu_saturation (moderate) |
| 13:15:45 | memory_pressure | memory_exhaustion | memory_exhaustion (moderate), packet_loss (strong) | memory_exhaustion (strong) |
| 13:18:48 | network_latency | network_latency | network_latency (moderate) | network_latency (moderate) |
| 13:21:50 | packet_loss | packet_loss | packet_loss (strong), network_latency (weak) | packet_loss (strong), network_latency (weak) |
| 13:24:38 | invalid_config | invalid_config | invalid_config (strong), network_latency (weak), app_crash (moderate), packet_loss (moderate) | invalid_config (strong), app_crash (moderate) |
| 13:27:40 | http_500 | application_error | application_error (strong), app_crash (moderate), dependency_failure (strong) | application_error (strong), dependency_failure (strong) |
| 13:30:28 | readiness_failure | readiness_failure | readiness_failure (strong) | readiness_failure (strong) |
