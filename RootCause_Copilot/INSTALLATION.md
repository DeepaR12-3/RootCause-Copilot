# Installation guide

This guide documents the verified setup flow for RootCause Copilot based on the current project scripts and configuration files. It separates:

- prerequisite software
- one-time setup
- everyday startup
- runtime modes
- memory and safety warnings

This document does not claim a real Kubernetes deployment and does not start Docker, WSL2, Minikube, Hyper-V, or the local model.

## 1. Prerequisites

The project documentation and scripts identify the following requirements:

- Windows environment
- Python 3.12
- Node.js and npm for the frontend
- PostgreSQL 17 installed locally
- a project-local Python virtual environment
- a project-local `.local` directory for caches, logs, tools, and runtime files
- Ollama for the local LLM
- enough free RAM for the runtime mode you choose

Important memory note:

- The project architecture document states that the laptop used for development had roughly 7.8 GB of RAM and very little free memory at times.
- The runtime modes are designed to reduce memory pressure.
- The project documentation specifically says the live rehearsal has not run because free RAM is insufficient.
- Before using `investigate`, check free RAM and do not run it if memory is too low.

## 2. Required installed tools

The scripts assume the following tools already exist:

- Python 3.12
- PostgreSQL 17 binaries
- Node.js and npm
- Ollama
- PowerShell

The project setup scripts also depend on the installed PostgreSQL binary path stored in `scripts/env.ps1`:

```powershell
$env:PGBIN = 'C:\Program Files\PostgreSQL\17\bin'
```

This is a project-local shell setup and does not change the system globally.

## 3. One-time setup

The setup flow is intentionally separated from everyday startup.

### Step 1: create the project virtual environment

From the project root, run:

```powershell
py -3.12 -m venv .venv
```

This matches the project configuration in `pyproject.toml` and the troubleshooting notes.

### Step 2: load the project environment for this terminal

Run:

```powershell
. .\scripts\env.ps1
```

This script:

- sets `PROJECT_ROOT`
- creates project-local cache directories under `.local`
- sets `PIP_CACHE_DIR`
- sets `npm_config_cache`
- sets `HF_HOME`
- sets `TEMP` and `TMP`
- sets `OLLAMA_MODELS`
- sets `PGBIN`
- prepends the project `.venv` and local tool paths to `PATH`

This is a terminal-local configuration, not a machine-wide installation.

### Step 3: run the project setup script

Run:

```powershell
.\scripts\setup.ps1
```

This script creates the project-local state and initializes the PostgreSQL data directories when missing.

What it does:

- creates `.env` from `.env.example` when `.env` is absent
- creates the Python virtual environment if it is missing
- initializes the project PostgreSQL data directories under `.local`
- leaves project-managed runtime files in local project folders

What it does not do:

- it does not install every dependency for the whole project
- it does not install frontend dependencies automatically
- it does not run the frontend build
- it does not configure Docker or Kubernetes
- it does not start the local runtime

### Step 4: confirm the environment file

The project uses `.env.example` as the template for the actual environment configuration.

The file contains the local runtime configuration, including:

- runtime mode
- database URLs
- auth settings
- observability URLs
- Ollama settings
- detection settings
- vector index settings

The project documentation explicitly says not to commit `.env`.

## 4. Everyday startup

The project uses PowerShell scripts for runtime control. These are the normal startup commands.

### Runtime modes

The project defines the following runtime modes in `scripts/mode.ps1`:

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

This starts the local stack and backend without the local model. It is intended for monitoring and detection without running the LLM.

#### Investigate mode

```powershell
.\scripts\mode.ps1 investigate
```

This starts the full local investigation stack, including the model. The architecture docs warn that this mode can consume more RAM and should only be used when enough free memory is available.

Warning:

- Do not run `investigate` just because the command exists.
- Check free memory first.
- The project docs say the live rehearsal has not been run because memory is insufficient.

#### Status mode

```powershell
.\scripts\mode.ps1 status
```

This shows whether the local stack, backend, and Ollama are running and reports free RAM.

#### Stop mode

```powershell
.\scripts\mode.ps1 stop
```

This stops the project stack, backend, local model, and PostgreSQL processes started by the project.

## 5. Direct script-based startup

The project also exposes individual script actions.

### Start the local stack

```powershell
.\scripts\local-stack.ps1 start
```

This starts the Docker-free local runtime components, including the shop database, supervisor, and Prometheus.

### Start the backend

```powershell
.\scripts\backend.ps1 start
```

This starts the FastAPI backend on `http://127.0.0.1:8000`.

### Start Ollama

```powershell
.\scripts\ollama.ps1 start
```

This starts the portable local LLM process.

### Stop everything started by the project

```powershell
.\scripts\mode.ps1 stop
```

## 6. What is intentionally not included here

This project does not provide a verified real-cluster deployment workflow in the current documentation.

The project docs explicitly state:

- Kubernetes code exists
- it was tested against a fake API server
- no real cluster deployment has been performed
- Docker, WSL2, Minikube, and Hyper-V were not started for validation

Do not treat the Kubernetes manifests as verified production deployment artifacts.

## 7. Safe operating guidance

- Use the smallest runtime mode you need.
- Keep `build` for working and tests.
- Use `monitor` when the LLM is not needed.
- Only use `investigate` when free RAM is adequate.
- Use `status` before running a demonstration or a long analysis.
- Stop the stack when finished.
- Do not run a live rehearsal while RAM is insufficient.

## 8. Verification checklist

Before a demo or a long local analysis, check:

1. the project environment is loaded
2. `.env` exists
3. the PostgreSQL service is running as required by the project
4. the selected runtime mode is appropriate for available RAM
5. the backend is running if needed
6. Ollama is running only when `investigate` is required

## 9. Summary

The project is already implemented and locally runnable in the demonstrated environment, but its documentation and runtime safety requirements are strict. The installation flow is based on the provided PowerShell scripts, not on a generic setup process invented elsewhere.

The safest workflow is:

```powershell
. .\scripts\env.ps1
.\scripts\setup.ps1
.\scripts\mode.ps1 status
```

Then choose only one of the following runtime modes as needed:

```powershell
.\scripts\mode.ps1 build
.\scripts\mode.ps1 monitor
.\scripts\mode.ps1 investigate
```

And stop the project cleanly with:

```powershell
.\scripts\mode.ps1 stop
```

This guide reflects only the current project scripts and the project documentation, and it intentionally avoids claiming a real Kubernetes deployment.
