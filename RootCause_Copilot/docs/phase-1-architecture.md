# Phase 1: Requirements, Hardware Assessment and Architecture

**Status:** design only. No application code exists yet, and nothing in this design has been run.

Every number in this document is labelled one of three ways:

- **Measured:** read from this laptop on 2026-11-01.
- **Estimate:** planning figure from experience with these tools. Not yet checked on this laptop.
- **Target:** a limit we will configure and enforce.

---

## 1. Hardware assessment (measured)

| Resource | Value | What it means |
|---|---|---|
| Laptop | Lenovo ThinkPad T470 | |
| CPU | Intel i5-7300U, 2 cores / 4 threads, AVX2 present | AVX2 lets CPU-only LLMs run at a usable speed, but they will still be slow |
| RAM | 7.8 GB total, 0.7–1.1 GB free at inspection | **The main constraint** |
| RAM users at inspection | VS Code 2.5 GB, Chrome 1.3 GB, svchost 1.0 GB | Closing VS Code and Chrome frees the most memory |
| Page file | 8.4 GB on C: | Gives some overflow room, but it is slow |
| GPU | Intel HD 620 | Ollama cannot use it, so inference runs on the CPU |
| Disk C: | **9.4 GB free** of 139.6 GB | **Must be fixed before installing anything** |
| Disk D: | 69.3 GB free of 97.7 GB | All new project data goes here |
| Disk type | Samsung PM871a M.2 SSD | Page-file use and image builds are tolerable |
| WSL memory | 3.7 GiB visible (default limit) | Cluster memory has to fit inside this |
| Memory slots | 2 slots, 1 used, 32 GB maximum | See the optional upgrade note in section 2 |

### Installed software (measured)

| Tool | Found | Action |
|---|---|---|
| Docker Desktop | 29.7.2, currently **paused** | Keep. Move its disk image to D: |
| Minikube | 1.38.1, profiles `minikube` and `devops-multinode` | Keep. Create a separate `rootcause` profile |
| kubectl | 1.36.4 | Keep |
| WSL2 | Ubuntu 26.04 plus `docker-desktop` | Keep. Add a memory limit |
| Git | 2.53 | Keep |
| PostgreSQL | 17, running as a Windows service on port 5432 | Reuse for the platform database |
| Python | `python` = 3.12.12 from **MSYS2**; `py -3.12` = 3.12.10 from python.org; `py -3.14` = 3.14.0 | Always use `py -3.12` |
| Node.js | 25.2.0, an odd-numbered non-LTS release | Switch to the current even-numbered LTS |
| Ollama | Missing | Install, with models on D: |
| Helm | Missing | Not needed; we write plain YAML so you can read and explain it |
| GitHub CLI | Missing | Optional |
| NVIDIA tools | Missing | Not applicable |

**Three traps this inspection found:**

1. **`python` points at MSYS2.** Packages such as `onnxruntime` and `faiss-cpu` publish wheels for the python.org build, not for MinGW, so a plain `python -m venv` would fail later in a confusing way. Python 3.14 is also avoided because scientific packages often lag new Python releases.
2. **Docker's disk image is 16.7 GB on C:, which has only 9.4 GB free.** Pulling images makes it grow, and the page file also lives on C:. A full C: can stop Windows and Docker from working properly.
3. **`VT-in-firmware` reports False.** This is a harmless reporting quirk: Windows shows False when a hypervisor is already running, and WSL2 running proves virtualisation is on.

**Not inspected:** Docker's image and volume sizes, because Docker Desktop was paused and I did not unpause it.

---

## 2. The central conclusion

**The project is feasible on this laptop, but not with everything running at full size at the same time.**

The original component list, taken literally, would need well over 8 GB:

| Heavy default | Typical RAM (estimate) | Lightweight replacement | RAM (estimate) |
|---|---|---|---|
| kube-prometheus-stack (Helm) | 1.5+ GB | Plain Prometheus + kube-state-metrics | 0.3 GB |
| PyTorch + sentence-transformers | 0.6–1 GB | Same MiniLM model through ONNX Runtime | 0.15 GB |
| Loki + log agent | 0.3 GB | Kubernetes log API, saved to Postgres at incident time | ~0 extra |
| OpenTelemetry Collector + Jaeger | 0.25 GB | Services send directly to Jaeger all-in-one (memory store) | 0.1 GB |
| Celery + Redis | 0.2 GB | Job table in Postgres + one worker loop | ~0 extra |
| 14 separate services | 1+ GB | One modular FastAPI app + one small remediator | 0.3 GB |
| 7B–8B LLM | 5+ GB | 1B–3B LLM | 1.5–2.5 GB |

