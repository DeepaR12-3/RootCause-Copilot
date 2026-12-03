# Build progress

Last updated: 2026-11-02. Each item is listed only at the level it has actually reached.

| Level | Meaning |
|---|---|
| **Tested live** | Ran for real on this laptop, against the real local services |
| **Automated tests** | Passes tests that use fakes for the cluster, Prometheus or the LLM |
| **Written, not run** | The code or file exists but has never been executed for real |
| **Not started** | Nothing exists yet |

## Final status

**Ready for demonstration on the local runtime.** Scope is frozen: no new features. The demonstration steps are in `docs/DEMO_CHECKLIST.md`.

### Completed
- Backend, sample services, detection, rules diagnosis, retrieval, local LLM explanation, fault lab, evaluation and dashboard, all run live on the local runtime.
- Full demonstration rehearsed through the dashboard: the last run passed all 10 steps, covering injection, detection, diagnosis, approved read-only remediation, AI analysis and recovery.
- Database alarm level set to 0.1 errors/s, with your approval.
- The 3 browser test incidents removed, with your approval. Backup: `.local/backups/platform-before-finalization.dump`. Record: `reports/finalization/test-data-removal.json`.

### Remaining
Nothing is required for the demonstration, apart from running through the checklist once yourself in a visible browser.

Not written, from the original brief, and left out of this phase by the scope freeze: README, API documentation, install guide, 2-minute and 5-minute explanations, 50 viva questions and answers, and resume text. FastAPI's generated docs are at `/docs`.

Waiting for you: the Git author email (nothing is under version control yet), the Docker migration, and whether to remove `qwen2.5:1.5b` (about 1 GB on D:).

### Untested
- **Kubernetes and Docker:** image builds, Compose, `k8s-deploy.ps1`, and the Kubernetes code on a real cluster. Manifests pass schema validation only.
- **CI and Grafana:** GitHub Actions has never run, and the Grafana dashboard has never been loaded.
- **Remediation that changes something:** restart and scale have only been tested with a fake runtime. Only the read-only database check has run on a real service.
- **Dashboard:** a visible browser window, browsers other than Chrome, screen readers, and uploading a document, saving thresholds or deleting from the browser.
- **Rules on unseen failures:** every scored fault is one that shaped the rules.

## Status by phase

| Phase | Status | Notes |
|---|---|---|
| 1. Architecture | Done | `docs/phase-1-architecture.md`. See "Changes from Phase 1" below |
| 2. Environment and storage | Done, except Docker migration | Project venv, caches, models and databases are on D:. Docker's data is still on C:. Migration is postponed by your decision |
| 3. Backend foundation | Tested live | FastAPI, config, JSON logs, health checks, migrations, JWT, roles |
| 4. Sample applications | Tested live | Storefront, inventory, payment, traffic generator and a separate database |
| 5. Containers and Kubernetes | **Written, not run on a cluster** | Kubernetes code now tested against the real client library with a fake API server. Manifests pass schema validation only. No image built, and no `rootcause` profile exists. See "Kubernetes integration" |
| 6. Monitoring | Prometheus tested live; **Grafana written, not run** | Prometheus runs natively. The Grafana dashboard has never been loaded |
| 7. Logs and traces | Tested live on the local runtime | **Kubernetes log API and Jaeger: written, not run** |
| 8. Incident detection | Tested live on the local runtime | False-alarm fix is unit-tested but not proven live. See below |
| 9. Diagnosis engine | Tested live on the local runtime | Rules v2 |
| 10. RAG | Intermediate milestone approved 2026-11-02 | The dashboard shows a "Related Guide Section" chosen by similarity, checked in headless Chrome on 10 saved analyses. Model citations are still validated and stored but not shown, because **the model cites by position, not by reading the sections**. See "RAG results" |
| 11. Local LLM | Tested live | Two models benchmarked and evaluated. Weak at finding causes on their own |
| 12. Frontend | Tested live in headless Chrome, on the local runtime | 93 of 93 checks; see `reports/dashboard-verification/VERIFICATION.md`. The rehearsal also clicked the fault lab, approval, execution and AI analysis |
| 13. Remediation | Read-only check tested live; the rest automated tests | Dry run, approval and execution ran live for `inspect_db_connectivity`. **Restart and scale have never run on a real service** |
| 14. Fault injection | Tested live on the local runtime | One pass per scenario, three modes compared |
| 15. Testing and security | Partly done | See "Test status" |
| 16. CI/CD | **Written, not run** | No Git repository yet, by your decision until you provide the author email |
| 17. Documentation | Partly done | README, API docs and interview material are not written |

