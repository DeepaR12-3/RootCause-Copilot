# Build progress

Last updated: 2026-11-01. Each item is listed only at the level it has actually reached.

| Level | Meaning |
|---|---|
| **Tested live** | Ran for real on this laptop, against the real local services |
| **Automated tests** | Passes tests that use fakes for the cluster, Prometheus or the LLM |
| **Written, not run** | The code or file exists but has never been executed for real |
| **Not started** | Nothing exists yet |

## Status by phase

| Phase | Status | Notes |
|---|---|---|
| 1. Architecture | Done | `docs/phase-1-architecture.md`. See "Changes from Phase 1" below |
| 2. Environment and storage | Done, except Docker migration | Project-local venv, caches, models and databases on D:. Docker's data is still on C: and needs your approval to move |
| 3. Backend foundation | Tested live | FastAPI, config, JSON logs, health checks, migrations, JWT, roles |
| 4. Sample applications | Tested live | Storefront, inventory, payment, traffic generator and a separate database |
| 5. Containers and Kubernetes | **Written, not run** | Manifests pass schema validation only. No image has been built, and the `rootcause` profile doesn't exist |
| 6. Monitoring | Prometheus tested live; **Grafana written, not run** | Prometheus runs natively. The Grafana dashboard JSON has never been loaded |
| 7. Logs and traces | Tested live on the local runtime | Logs through the supervisor, real OpenTelemetry spans to a file. **Kubernetes log API and Jaeger: written, not run** |
| 8. Incident detection | Tested live on the local runtime | See results below. Has a known false-alarm problem |
| 9. Diagnosis engine | Tested live on the local runtime | Rules only |
| 10. RAG | Tested live | 12 documents, 42 vectors, real MiniLM on ONNX Runtime with FAISS. Used in the pipeline only by combined mode, which hasn't run live |
| 11. Local LLM | **Downloaded and server started; no inference run yet** | Pipeline code passes automated tests with a fake model. **No real model has answered a single prompt** |
| 12. Frontend | Automated tests and build pass | **Never opened in a browser.** Screenshots and visual checks are outstanding |
| 13. Remediation | Automated tests | The approval flow is tested with a fake runtime. **Never run against a real service** |
| 14. Fault injection | Tested live on the local runtime | One pass of each scenario. LLM and combined modes not yet evaluated |
| 15. Testing and security | Partly done | See "Test status" |
| 16. CI/CD | **Written, not run** | The workflow file exists, but there is no GitHub repository or Git history to run it |
| 17. Documentation | Partly done | `TROUBLESHOOTING.md` and this file exist. README, API docs, interview material and the rest are not written |

## Fault experiment results

Source: `reports/evaluations/experiment-audit.json`, `results.json` and `EVALUATION_REPORT.md`, generated from stored rows. Saved logs are in `reports/evaluations/logs-2026-11-01/`.

**Runtime: `local`.** Real processes with real failures, under a supervisor that imitates Kubernetes. **This is not a Kubernetes result.** Latency and packet loss are injected inside the application's HTTP client, not on the network.

**Batch `05dca1f7`** ran from 13:03 to 13:35 IST, with one pass of each scenario. **Rules mode only.**

| Scenario | Result | Detection delay | Expected cause | Rules top-1 | Support |
|---|---|---|---|---|---|
| `pod_crash` | Detected | 12.5 s | `pod_terminated` | Correct | moderate |
| `container_restart` | Detected | 5.5 s | `app_crash` | Correct | strong |
| `database_failure` | Detected | 4.2 s | `db_unavailable` | Correct | strong |
| `cpu_pressure` | Detected | 18.3 s | `cpu_saturation` | Correct | moderate |
| `memory_pressure` | Detected | 19.3 s | `memory_exhaustion` | Correct | moderate |
| `network_latency` | Detected | 14.2 s | `network_latency` | Correct | moderate |
| `packet_loss` | Detected | 20.8 s | `packet_loss` | Correct | strong |
| `invalid_config` | Detected | 3.4 s | `invalid_config` | Correct | strong |
| `http_500` | Detected | 19.9 s | `application_error` | Correct | strong |
| `readiness_failure` | Detected | 5.5 s | `readiness_failure` | Correct | strong |
| `control` (no fault) | Clean | not applicable | none | not applicable | not applicable |

An earlier one-off `http_500` run (batch `b2667568`) was also detected, in 32.1 s, with the correct top cause. `EVALUATION_REPORT.md` covers all stored runs, so its totals are 11 faults and a mean delay of 14.2 s, not the 10 and 12.4 s of this batch.

### Limits on these results

- **One pass per scenario.** 10 out of 10 is a count from a first run, not an accuracy rate.
- **Same author.** The rules and the faults were written together, and the rules were written knowing what each fault produces, so this shows the rules recognise these faults. It says little about unseen failures.
- **Evidence relevance (94.5%)** uses patterns written for each fault, so it's a weak measure.
- **The control is one 150-second run.** It can't support a false-alarm rate, and the two false alarms below happened outside any control window.
- **LLM-only and combined modes have 0 runs**, so the rules vs LLM vs combined comparison doesn't exist yet.

