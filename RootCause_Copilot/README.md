# RootCause Copilot

RootCause Copilot is a local AI-assisted incident investigation and root-cause analysis project for a small application environment. It is designed to detect faults, capture evidence, rank probable causes, and present human-readable diagnosis based on rules, retrieved guidance, and a local model.

The project is primarily a local runtime demonstration and investigation workflow. It includes a backend, a frontend dashboard, sample services, monitoring, fault injection, evaluation tooling, and local AI explanation features. The project documentation is explicit that the Kubernetes code exists, but no real cluster deployment has been performed.

## Overview

The project models a small shop application with runtime monitoring, detection, evidence capture, and AI-assisted diagnosis. When a fault is injected, the system detects the issue, freezes the evidence, and then analyses the incident using a combination of:

- deterministic rule-based diagnosis
- retrieval of relevant guidance
- local model explanation
- review against stored evidence

The dashboard is designed to show the incident lifecycle from detection through investigation and recovery. The project is intentionally designed around a low-memory laptop workflow and a clear split between detection and analysis.

## Problem statement

Application incidents are often fast-moving, noisy, and hard to diagnose under time pressure. A team needs evidence, not guesswork. This project addresses that problem by creating a workflow in which:

- runtime faults are detected and classified
- evidence is frozen before analysis
- likely root causes are proposed by rules
- related guidance is retrieved from a local knowledge base
- a local model explains the ranked causes in plain language
- a person reviews the findings and approves safe actions

## Project objectives

The project aims to:

- detect faults in a local runtime
- record evidence when an incident is identified
- separate observed facts from inferences and hypotheses
- propose ranked root causes using rules
- retrieve relevant guidance from local knowledge
- use a local LLM to explain the issue and its context
- keep the runtime lightweight enough for the laptop used in development
- provide evaluation metrics for diagnosis and retrieval quality
- keep the project demonstrable without requiring a real Kubernetes cluster

## Main features

- FastAPI backend with APIs for incidents, monitoring, diagnosis, knowledge, and remediation
- React frontend dashboard for incidents, evidence, metrics, logs, traces, fault lab, knowledge, and evaluation
- Local sample services and a separate shop database
- Supervisor-based local runtime control
- Prometheus monitoring
- Incident detection from runtime health and metrics
- Evidence snapshotting before analysis
- Rules-based root-cause ranking
- Retrieval-based support from stored knowledge
- Local model explanation through Ollama
- Fault injection and repeatable evaluation flows
- Read-only remediation checks and approvals

## System architecture

The project follows a staged incident workflow:

1. A local service or runtime state becomes unhealthy.
2. Monitoring and detection identify a fault.
3. An incident is created.
4. Evidence is frozen into the project database before deeper analysis.
5. The diagnosis engine ranks likely causes with rules.
6. Retrieval finds relevant knowledge sections.
7. A local model explains the ranked causes.
8. The UI presents the incident, evidence, and related guidance.
9. A human reviews the findings and approves safe actions.

The project documentation emphasizes that evidence is captured before analysis. This design avoids the investigation itself interfering with the running system and makes the incident history reusable for later review.

The architecture also separates:

- local runtime execution
- Kubernetes code and YAML
- fake-cluster validation
- real-cluster deployment, which has not been performed

## Technologies used

### Backend
- Python
- FastAPI
- SQLAlchemy
- PostgreSQL
- Alembic
- PyJWT
- Kubernetes client library
- Pydantic and Pydantic Settings

### Frontend
- React
- TypeScript
- Vite
- Tailwind CSS
- Recharts
- React Router
- Vitest and Testing Library

### Observability and local runtime
- Prometheus
- local supervisor process
- local trace output
- sample application services
- separate PostgreSQL instances for platform and shop data

### AI and retrieval
- Ollama
- local embeddings model
- vector-index-based retrieval
- rule-based diagnosis
- local LLM explanation layer

### Infrastructure
- Kubernetes YAML and RBAC manifests
- PowerShell orchestration scripts
- local project-managed runtime files under .local