Three of your requirements change as a result. Your brief explicitly allows this ("propose a lightweight free alternative"), but they are your call:

- **Sentence Transformers:** the same `all-MiniLM-L6-v2` model, run through ONNX Runtime rather than PyTorch.
- **Loki:** becomes an optional add-on rather than the default. Your brief says "where feasible".
- **Redis:** dropped. Your brief says "if required", and it isn't.

**Optional, not required:** the T470 has a free memory slot and supports 32 GB. A second stick is the single biggest improvement available. It is hardware rather than software, and the project is designed to work without it.

---

## 3. Memory budget and runtime modes

### Budget

Planning figures (estimates), to be replaced with measurements in Phases 2 and 4:

| Component | RAM | Where it runs |
|---|---|---|
| Windows, Defender, background services | 2.2 GB | Windows |
| Browser, one window, few tabs | 0.5 GB | Windows |
| VS Code, one window | 0.8 GB | Windows |
| PostgreSQL (platform DB) | 0.1 GB | Windows |
| FastAPI backend + embeddings + FAISS | 0.3 GB | Windows, later a container |
| Docker Desktop + Minikube control plane | 1.0 GB | WSL2 |
| 5 services + app Postgres + traffic generator | 0.6 GB | Minikube |
| Prometheus + kube-state-metrics | 0.3 GB | Minikube |
| Jaeger | 0.1 GB | Minikube |
| Grafana | 0.1 GB | Minikube, can be scaled to zero |
| LLM while loaded | 1.5–2.5 GB | Windows (Ollama) |
| **Total** | **7.6–8.6 GB** | Only with everything running at once |

### Three modes keep this within 7.8 GB

| Mode | Running | Not running | Used for |
|---|---|---|---|
| **Build** | Only the part being worked on | Cluster when not needed, LLM | Most development; VS Code stays open |
| **Monitor** | Cluster, observability, backend, dashboard | LLM | Detection and fault injection |
| **Investigate** | Backend, LLM, cluster idle | VS Code, Grafana | The LLM runs, then unloads straight away (`keep_alive: 0`) |

Targets: WSL2 capped at 3 GB through `.wslconfig`, and a Minikube `rootcause` profile with 2 CPUs and about 2.2 GB. Every pod gets a memory limit.

---

## 4. Four design decisions that follow from the hardware

### Decision 1: Capture evidence first, analyse afterwards

The LLM will use all 4 threads for minutes at a time. If it ran during a live incident, it would slow the cluster and **create the latency symptoms it is trying to diagnose**.

So the pipeline is split:

1. A fault occurs and the incident is detected.
2. Evidence is frozen into Postgres as an immutable **snapshot**.
3. The fault is cleared and the cluster recovers.
4. The LLM analyses the snapshot.

Benefits:

- Timing measurements stay clean.
- Detection is paused while analysis runs, which prevents false incidents caused by our own LLM.
- The same snapshot can be **re-analysed** after a prompt or model change without re-injecting the fault. This also makes the evaluation much faster.

### Decision 2: Rules propose, the LLM explains, a validator checks

A 1B–3B model is not reliable enough to diagnose on its own, and hallucination is forbidden by your requirements. So there are three separate steps:

```
Evidence → Rule engine → candidate causes (deterministic)
         → RAG         → relevant documents
         → LLM         → ranks candidates, explains, cites evidence IDs (JSON schema)
         → Validator   → rejects any citation that doesn't exist; can force "undetermined"
```

For example, a rule sees `reason: OOMKilled` and proposes memory exhaustion. The LLM then explains and ranks it alongside the other candidates. The LLM may also propose a cause outside the rule list, but it must cite real evidence, and it is shown as a hypothesis.

Output is separated into **observed facts** (copied from evidence, not written by the LLM), **inferences**, **hypotheses** and **recommended actions**.

