# Local LLM benchmark

Measured on a ThinkPad T470 (i5-7300U, 2 cores, 8 GB RAM, CPU only) with the backend and sample services stopped.
Each row is one request on real saved evidence, using the model-only prompt: no rule candidates, no documents.
These are small samples, so they show speed and memory reliably but accuracy only roughly.

| Model | Scenario | Total | Load | Prompt | Generate | Tokens in/out | Tokens/s | Peak RAM | Lowest free | Accepted/returned | Citations removed | Top-1 | Predicted |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| llama3.2:1b | database_failure | 70.6 s | 6.14 s | 23.57 s | 39.87 s | 817/273 | 6.8 | 1.56 GB | 0.62 GB | 0/3 | 3 | wrong | none |
| llama3.2:1b | memory_pressure | 74.8 s | 6.72 s | 29.04 s | 38.01 s | 895/254 | 6.7 | 1.55 GB | 0.57 GB | 3/3 | 0 | wrong | pod_terminated, app_crash, memory_exhaustion |
| llama3.2:1b | network_latency | 84.9 s | - | - | - | - | - | 1.55 GB | 0.41 GB | - | - | **failed** | Model did not return valid JSON: {
  "undetermined": true,
  "hypotheses": [
    {
      " |
| qwen2.5:1.5b | database_failure | 76.6 s | - | - | - | - | - | 1.23 GB | 0.56 GB | - | - | **failed** | Model did not return valid JSON: {
  "undetermined": false,
  "hypotheses": [
    {
       |
| qwen2.5:1.5b | memory_pressure | 78.6 s | - | - | - | - | - | 1.2 GB | 0.6 GB | - | - | **failed** | Model did not return valid JSON: {
  "undetermined": false,
  "hypotheses": [
    {
       |
| qwen2.5:1.5b | network_latency | 82.2 s | - | - | - | - | - | 1.19 GB | 0.59 GB | - | - | **failed** | Model did not return valid JSON: {
  "undetermined": false,
  "hypotheses": [
    {
       |