## Project folder structure

```text
RootCause Copilot/
├── .env.example
├── .gitignore
├── backend/
│   ├── alembic/
│   ├── app/
│   ├── tests/
│   ├── alembic.ini
│   ├── requirements.txt
│   └── requirements-dev.txt
├── data/
├── docs/
│   ├── BUILD_PROGRESS.md
│   ├── DEMO_CHECKLIST.md
│   ├── TROUBLESHOOTING.md
│   └── phase-1-architecture.md
├── frontend/
│   ├── src/
│   ├── package.json
│   ├── package-lock.json
│   ├── postcss.config.js
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   └── vite.config.ts
├── infrastructure/
│   ├── docker/
│   ├── grafana/
│   ├── kubernetes/
│   └── prometheus/
├── reports/
├── sample-services/
├── scripts/
│   ├── backend.ps1
│   ├── env.ps1
│   ├── local-stack.ps1
│   ├── mode.ps1
│   ├── ollama.ps1
│   ├── pg.ps1
│   ├── setup.ps1
│   └── ...
├── pyproject.toml
├── README.md
└── ...
```

Generated project folders such as `.local`, `.venv`, `frontend/node_modules`, and `frontend/dist` are created by the project setup or runtime scripts and are not treated as the permanent source structure. They are local runtime artifacts rather than the primary tracked project layout.

## Documentation index

The project documentation is organized as follows:

- [docs/LOCAL_DEMO_GUIDE.md](docs/LOCAL_DEMO_GUIDE.md) — local runtime startup, setup, and safe demonstration flow
- [docs/EVIDENCE_ANALYSIS_WORKFLOW.md](docs/EVIDENCE_ANALYSIS_WORKFLOW.md) — evidence capture, diagnosis, and human approval workflow
- [docs/AI_RAG_SETUP_GUIDE.md](docs/AI_RAG_SETUP_GUIDE.md) — Ollama, local model usage, embeddings, retrieval, and RAG guidance
- [docs/KUBERNETES_DEPLOYMENT_GUIDE.md](docs/KUBERNETES_DEPLOYMENT_GUIDE.md) — Kubernetes manifests, deployment script, prerequisites, and safe validation path
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — common setup and runtime issues
- [docs/DEMO_CHECKLIST.md](docs/DEMO_CHECKLIST.md) — demonstration workflow and expected checks
- [docs/phase-1-architecture.md](docs/phase-1-architecture.md) — architecture and design notes
- [INSTALLATION.md](INSTALLATION.md) — installation and environment setup guidance

## Installation prerequisites

The project documentation and scripts identify the following requirements:

- Windows environment
- Python 3.12
- Node.js and npm for the frontend
- PostgreSQL 17 installed locally
- project-local `.venv` for Python
- project-local `.local` directory for caches, logs, tools, and runtime files
- local Ollama installation for the LLM
- enough free RAM to run the selected runtime mode

Important: The project is designed around small, local workflows and explicitly warns about memory constraints. The architecture docs note that the laptop used during development had only about 7.8 GB of RAM and very little free memory at times.

### What setup.ps1 does

The project setup script creates and initializes local project state, but it does not install every dependency or build the frontend.

Verified from `scripts/setup.ps1`:

- creates `.env` from `.env.example` if it does not exist
- creates the project `.venv` if needed
- initializes PostgreSQL data directories under `.local`
- does not install the frontend dependencies
- does not run the frontend build
- does not configure Docker or Kubernetes

### What must be installed separately

The project requires:

- Python 3.12 and a venv
- PostgreSQL 17 on the machine
- Node.js and npm for the frontend package
- Ollama for the local LLM
- local project caches, tools, and model storage under `.local`

The project scripts rely on local environment variables set by `scripts/env.ps1`. They do not install the whole toolchain automatically.

## Initial setup

The following steps are for one-time project setup.

### 1. Create the project virtual environment

Use the required Python version:

```powershell
py -3.12 -m venv .venv
```