There is no percentage confidence score. Instead there is an **evidence support level** (strong, moderate or weak), calculated from supporting and conflicting evidence counts.

The evaluation will compare **rules only, LLM only, and rules + LLM**. This shows whether the LLM actually adds value, which is a strong interview talking point whichever way the result falls.

### Decision 3: The platform runs outside the cluster it investigates

- A diagnostic tool should survive the failures it diagnoses.
- Ollama runs natively on Windows, because it gets direct access to the CPU and isn't limited by the WSL2 memory cap.
- The platform database is the existing Windows PostgreSQL, so **injecting a database fault can't break the platform itself**. The sample app gets its own small Postgres pod.
- Least privilege still applies: the backend connects with a kubeconfig holding a **read-only ServiceAccount token**, and the remediator has its own, separate token.

### Decision 4: Faults stay small and contained

- CPU and memory faults run inside a pod with limits, so a "memory pressure" test kills that pod, not your laptop.
- Network faults use `tc netem` in a temporary ephemeral container, which uses no memory when idle. The WSL kernel includes `netem` as a loadable module (`CONFIG_NET_SCH_NETEM=m`, measured), but whether it loads inside Minikube is **not yet verified**. It gets tested in Phase 4. Toxiproxy is the fallback.
- Fault scripts refuse to run unless the kube-context is exactly `rootcause`. This enforces your rule against touching any other cluster, and protects your `devops-multinode` profile.
- The analyser must not be able to see the answer, so fault labels are stored away from evidence and injected objects carry no giveaway names such as `chaos`.

---

## 5. Architecture

### 5.1 High-level

```mermaid
flowchart LR
  U[Engineer in browser] --> FE[React dashboard]
  FE -->|REST and SSE| BE

  subgraph WIN[Windows host]
    BE[FastAPI modular backend]
    REM[Remediator process]
    OL[Ollama local LLM]
    PG[(PostgreSQL platform DB)]
    VS[(FAISS index files)]
  end

  subgraph MK[Minikube profile rootcause]
    APP[Sample microservices]
    OBS[Prometheus and Jaeger]
    API[Kubernetes API]
  end

  BE --> OL
  BE --> PG
  BE --> VS
  BE -->|read-only token| API
  BE --> OBS
  BE -->|approved typed action| REM
  REM -->|restricted token| API
  APP -->|metrics and traces| OBS
```

### 5.2 Backend components

All of these are Python modules in **one process**, with clear boundaries so they could be split later. Your 14 suggested components are all still present.

```mermaid
flowchart TB
  subgraph Backend[FastAPI backend]
    R[API routers with auth and RBAC]
    DET[Detection engine]
    EV[Evidence collector]
    K8S[Kubernetes client]
    PROM[Prometheus client]
    TR[Jaeger client]
    LOG[Log collector]
    RAG[RAG retriever]
    LLM[Ollama client]
    RCA[RCA engine]
    RULES[Rule engine]
    VAL[Citation validator]
    FI[Fault lab]
    EVAL[Evaluation runner]
    REMAPI[Approval service]
    AUD[Audit logger]
    JOB[Job worker]
  end

  R --> DET
  R --> RCA
  R --> FI
  R --> REMAPI
  DET --> K8S
  DET --> PROM
  DET --> EV
  EV --> K8S
  EV --> PROM
  EV --> TR
  EV --> LOG
  JOB --> RCA
  RCA --> RULES
  RCA --> RAG
  RCA --> LLM
  RCA --> VAL
  FI --> EVAL
  EVAL --> RCA
  REMAPI --> AUD
```

### 5.3 Data flow

```mermaid
flowchart LR
  A[Prometheus metrics] --> D[Detection rules with configurable thresholds]
  B[Kubernetes events and pod status] --> D
  C[Health checks] --> D
  D --> I[Incident record]
  I --> S[Immutable evidence snapshot]
  L[Logs] --> S
  T[Traces] --> S
  H[Previous incidents] --> S
  S --> RU[Rule engine candidates]
  S --> RA[RAG retrieval]
  RU --> P[Prompt with evidence IDs]
  RA --> P
  P --> M[Local LLM JSON output]
  M --> V{Validator}
  V -->|citations valid| O[Ranked hypotheses shown in dashboard]
  V -->|citations invalid or evidence thin| N[Root cause undetermined]
  O --> K[Validated report added to knowledge base]
```