## Problems found

### 1. False alarms under laptop load, misdiagnosed
Two incidents were opened with no fault injected:

| Detected (IST) | Incident | Rules diagnosis |
|---|---|---|
| 12:53:48 | High latency on inventory, storefront and payment (p95 about 0.9–1.0 s) | `network_latency` |
| 13:02:02 | High latency on storefront (p95 0.71 s) | `network_latency` |

The first overlaps the frontend install, type-check and test work done at that time (vitest started at 12:54:46). The second came shortly after test runs. So laptop load is the likely cause, but that hasn't been proven.

The diagnosis is the bigger problem: no network fault existed, yet `network_latency` was the top cause both times. The rule treats slow upstream calls as a network problem without considering that the whole machine may be slow. Slow responses on every service at once should have pointed away from the network.

### 2. Weak ranking signals
- `memory_pressure`: the correct top cause has **moderate** support, while the wrong second cause, `packet_loss`, has **strong**. Rank and support level disagree here.
- `container_restart` and `invalid_config`: `network_latency` and `packet_loss` appear as lower-ranked candidates, though they are really knock-on effects of a crashing service.

### 3. Status client crash
`run_evaluation.py` stopped with `Server disconnected` during the batch, and the batch itself was unaffected. A likely cause is that the client polled every 5 s while the web server closes idle connections after 5 s, so a request could land on a closing connection. That is not confirmed. The script hasn't been fixed; `watch_experiments.py` opens a new connection per poll and retries.

### 4. Lost logs
The backend log is overwritten at each restart, so logs from before 13:02 aren't available, including those of the first false alarm. Service logs keep only the current and previous container. Database records for those runs are intact.

## Models

Both downloads are complete. Every layer's SHA-256 was recomputed and matches the manifest.

| Model | Size | Layers checked | Problems | Run yet? |
|---|---|---|---|---|
| `llama3.2:1b` | 1.3 GB | 6 | 0 | No |
| `qwen2.5:1.5b` | 986 MB | 6 | 0 | No |

Total 2.15 GB in `.local/ollama-models` on D:. This confirms the files are intact, not that the models run well on this laptop.

## Test status

| Suite | Last result | Caveat |
|---|---|---|
| Backend pytest | 150 passed, 1 skipped; the skipped test later passed once the model was downloaded | **The full suite hasn't been rerun since later code changes.** After them, only the manifest and runtime tests ran (35 passed). `test_manifests.py` is new and is included in those 35 |
| Frontend vitest | 10 passed | Uses a mocked API |
| Frontend build | Passes | Not opened in a browser |
| Ruff | Clean | |
| kubeconform | 35 resources valid | Schema only; nothing deployed |
| Experiment end-to-end | See above | Local runtime, rules only |

Never run: Docker image builds, the Compose file, `k8s-deploy.ps1`, `mode.ps1`, the GitHub Actions workflow, and Kubernetes gateway or control code against a real cluster (fakes only). Remediation on a real service, and the dashboard in a browser, are also untested.

## Changes from Phase 1

| Phase 1 plan | What was built | Why |
|---|---|---|
| Reuse the existing Windows PostgreSQL | Two project-owned PostgreSQL 17 instances on D: (ports 5433 and 5434), using your installed binaries | No password available for your service, its data is on C:, and your service stays untouched |
| Five sample services | Three plus a database | Your later brief asked for lightweight services such as these |
| Kubernetes from the start | A local runtime added, with Kubernetes code written alongside it | Docker is paused and its data is on C: |
| Server-Sent Events | Polling every few seconds | Simpler, and native EventSource can't send the login token |
| Node.js LTS | Using your existing Node 25.2 | It works for now. CI uses Node 22 |
| Ollama installer | Portable copy in `.local/tools` | No installer or system changes needed |

## Decisions waiting for you

1. **Docker data migration** (needs your approval). See the staged plan from Phase 2. Kubernetes testing is blocked until this is decided.
2. **Git repository.** Git isn't initialised, so nothing is committed and CI can't run. Your global Git identity is `Deepashree R Naik`, which doesn't match this account's email, so check that it's the identity you want on these commits.

## Next steps

1. Run the LLM benchmark on real evidence (`scripts/benchmark_llm.py`). Close VS Code and browser tabs first for clean numbers.
2. Fix the false-alarm and misdiagnosis problem, then re-measure.
3. Run LLM and combined modes over the saved evidence.
4. Repeat the faults with more passes and longer control runs.
5. Open the dashboard in a browser and fix what that reveals.
6. Migrate Docker, then deploy to the `rootcause` profile and repeat the experiments on Kubernetes.