This is explicitly called out in the project docs and matches the Python configuration in `pyproject.toml`.

### 2. Load the project environment into the terminal

The project helper script prepares project-local paths and caches for this terminal only:

```powershell
. .\scripts\env.ps1
```

This script sets:

- `PROJECT_ROOT`
- `PIP_CACHE_DIR`
- `npm_config_cache`
- `HF_HOME`
- `TEMP` and `TMP`
- `OLLAMA_MODELS`
- `PGBIN`
- local PATH entries for the venv and tools

### 3. Run the project setup script

This creates local project files and initializes the platform and shop PostgreSQL instances when needed:

```powershell
.\scripts\setup.ps1
```

This script:

- creates `.env` from `.env.example` if it is missing
- creates the project `.venv` if needed
- initializes PostgreSQL under `.local`
- does not install the frontend
- does not build the frontend
- does not configure Docker or Kubernetes

### 4. Prepare the frontend dependencies

The frontend has its own `package.json` and lock file. The project docs do not provide a blanket setup step to install those packages for the entire project. Frontend dependencies are managed through the frontend project as configured by `frontend/package.json`.

### 5. Confirm local project files

The `.env.example` file defines the local runtime configuration, including:

- the runtime mode
- platform and shop database URLs
- auth settings
- observability URLs
- Ollama model URL
- vector index settings
- detection settings

The project does not commit `.env` to source control.

## Everyday startup

The project provides separate runtime modes and scripts. The safest workflow is to choose one runtime mode and use only the scripts required for that mode.

### Runtime modes

The project defines these modes in `scripts/mode.ps1`:

- `build`
- `monitor`
- `investigate`
- `status`
- `stop`

Each mode has a distinct purpose.

#### Build mode

```powershell
.\scripts\mode.ps1 build
```

This stops extra processes and starts only the local databases needed for coding and tests.

#### Monitor mode

```powershell
.\scripts\mode.ps1 monitor
```

This starts the local stack and backend while leaving the local model stopped. It is intended for monitoring, detection, and fault injection without the LLM running.

#### Investigate mode

```powershell
.\scripts\mode.ps1 investigate
```

This starts the local investigation stack, including the local model. The docs warn that this mode can require more RAM and should be used carefully.

Important:

- Investigate mode can consume more memory than the other modes.
- The project architecture notes warn that the laptop used during development had very little free memory.
- Do not start investigate mode unless there is enough free memory.

#### Status mode

```powershell
.\scripts\mode.ps1 status
```

This shows whether the project stack, backend, and Ollama are running and reports the current free RAM.

#### Stop mode

```powershell
.\scripts\mode.ps1 stop
```

This stops the project stack, backend, local model, and database processes started by the project.

### Direct script startup

The scripts also support direct startup:

```powershell
.\scripts\local-stack.ps1 start
.\scripts\backend.ps1 start
.\scripts\ollama.ps1 start
```

These correspond to the local stack, backend server, and local LLM service respectively.

## Incident detection and root-cause analysis

The project is built around the detection and investigation loop:

1. The local runtime is running.
2. Metrics, process state, and service health are monitored.
3. The detection layer notices an abnormal condition.
4. An incident is recorded.
5. The evidence is frozen.
6. Root-cause rules rank likely causes.
7. The retrieval layer adds context from stored guidance.
8. The model explains the ranked causes.
9. The incident is displayed in the dashboard.

The docs emphasize that evidence is captured before analysis. This is a deliberate design decision to avoid a live, changing system distorting the investigation.

The system separates:

- observed facts
- inferences
- hypotheses
- recommended actions

This keeps diagnosis grounded in captured evidence instead of treating model output as authoritative fact.

## AI, RAG and local LLM explanation

The project combines deterministic diagnosis with local-model explanation.

### Rules

The rules engine ranks probable causes using known signals and evidence. This is the primary source for the top candidate cause in the stored scenario evaluations.

### Retrieval