### 5.4 Sequence: incident to approved fix

```mermaid
sequenceDiagram
  participant F as Fault Lab
  participant K as Cluster
  participant D as Detector
  participant E as Evidence Collector
  participant DB as PostgreSQL
  participant J as Job Worker
  participant O as Ollama
  participant U as Engineer
  participant R as Remediator

  F->>K: Inject fault in rootcause context only
  D->>K: Poll status and metrics every 30s
  D->>DB: Create incident
  D->>E: Collect evidence
  E->>K: Read events, logs, status, metrics, traces
  E->>DB: Save immutable snapshot
  F->>K: Clear fault
  J->>DB: Pick up analysis job
  J->>O: Prompt with evidence IDs and citations
  O-->>J: JSON hypotheses
  J->>J: Validate citations
  J->>DB: Save hypotheses and recommendations
  U->>DB: Review and approve an action
  DB->>R: Approved allowlisted action
  R->>R: Check role, risk level and approval status
  R->>K: Run typed action with restricted token
  R->>DB: Write audit log and result
```

### 5.5 Database ER diagram

```mermaid
erDiagram
  USERS ||--o{ REMEDIATION_APPROVALS : approves
  USERS ||--o{ AUDIT_LOGS : performs
  SERVICES ||--o{ INCIDENTS : affected_by
  INCIDENTS ||--o{ EVIDENCE_ITEMS : has
  INCIDENTS ||--o{ ANALYSIS_RUNS : analysed_by
  ANALYSIS_RUNS ||--o{ HYPOTHESES : produces
  HYPOTHESES ||--o{ HYPOTHESIS_CITATIONS : cites
  EVIDENCE_ITEMS ||--o{ HYPOTHESIS_CITATIONS : cited_as
  KNOWLEDGE_CHUNKS ||--o{ HYPOTHESIS_CITATIONS : cited_as
  KNOWLEDGE_DOCUMENTS ||--o{ KNOWLEDGE_CHUNKS : split_into
  HYPOTHESES ||--o{ RECOMMENDATIONS : suggests
  RECOMMENDATIONS ||--o{ REMEDIATION_APPROVALS : requires
  REMEDIATION_APPROVALS ||--o| REMEDIATION_EXECUTIONS : leads_to
  FAULT_EXPERIMENTS ||--o| INCIDENTS : triggers
  FAULT_EXPERIMENTS ||--o{ EVALUATION_RESULTS : scored_by
  ANALYSIS_RUNS ||--o{ EVALUATION_RESULTS : measured_in

  INCIDENTS {
    uuid id PK
    uuid service_id FK
    string type
    string severity
    string status
    timestamp detected_at
    timestamp resolved_at
  }
  EVIDENCE_ITEMS {
    uuid id PK
    uuid incident_id FK
    string source
    string service_name
    timestamp observed_at
    string severity
    text content
    jsonb metadata
  }
  ANALYSIS_RUNS {
    uuid id PK
    uuid incident_id FK
    string mode
    string model_name
    string prompt_version
    int duration_ms
    string outcome
  }
  FAULT_EXPERIMENTS {
    uuid id PK
    string scenario
    string expected_cause
    timestamp injected_at
    timestamp cleared_at
  }
```

Every table you listed is present. Three are additions:

- `ANALYSIS_RUNS` lets one incident be analysed many times.
- `KNOWLEDGE_CHUNKS` makes citations point to an exact passage.
- `HYPOTHESIS_CITATIONS` is what lets the validator prove each claim has a real source.

The full SQL, indexes and migrations come in Phase 7.

### 5.6 Deployment and network

```mermaid
flowchart TB
  subgraph Windows
    B[Browser] -->|5173 dev, 8080 demo| FE[Dashboard]
    FE -->|8000| BE[Backend]
    BE -->|5432| PG[(PostgreSQL)]
    BE -->|11434| OL[Ollama]
    PF[kubectl port-forward]
    BE -->|9090 and 16686| PF
  end
  subgraph WSL2[WSL2 VM capped at 3 GB]
    subgraph MK[Minikube rootcause]
      subgraph NSA[namespace shop]
        GW[api-gateway] --> US[user-service]
        GW --> OS[order-service]
        OS --> INV[inventory-service]
        OS --> PAY[payment-service]
        US --> ADB[(app postgres)]
        INV --> ADB
        OS --> ADB
        TG[traffic-generator] --> GW
      end
      subgraph NSB[namespace observability]
        PR[Prometheus]
        JA[Jaeger]
        KS[kube-state-metrics]
        GR[Grafana]
      end
      GW -->|OTLP| JA
      PR -->|scrape| GW
      PR --> KS
    end
  end
  PF --> PR
  PF --> JA
```

