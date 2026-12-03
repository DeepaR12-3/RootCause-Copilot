# Local LLM benchmark

Measured on a ThinkPad T470 (i5-7300U, 2 cores, 8 GB RAM, CPU only) with the backend and sample services stopped.
Each row is one request on real saved evidence, using the model-only prompt: no rule candidates, no documents.
These are small samples, so they show speed and memory reliably but accuracy only roughly.

| Model | Scenario | Total | Load | Prompt | Generate | Tokens in/out | Tokens/s | Peak RAM | Lowest free | Accepted/returned | Citations removed | Top-1 | Predicted |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| llama3.2:1b | database_failure | 58.9 s | 10.45 s | 21.35 s | 26.24 s | 711/203 | 7.7 | 1.54 GB | 0.65 GB | 2/2 | 0 | wrong | pod_terminated, app_crash |
| llama3.2:1b | memory_pressure | 59.6 s | 6.14 s | 22.76 s | 29.69 s | 743/221 | 7.4 | 1.54 GB | 0.96 GB | 2/2 | 0 | wrong | pod_terminated, memory_exhaustion |
| llama3.2:1b | network_latency | 52.6 s | 4.47 s | 19.2 s | 27.99 s | 687/217 | 7.8 | 1.54 GB | 1.51 GB | 2/2 | 0 | wrong | app_crash, memory_exhaustion |
| llama3.2:1b | invalid_config | 55.2 s | 2.88 s | 19.32 s | 32.45 s | 692/245 | 7.6 | 1.54 GB | 1.49 GB | 1/2 | 0 | correct | invalid_config |
| llama3.2:1b | http_500 | 51.4 s | 2.86 s | 19.15 s | 28.85 s | 699/221 | 7.7 | 1.55 GB | 1.42 GB | 2/2 | 0 | wrong | app_crash, db_unavailable |
| qwen2.5:1.5b | database_failure | 35.7 s | 5.97 s | 15.93 s | 13.1 s | 735/118 | 9.0 | 1.2 GB | 1.82 GB | 1/1 | 0 | correct | db_unavailable |
| qwen2.5:1.5b | memory_pressure | 71.0 s | - | - | - | - | - | 1.2 GB | 1.79 GB | - | - | **failed** | Model output cut off at the output token limit: {
  "hypotheses": [
    {
      "evidence" |
| qwen2.5:1.5b | network_latency | 33.3 s | 3.38 s | 15.31 s | 14.06 s | 706/129 | 9.2 | 1.2 GB | 1.77 GB | 1/1 | 0 | wrong | pod_terminated |
| qwen2.5:1.5b | invalid_config | 58.3 s | 2.97 s | 15.36 s | 39.42 s | 707/358 | 9.1 | 1.2 GB | 1.93 GB | 0/1 | 14 | wrong | none |
| qwen2.5:1.5b | http_500 | 66.8 s | 3.32 s | 15.48 s | 47.31 s | 725/424 | 9.0 | 1.2 GB | 1.86 GB | 0/1 | 12 | wrong | none |