## Results

Full tables are in `reports/evaluations/EVALUATION_REPORT.md`.

**Everything below ran on the local runtime, not Kubernetes.** Samples are small: one incident per scenario. The rules and faults have the same author, and the rules were adjusted after seeing these failures.

### Diagnosis, on the same saved evidence (batch `cc1e01d4`, 10 incidents)

| Mode | Top-1 | Top-3 | Mean time | Notes |
|---|---|---|---|---|
| Rules v2 | 10/10 | 10/10 | 0.02 s | Optimistic; see above |
| LLM only, `llama3.2:1b` | 3/10 | 5/10 | 54 s | |
| LLM only, `qwen2.5:1.5b` | 1/10 | 1/10 | 43 s | 7 had no valid answer; 92 citations rejected: 79 not IDs, 13 real evidence IDs in the wrong field |
| Combined, model chooses the order, `llama3.2:1b` (old design) | 7/10 | 10/10 | 65 s | 2 model failures fell back to rules |
| Combined, rules rank, `llama3.2:1b` | 10/10 | 10/10 | 71 s | 2 model failures fell back to rules |
| Combined, rules rank, `qwen2.5:1.5b` | 10/10 | 10/10 | 58 s | Model contributed to 1 top cause |

**Reading this honestly:**
- On top-1, combined with rules ranking is equal to rules by construction, so its 10/10 isn't evidence that the model helps.
- Rules-only is far faster and, on these faults, at least as accurate.
- What the model does add is a plain-language explanation, on 6 of 10 top causes with `llama3.2:1b`. Those explanations aren't reliably correct: one blamed high CPU for a connection reset without support.
- LLM-only `llama3.2:1b` rows were saved before model-only claims were capped at "weak", so their stored ratings are too high. The design fix applies to everything run since.

### RAG results (batch `cc1e01d4`, 10 incidents, `llama3.2:1b`)

Details are in `reports/evaluations/rag_evaluation.md`. Retrieval and citations are scored separately.