Ports 3000, 5173, 6379, 8000, 9090, 11434 and 16686 are free (measured). Port 5432 is taken by your existing PostgreSQL, which is the one we reuse.

---

## 6. Technology decisions

| Area | Choice | Why |
|---|---|---|
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic | As you specified. Alembic handles migrations |
| Live updates | Server-Sent Events | One-way updates are all the dashboard needs; simpler than WebSockets |
| Background work | Postgres job table + one worker | Analyses run one at a time anyway; no extra service |
| Detection | Polling loop every 30 s | Simple to explain. Detection delay is measured, not assumed |
| Frontend | React, TypeScript, Vite, Tailwind, Recharts | As you specified. All 13 pages are kept |
| LLM | Ollama, native on Windows | Model chosen by benchmark (section 7) |
| Embeddings | `all-MiniLM-L6-v2` on ONNX Runtime | Small and fast on CPU, no PyTorch needed |
| Vector store | FAISS, files on D: | Runs in-process with very little overhead |
| Metrics | Prometheus (6 h retention, 30 s scrape) + kube-state-metrics | Enough for this project at low memory cost |
| Traces | OpenTelemetry SDK → Jaeger memory store | Needs no collector or database |
| Logs | Kubernetes API, including `previous=true` for crashed containers | Crash logs are captured into the snapshot |
| Cluster | Minikube, Docker driver, one node | As you specified |
| Sample services | Python FastAPI, shared base image | One language to learn; smaller total disk use |
| CI | GitHub Actions on a public repo, with a fake LLM | Tests stay fast and repeatable. Real LLM runs stay local |

**Security model in brief:**

- Passwords hashed with Argon2; JWT sessions; three roles (viewer, engineer, admin).
- The **investigator token** can only `get`, `list` and `watch`, and cannot read Secrets.
- The **remediator token** can only restart or scale Deployments in the `shop` namespace.
- The LLM has **no tools and no cluster access**. It returns text, and can only reference actions from a fixed allowlist. Nothing it generates is ever run as a command.

---

## 7. Measurements Phase 2 must make

These are the assumptions most likely to be wrong. Each one is tested before we build on it.

| # | Test | Pass condition | If it fails |
|---|---|---|---|
| 1 | LLM speed on `llama3.2:1b`, `qwen2.5:1.5b` and one 3B model, using the same realistic incident prompt | Finishes in under 5 min with valid JSON | Shorter prompt, smaller context, or a smaller model |
| 2 | Memory used by the chosen model | Fits the Investigate mode budget | Use a smaller model |
| 3 | Cluster memory with all pods running (Phase 4 and 5) | Fits the 3 GB WSL2 cap | Scale down or remove Grafana, reduce retention |
| 4 | `netem` loads inside Minikube (Phase 4) | Latency appears in a test ping | Use Toxiproxy |

**Planning estimate, unverified:** one investigation takes about 2–5 minutes on this CPU. If that holds, 10 scenarios × 5 repeats plus no-fault control runs is about 60 runs, or roughly 5–8 hours including injection, detection and recovery time (assumed 3 minutes per run). That is an overnight job, plugged in with the lid open.

**Evaluation honesty:** 50–60 runs is a small sample, so results will be reported with counts ("38 of 50"), not as if they were large-scale accuracy figures. False-positive rate requires the no-fault control runs. Without them that metric can't be calculated.

---

## 8. Installation requirements (commands come in Phase 2)

**Disk preparation, before any installation:**