The retrieval layer looks up related knowledge sections using local stored knowledge and similarity-based matching. The docs note that different retrieval approaches were tested and that the dashboard can show a “Related Guide Section” as further reading.

### Local model

The local LLM is run through Ollama. The project documents state that:

- the model is used for explanation
- model-only diagnosis is weak
- the rules are not replaced by the LLM
- the model output is validated and rejected when unsupported
- the model is not trusted to choose the root cause by itself

The project explicitly recommends using the local model in combined mode for explanations rather than as the primary root-cause selector.

## Fault injection and evaluation

The project includes a fault lab and evaluation tooling. The fault lab can inject known faults into the local runtime so that the application can be evaluated against repeatable scenarios.

The evaluation system compares:

- rules-only diagnosis
- model-only diagnosis
- combined diagnosis
- retrieval quality
- citation validity
- time to analyse
- whether the result is accepted or fell back to rules

The docs state that:

- the rules and the faults were written by the same author
- the results are therefore optimistic for fault patterns already known to the project
- the evaluation is still useful for observing model behavior and retrieval patterns

## Remediation status

The project distinguishes between remediation that is implemented and remediation that has been tested live.

### Implemented remediation

Several remediation flows are in the codebase, including:

- read-only database connectivity inspection
- diagnosis-related actions

### Tested live

The project documentation is explicit that only the read-only database connectivity check has been tested live on a real local service.

The docs also state that:

- restart and scale actions have not been run on a real service
- these remediation actions are more limited in demonstrated proof than the diagnosis workflow itself
- detection and diagnosis are strongly validated locally, but not every remediation path has been proven live

## Kubernetes limitation

The Kubernetes code exists and has been tested using a fake API server, not a real cluster.

This is an important limitation:

- no real cluster deployment has been performed
- Docker was not started
- WSL2 was not started
- Minikube was not started
- Hyper-V was not started

The project docs specifically say that the Kubernetes code and manifests were checked against a fake API server and schema validation, but not executed on a real cluster.

## Current limitations

The project documentation identifies the following current limitations:

- Local runtime only: the project is designed around the local environment rather than a production cluster.
- Memory pressure: the architecture and runtime docs warn that the laptop used for development is constrained and that the full stack should not be run all at once.
- Model limitations: the local LLM is useful for explanations but not as a standalone root-cause judge.
- Kubernetes gap: no real cluster deployment has been performed.
- Docker migration: not part of the current validated workflow.
- Grafana dashboard: the dashboard has not been loaded in a visible browser in all workflows.
- Real remediation actions: not all remediation flows have been proven live.
- Evaluation optimism: the rules and faults share the same author, which makes the results optimistic for known scenarios.

## Future enhancements

The project documentation suggests several future work areas:

- run the project on a real Kubernetes cluster
- validate Docker and deployment workflows with real infrastructure
- improve model-citation accuracy and validation
- improve retrieval quality for new failure types
- improve fallback behavior when the local model fails
- expand evaluation beyond the known scenario set
- improve developer documentation beyond the current local runtime notes
- review the Kubernetes deployment and remediation logic against a real environment

## Quick start summary

Do not run all runtime modes in sequence. Use the mode that matches the task you need.

Example for a local monitor workflow:

```powershell
. .\scripts\env.ps1
.\scripts\setup.ps1
.\scripts\mode.ps1 monitor
.\scripts\mode.ps1 status
```

Example for a local investigation workflow:

```powershell
. .\scripts\env.ps1
.\scripts\setup.ps1
.\scripts\mode.ps1 investigate
.\scripts\mode.ps1 status
```

Stop the local stack when finished:

```powershell
.\scripts\mode.ps1 stop
```

The project docs also allow direct startup through the script files, including:

```powershell
.\scripts\local-stack.ps1 start
.\scripts\backend.ps1 start
.\scripts\ollama.ps1 start
```

Open the dashboard at:

```text
http://127.0.0.1:8000
```

This README is based only on the project source files and the project documentation. It reflects the current documented state of the project and does not claim a real Kubernetes deployment or a completed live rehearsal.
