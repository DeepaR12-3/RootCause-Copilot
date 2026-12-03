# RootCause Copilot: Local Demo and Startup Guide

This guide is for a person running the project on a normal Windows laptop, without a full Kubernetes cluster and without assuming the model is already running. It is based on the actual project scripts and verified project configuration.

Important:
- This project is primarily a local runtime demonstrator.
- The project does not claim a live Kubernetes deployment.
- Live Ollama execution has not been verified in this environment.
- The runtime is intentionally split into separate modes so the project does not require all heavy services to run at once.

## 1. What this project does

RootCause Copilot is a local incident investigation platform for a small application environment. It watches the local sample services, records evidence when something fails, ranks likely root causes, and shows a workflow for review and safe human-approved actions.

The working local flow is:
- observe metrics and runtime state
- detect an incident
- freeze evidence
- analyse the incident using rules and evidence
- optionally use AI/RAG assistance
- present recommended actions for human review

## 2. Requirements and prerequisites

Before starting, make sure these already exist on the machine:
- Windows PowerShell
- Python 3.12
- Node.js and npm for the frontend
- PostgreSQL 17
- Ollama for the local LLM, if you intend to use the `investigate` mode
- enough free RAM for the selected runtime mode

The project scripts assume the local environment is prepared by `scripts/env.ps1`.

Important memory warning:
- The project explicitly warns that the live rehearsal is not run while memory is too low.
- Use the smallest mode needed for the task.
- Do not run the full investigation stack unless you have enough free memory.

## 3. One-time setup

These steps are done once for the project on this machine.

### Step 1: create the Python virtual environment

From the project root:

```powershell
py -3.12 -m venv .venv
```

### Step 2: load the project environment for the terminal

```powershell
. .\scripts\env.ps1
```

This script sets the local project paths and environment variables used by the project scripts.

### Step 3: run the project setup script

```powershell
.\scripts\setup.ps1
```

This script creates the project-local state and initializes PostgreSQL data directories when needed.

Verified behavior from the script:
- creates `.env` from `.env.example` if `.env` is missing
- creates the project `.venv` if it is missing
- initializes project-owned PostgreSQL data directories under `.local`
- does not install every dependency automatically
- does not build the frontend
- does not configure Docker or Kubernetes

Do not assume the setup script installs the full toolchain. It only prepares the project-local runtime files and database directories.

## 4. Normal project startup: correct order

The project is designed to avoid running every heavy component at once. Use the runtime modes in the order below.

### Build mode

```powershell
.\scripts\mode.ps1 build
```

Purpose:
- database-only startup for code and tests
- does not start the local model
- keeps the environment minimal

Expected result:
- the project platform database is running
- the local runtime remains stopped unless needed

### Monitor mode

```powershell
.\scripts\mode.ps1 monitor
```

Purpose:
- starts the local runtime stack and backend
- does not start Ollama
- used when you want incident detection and monitoring without using the LLM

Expected result:
- local stack running
- backend running at `http://127.0.0.1:8000`
- Prometheus and supervisor are running locally
- model is not started in this mode

### Investigate mode

```powershell
.\scripts\mode.ps1 investigate
```

Purpose:
- starts the monitoring stack, backend, and Ollama
- used when you want the AI/RAG analysis path

Important requirement:
- only run this when there is enough free memory
- the project documents that live rehearsal should not be run while memory is insufficient

Expected result:
- backend running at `http://127.0.0.1:8000`
- frontend available at `http://127.0.0.1:5173`
- local model service running if the Ollama files are present
- the AI analysis path is available on the current machine

This mode is intended for the local analysis workflow, not for a real Kubernetes deployment.

### Status mode

```powershell
.\scripts\mode.ps1 status
```

Purpose:
- show which project services are running
- show free RAM
- check whether the model is running before starting a heavier analysis

Expected result:
- a clear list of running and stopped project services
- free RAM reported in the terminal

### Stop mode

```powershell
.\scripts\mode.ps1 stop
```

Purpose:
- stop the project runtime cleanly
- stop the backend, local services, and database processes started by the project

Expected result:
- local runtime stopped
- backend stopped
- Ollama stopped if it was started by the project

## 5. Direct script start/stop commands

The project also exposes individual scripts for the same purpose.

### Start the local stack

```powershell
.\scripts\local-stack.ps1 start
```

This starts the local sample services, supervisor, and Prometheus.

### Start the backend

```powershell
.\scripts\backend.ps1 start
```

This starts the FastAPI backend on `http://127.0.0.1:8000` and runs the Alembic upgrade to the current head before starting the app.

### Start Ollama

```powershell
.\scripts\ollama.ps1 start
```

This starts the Portable Ollama process for the local model.

### Check status directly

```powershell
.\scripts\local-stack.ps1 status
.\scripts\backend.ps1 status
.\scripts\ollama.ps1 status
```

### Stop everything started by the project

```powershell
.\scripts\mode.ps1 stop
```

## 6. Expected workflow for a local demo

Use this order for a controlled local demonstration:

1. `py -3.12 -m venv .venv`
2. `. .\scripts\env.ps1`
3. `.\scripts\setup.ps1`
4. `.\scripts\mode.ps1 build`
5. `.\scripts\mode.ps1 monitor`
6. `.\scripts\mode.ps1 status`
7. if you need AI analysis and RAM is sufficient: `.\scripts\mode.ps1 investigate`
8. open the dashboard at `http://127.0.0.1:5173`
9. run the demo workflow
10. `.\scripts\mode.ps1 stop` when finished

This keeps the project within the intended resource envelope and avoids starting all services at once.

## 7. Common errors and what they usually mean

### Backend is not reachable
Check:
- `.\scripts\mode.ps1 status`
- `.\scripts\backend.ps1 status`
- whether the platform database is running

### Local stack is not running
Start it with:

```powershell
.\scripts\mode.ps1 monitor
```

### Ollama errors or model not available
This is not a code failure in itself. The AI features are implemented, but live Ollama execution is not yet verified as part of the current final environment.

### Low memory warning
If free RAM is too low, stop background apps and do not run `investigate` mode. The project explicitly warns against running the live rehearsal when memory is insufficient.

### Kubernetes or Minikube is not relevant to the local demo
The project contains Kubernetes code and manifests, but the current verified path is the local runtime and not a real cluster deployment.

## 8. Known limitations

This guide intentionally does not claim that the project has been validated on a real Kubernetes cluster. The codebase and manifests exist, but the verified runtime path remains local-only.

The project also does not claim that Ollama has been live-tested in every environment. If Ollama is not running, the AI part may be unavailable or fall back to rule-based results.

## 9. Summary

The reproducible local workflow is:
- prepare the environment once
- use `build` for the minimal database setup
- use `monitor` for the main local runtime and detection flow
- use `investigate` only when the system has enough free memory and the model is desired
- check `status` before demo work
- stop with `.\scripts\mode.ps1 stop`

This keeps the project demonstrable on a modest laptop without having to run every service at once.