1. Move Docker's disk image to D: (Docker Desktop → Settings → Resources → Advanced).
2. Point `OLLAMA_MODELS` at a folder on D:. Set `HF_HOME`, pip's cache, npm's cache and `TEMP` to D: for project terminal sessions only.
3. **Do not set `MINIKUBE_HOME`.** Your existing profiles live in `C:\Users\ADMIN\.minikube`, and changing it would make `minikube` and `devops-multinode` disappear from view. The existing profiles are kept untouched. A new `rootcause` profile stores its cluster data in Docker, so that data follows Docker to D:.

**Expected extra disk use (estimate):**

| Item | Size |
|---|---|
| Ollama (4 GB per its Windows docs) + 3 candidate models, later reduced to 1 | 4 GB + 5 GB |
| Container images | 3–4 GB |
| Python virtual environment + embedding model | 1 GB |
| Node modules | 0.5 GB |
| **Total** | **About 14 GB on D:**, with 69.3 GB free before Docker's data moves there (about 17 GB) |

**To install:** Ollama and Node.js LTS. Everything else you need is already on the machine, and all of it is free. Docker Desktop's free tier covers personal and educational use.

---

## 9. Biggest risks

| Risk | Impact | Mitigation |
|---|---|---|
| C: fills up | Docker and Windows become unstable | Fix first; everything new goes on D: |
| LLM is too slow or its answers are poor | Core feature feels weak | Benchmark first; rules still give a useful answer; report what is actually measured |
| Memory swapping makes the machine crawl | Timing results become unreliable | Runtime modes, pod limits, record memory during experiments |
| Thermal throttling during long runs | Inconsistent timing | Run plugged in; report ranges and medians, not one number |
| Scope is very large for one person | Unfinished project | Each phase produces something that works alone. Priority order below |

**If time runs short, cut in this order:**

1. Keep throughout: detection, evidence snapshots, RAG, RCA, fault lab, evaluation. These are the project.
2. Simplify first: Grafana dashboards, then the Trace Viewer page (link to Jaeger's own UI), then the Logs Viewer.
3. Cut last: remediation approval. It is small, and a strong safety story in interviews.

---

## 10. Proposed repository layout

```
rootcause-copilot/
├── backend/app/          FastAPI: api, core, db, detection, evidence, integrations,
│                         rca, rag, remediation, faultlab, evaluation
├── backend/alembic/      Database migrations
├── remediator/           Small separate process with its own restricted token
├── frontend/             React dashboard
├── services/             api-gateway, user, inventory, order, payment, traffic-generator
├── kubernetes/           YAML: shop, observability, rbac
├── monitoring/           Prometheus config, Grafana dashboards
├── fault_injection/      One definition per scenario, with the context guard
├── knowledge_base/       Source documents, with a LICENSES record of where each came from
├── docker/               Compose file for the platform
├── tests/                unit, api, integration, e2e, evaluation
├── scripts/              Start/stop modes, port-forwards
├── docs/                 Architecture, API, evaluation, report and presentation outlines
└── .github/workflows/    CI
```

Changes from your suggested layout: `ai_engine/` and `rag/` live inside `backend/app/` because they run in that process, and `database/` becomes `backend/alembic/`.

---

## 11. Plain-language glossary

| Term | Meaning |
|---|---|
| **Container** | An app packaged with everything it needs, so it runs the same anywhere |
| **Pod** | Kubernetes' smallest unit: one or more containers running together |
| **Deployment** | An instruction like "keep 1 copy of this pod running"; it replaces crashed pods |
| **CrashLoopBackOff** | A pod keeps crashing, and Kubernetes waits longer before each restart |
| **OOMKilled** | A container used more than its memory limit and was killed |
| **Probe** | A regular health check Kubernetes performs on a container |
| **Minikube** | A complete, small Kubernetes cluster running on your laptop |
| **Metric** | A number tracked over time, such as requests per second |
| **Trace** | The path of one request through every service, with timing for each step |
| **Span** | One step within a trace |
| **Embedding** | A list of numbers representing the meaning of text, so similar texts have similar numbers |
| **Vector store** | A database that finds the embeddings closest to a query |
| **RAG** | Finding relevant documents first and giving them to the LLM, so it answers from sources instead of memory |
| **Hallucination** | An LLM stating something plausible but false or unsupported |
| **RBAC** | Role-based access control: permissions attached to roles, not individuals |
| **Least privilege** | Giving a component only the permissions it strictly needs |
| **Fault injection** | Deliberately breaking something in a test environment to see how the system responds |