| Measure | Before (`v2-rules-rank`) | After (`v3-rules-rank`) |
|---|---|---|
| Retrieval: right guide first | 6/10 | 7/10 (6/10 with the rules' answer hidden) |
| Retrieval: right guide in top 3 | 6/10 | 10/10 (8/10 with the rules' answer hidden) |
| Citations: analyses citing a guide | 0/10 | 10/10 |
| Citations: valid, meaning a section really retrieved | no citations | 30/30, largely guaranteed by the output schema |
| Citations: right guide for the cause it was cited for | no citations | **9/30** |
| Model answers cut off (fell back to rules) | 2/10 | 0/10 |
| Mean analysis time | 71 s | 63 s |

**Reading this honestly:**
- The model cited result positions D1 and D2 15 times each and D3 never, so it is following position, not judging relevance. On `pod_crash` and `invalid_config` the right guide was D3, and it wasn't cited.
- Top-1 is 10/10 in both versions because the rules decide it. These changes do not affect it.
- The retrieval changes were adjusted on these same 10 incidents, and the top-3 gain from 8/10 to 10/10 relies on the rules' answer, which is correct on all 10.
- Keyword reranking was tried and removed: it made no measured improvement.

**Citation attempt (`v4-rules-rank`):** the model now reviews only the rules' top cause, and each citation must fit that cause. Results are in `reports/evaluations/citation_experiment.md`, and the `v4` rows exist only in a deleted database copy, not in the demonstration data.

| Measure | Tuning batch `cc1e01d4` | Held back `05dca1f7` |
|---|---|---|
| Citation relevance, `v3` | 9/30 (30%) | 13/26 (50%) |
| Citation relevance, `v4` | 13/18 (72%) | 14/17 (82%) |
| Right guide cited where retrieved, `v4` | 7/10 | 8/9 |
| Relevance with the sections reversed | not run | 10/18 (56%) |
| No model, best section by similarity | 9/10 (90%) | 9/10 (90%) |
| Model failures, `v4` | 1/10 | 1/10 |

The model still cites D1 and D2 almost every time, so its relevance mostly reflects retrieval order. Choosing by similarity alone, with no model, scored higher, so with your approval the dashboard now shows a "Related Guide Section" chosen that way and no longer shows the model's document citations. The citations are still validated and stored.

**Milestone: Related Guide Section, approved 2026-11-02 as an intermediate step.** No further RAG changes are planned for now. Its limitations:
- It can show the wrong guide: 9 of 10 saved incidents in the browser check, with `pod_crash` showing a CrashLoopBackOff section. The figures come from the same 10 scenarios and hand-written labels, so expect lower on new kinds of failure.
- It follows the rules' top cause, so if the rules are wrong, the guide will be too.
- It is further reading, not evidence: the model did not choose it and it doesn't confirm the root cause.
- 3 saved hypotheses in these analyses name IDs such as "D1" in their explanation text, which no longer point to anything on the page. New analyses could do the same.
- "Documents retrieved" still shows similarity to the search query, so its top entry can differ from the Related Guide Section. The upload titled `test` remains in the knowledge base and can appear there.
- Opening a combined analysis takes about 1 s longer, and loads the embedding model if it isn't already loaded.
- Not re-tested with this change: the full demonstration rehearsal, and a brand-new analysis through the live dashboard.
- `pg.ps1 start` returned exit code 1 once during this work although the database answered normally. The cause is unconfirmed.

### Detection

| | Before the fixes (`05dca1f7`) | After the fixes (`cc1e01d4`) |
|---|---|---|
| Faults detected | 10/10 | 10/10 |
| Mean delay | 12.4 s | 16.0 s |
| Median delay | 13.3 s | 18.9 s |

Slower detection is the measured cost of requiring soft signals to persist. For example, `cpu_pressure` went from 18.3 s to 35.5 s and `network_latency` from 14.2 s to 28.5 s. Single runs vary a lot with poll timing: `pod_crash` was 12.5 s and then 0.4 s, which is luck.

### Models

Recommendation: **`llama3.2:1b`**, for explanations in combined mode only. Don't rely on either model to choose the root cause. Details are in the evaluation report and `llm_benchmark.md`.

## Kubernetes integration

Phase 2 of the audit, completed 2026-11-02 and awaiting approval. **Nothing has run on a real cluster.** Docker and Minikube were not started, and no profile was created.

The earlier tests used hand-made fake objects, which hid the worst defect below. `backend/tests/test_kubernetes_client.py` now runs the code on the real client library (31.0.0), faking only HTTP. Its fake API server loads the real Deployments from `shop.yaml`, enforces the real permissions from `rbac.yaml`, requires a timeout on every call and applies patches to a stored Deployment. To check the tests themselves, each of 15 deliberate breaks to these fixes was run against the file, and all 15 were caught.

| Defect | Effect before | Fix |
|---|---|---|
| `set_fault` passed an argument the client rejects | 6 of 10 fault scenarios could not inject | Sends the request through the client's `call_api` |
| Writes had no timeout and raised raw errors | A failed clear left the fault in place and the run unfinished | One wrapper with a 10 s limit and one known failure type |
| Clearing used a Service, which needs a ready pod | A readiness fault could block its own removal | On a 503 only, restarts that service. Limited in code to `storefront`, `inventory` and `payment`, and refused before any request for anything else |
| A container that had just exited was ignored | A crash could look like a readiness failure | Reads the current exit first. Pods being deleted report `Terminating` |
| A Deployment at 0 replicas reported nothing | Detection's `ScaledToZero` check never fired | The gateway reports it. Detection rules are unchanged |
| A missing kubeconfig raised a raw error, and the read-only gateway fell back to the user's own kubeconfig | Unclear failure, and possibly admin rights | Clear failure, and an explicit `KUBECONFIG_PATH` is required in Kubernetes mode |
| A node with no status crashed the listing | Cluster overview returned a 500 | Handled |
| ReplicaSet events kept their hash, and logs read only the first pod | Wrong service names, and missed logs | Names mapped, and logs read from every pod |
| A log with a single JSON line was rewritten as a Python dict (found during this work) | That line could not be parsed as a log entry | Logs are read as raw text |

Not changed, confirmed by hash: `rbac.yaml`, `shop.yaml`, `observability.yaml`, detection, rules, remediation, the local runtime and the supervisor. The main database's row counts and core-table checksums are also unchanged.

### Remaining Kubernetes issues, for later phases

1. **Nothing has run on a cluster.** The fake API server reflects my reading of Kubernetes. In particular, the 503 from a Service with no ready pods and the percent-encoded `service:port` proxy path against the `resourceNames` rule still need checking on a real one.
2. **`pod_crash` may be detected for the wrong reason.** Deleting a pod creates a new one with 0 restarts, so no restart signal fires. It would probably appear through a brief readiness failure. A proper fix means changing detection rules.
3. **"Restart deployment" can't revive a database scaled to 0.** It reports success while nothing changes, and the remediator is deliberately not allowed to scale the database. A fix means changing remediation logic.
4. **No script creates the three identity kubeconfigs.** `k8s-deploy.ps1` doesn't produce them, and Kubernetes mode now needs them. Its `up` action has never been run. The script now targets a separate Hyper-V profile, with `MINIKUBE_HOME` at `D:\RootCauseK8s\minikube` and the kubeconfig at `.local\kube\config`, and refuses other profiles and paths. Only its read-only `check` action has run. No cluster exists yet.
5. **Backend start in Kubernetes mode stops if `KUBECONFIG_PATH` is unset and detection is on.** This is deliberate, with a clear message, but it has not been run end to end.
6. **Faults reach one pod only.** With more than one replica, the Service proxy picks a single pod, and `kill` deletes all of them. The scenarios assume one replica.
7. **Untested on Kubernetes:** Prometheus relabelling, the Jaeger source, Grafana, image builds, Compose and memory limits on a 2.2 GB profile.
8. **Version gap.** The client is 31.0.0, CI validates manifests against 1.31, and the deploy script names Kubernetes 1.35.1.
9. **`control_host_load` is local only.** On Kubernetes it records a failed run, by design.
10. **Docker's data is still on C:.** The Hyper-V profile doesn't use Docker, so this no longer blocks Kubernetes testing, and Docker's storage stays as it is.

## What was fixed

| Problem | Fix | How it was checked | Confidence |
|---|---|---|---|
| False alarms under load | Soft signals must persist for 2 polls; latency is held while host CPU or memory is under pressure; services report host metrics | 23 regression tests; **not reproduced live** | Partial |
| Misdiagnosis as `network_latency` | Slow or unhealthy upstreams and a busy host now count against it; new `host_resource_pressure` cause; weak candidates dropped | Both real false alarms changed to `undetermined` on re-scoring | Good on those 2 cases |
| Misleading ratings | Direct proof rates strong; model citations can't raise a rating; model-only claims are weak; stale exits ignored | Rank and rating now agree on every post-fix rules result; `memory_pressure` went from moderate to strong | Good |
| Stale evidence reaching rules and the model | 2-minute window on exits; rebuilt prompt text | Regression tests, re-scoring | Good |
| Model reorder made combined worse | Rules now rank; the model explains | 7/10 became 10/10, but only because rules decide top-1 | By design |
| Answers cut off mid-JSON | Output limit raised from 350 to 600; combined mode's schema now limits how many IDs can be listed | 0 of 10 cut off in `v3-rules-rank`, but `v4-rules-rank` was cut off once in 20, on `cpu_pressure` in its explanation text | Not fully fixed. Falls back to rules. Model-only mode keeps its earlier schema |
| Status client crash | No connection reuse; GET requests retry; POST never retries | 3 tests with simulated drops | Good; likely cause was not confirmed |
| Lost logs | Backend logs are archived on restart | Seen working in `.local/logs/archive` | Good |
| One failed database connection opened a critical incident | The signal now needs at least 0.1 errors/s. Measured: 0.02 for the false alarms, 0.18 and 0.22 for real failures | 7 new regression cases; database failure still critical in 3 live rehearsals; no critical alarm without a fault since the change | Good on a small sample: 4 incidents set the level, and the original alarm has not recurred to test it |
| Evaluation page gave a 500 on first opening after a new analysis | Two requests saved the same score at once; the loser now skips it | Test forces the collision and fails without the fix; final rehearsal had no errors | Good |

## Failed and limited results, preserved

All are kept in `reports/evaluations/snapshots/` and `.local/logs/archive/`.

- **Prompt v1 benchmark:** 4 of 6 runs returned invalid JSON, a fifth had every hypothesis rejected, and none ranked the right cause first. The log shows the 350-token limit I set cutting output off.
- **First `llama3.2:1b` benchmark:** its memory figure of 0.03 GB was wrong because the script missed `llama-server.exe`. Those numbers aren't used.
- **Stopped benchmark:** I stopped one `qwen2.5:1.5b` benchmark on purpose to fix that memory bug; it produced no saved results.
- **Prompt v2 benchmark:** `qwen2.5:1.5b` failed 1 of 5 runs at the token limit.
- **Combined mode, old design:** 7/10, kept as `llama3.2:1b v2`.
- **Model failures in combined mode:** 2 of 10 for `llama3.2:1b` in both designs, and 1 of 10 for `qwen2.5:1.5b`.
- **Demonstration rehearsals:** the first two did not pass. Run 1 started with a warning incident open, and my script stopped when one API request failed. Run 2 found the Evaluation 500. Both are kept in `reports/finalization/`. All 3 rehearsals were real database faults, so they count in the dashboard's totals: 24 of 24 faults detected, and `llama3.2:1b` combined rows up from 10 to 13. The batch tables above are unchanged.

## Still unresolved

1. **False-alarm fix not proven live.** In all 6 control windows, including 3 with host CPU at 92–93% and 1 with the real test suites and build, latency peaked at 0.489 s and never crossed the 0.5 s alarm level. The old code wouldn't have alarmed either. The cause of the original alarms remains unconfirmed.
2. **A fixed threshold just below normal load peaks.** 0.489 s under load is close to 0.5 s, so real false alarms can still occur.
3. **The model doesn't judge document citations.** Relevance improved to 82% on held-back incidents, but it falls to 56% when the same sections are reversed, because the model cites by position. The upload titled `test` is still in the knowledge base and is retrieved and cited; `citation_experiment.md` measures its effect.
4. **Rules v2 hasn't been scored on an unseen failure.** All scored testing used the faults that shaped the rules. The two unplanned incidents below have no ground truth to score against.
5. **Load can still open a warning incident.** One opened at 19:33 during regression tests, with no fault injected, from upstream failures at 0.02 errors/s and high latency. The rules ranked `host_resource_pressure` first. It stayed a warning, as intended, but it is still a false alarm.
6. **The database alarm level has a known blind spot.** A database failing fewer than about 6 times a minute no longer raises the critical signal. Other signals may still show it.
7. **A request sometimes drops during AI analysis.** In the rehearsals, one script request failed at that stage (`UND_ERR_SOCKET` where recorded) and a retry worked. The browser lost no requests in the final run. The cause is unconfirmed.

## Test status

Latest run, after all code changes:

| Suite | Result | Saved in |
|---|---|---|
| Regression tests (`test_false_alarms.py`) | 31 passed | `reports/tests/regression.txt` |
| Full backend suite | 379 passed, with the real embedding model | `reports/tests/backend.xml` |
| Kubernetes code on the real client, fake API server (part of the backend suite) | 122 passed; 15 of 15 deliberate breaks caught. Not a real cluster | `backend/tests/test_kubernetes_client.py` |
| Related Guide Section in headless Chrome | 63 of 63 checks on 10 saved analyses, on a database copy | `reports/dashboard-verification/related-guide-section/` |
| Full demonstration through the dashboard | 10 of 10 steps, real services and model | `reports/finalization/rehearsal.json` |
| Frontend tests | 18 passed, with a mocked API | `reports/tests/frontend.txt` |
| Dashboard in headless Chrome | 93 of 93 checks, real backend; error and empty states forced in the browser only | `reports/dashboard-verification/` |
| TypeScript and frontend build | Pass | |
| Ruff | Clean | `reports/tests/ruff.txt` |
| kubeconform | 35 resources valid, schema only | |
| `mode.ps1 monitor` and `status` | Worked live | |

Never run: see "Untested" under "Final status".

## Changes from Phase 1

| Phase 1 plan | What was built | Why |
|---|---|---|
| Reuse the Windows PostgreSQL | Two project-owned PostgreSQL 17 instances on D: | No password for your service, its data is on C:, and it stays untouched |
| Five sample services | Three plus a database | Your later brief asked for lightweight services |
| Kubernetes from the start | Local runtime added, Kubernetes code written alongside | Docker is paused and its data is on C: |
| Server-Sent Events | Polling | Simpler, and EventSource can't send the login token |
| Node.js LTS | Existing Node 25.2 | It works for now. CI uses Node 22 |
| Ollama installer | Portable copy in `.local/tools` | No system changes needed |
| The model ranks candidates | Rules rank; the model explains | Measured: model ranking was worse |

## Decisions waiting for you

1. **Git author email.** Git stays uninitialised until you provide it. CI can't run until then.
2. **Docker migration.** Postponed by your decision. Kubernetes testing is blocked until then.
3. **`qwen2.5:1.5b`.** If you agree with the recommendation, removing it frees about 1 GB on D:. Nothing has been deleted.

No further development is planned.
