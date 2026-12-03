# Troubleshooting

Entries marked **Hit during the build** are real problems met while building this project. Use the fix shown, or use them as interview stories about debugging.

## Setup

### `python` runs the wrong Python
**Hit during the build.** `python` on this laptop's PATH is the MSYS2 build, which doesn't get wheels for packages such as `onnxruntime`.
**Fix:** Dot-source `scripts\env.ps1` in each terminal, which puts the project's `.venv` first on the PATH. To create the venv, use `py -3.12 -m venv .venv`.

### Alembic says `No module named 'app'`
**Hit during the build.** Alembic's `prepend_sys_path` setting splits its value on spaces, and the project path, `RootCause Copilot`, contains one.
**Fix:** Already handled: `backend/alembic/env.py` sets the path itself.

### A command that starts PostgreSQL never returns
**Hit during the build.** `pg_ctl start` leaves the server holding the pipes it inherited, so anything reading them, even `| Out-Null` or Python's `capture_output=True`, waits forever.
**Fix:** Already handled: `scripts/pg.ps1` and the supervisor don't attach pipes to `pg_ctl`. Don't pipe its output in your own commands.

### `ollama pull` says `could not locate ollama app`
**Hit during the build.** The server hadn't finished starting. With the portable copy, the command looks for a desktop app to launch and fails.
**Fix:** Run `.\scripts\ollama.ps1 start`, wait a few seconds, and try again.

### pytest fails with `environment variable is longer than 32767 characters`
**Hit during the build.** pytest copies the test's ID into an environment variable, and a parametrized 500 KB string became part of the ID.
**Fix:** Give large parameters short names with `ids=[...]`.

## Storage

### C: free space drops though nothing was installed there
**Hit during the build.** C: fell from 9.2 to 8.3 GB while all project files were on D:. Windows had grown its automatically managed page file from about 8.5 to 9.4 GB because memory was short.
**Fix:** Close unused programs, and use the runtime modes. Moving or resizing the page file is a Windows system setting, so decide on that yourself.

### Docker's data is still on C:
Docker's data, about 16.7 GB, lives in `C:\Users\ADMIN\AppData\Local\Docker\wsl\disk\docker_data.vhdx`. Moving it is a separate step that needs your approval. Old tutorials using `wsl --export docker-desktop-data` don't apply to this install, because no such distro exists.

## Running the application

### The sample services show about 3 MB of memory
**Hit during the build.** A venv's `python.exe` is a small launcher, with the real interpreter as its child process. Measuring only the launcher also meant memory limits would never trigger.
**Fix:** Already handled: the supervisor adds up the process and its children.

### Inventory crashes once at startup
**Hit during the build.** `duplicate key value violates unique constraint "pg_type_typname_nsp_index"`. Inventory and payment both ran `CREATE TABLE IF NOT EXISTS` at the same moment, and that statement isn't safe to run concurrently in PostgreSQL.
**Fix:** Already handled: table creation takes a PostgreSQL advisory lock first.

### The dashboard shows "supervisor" or "prometheus" errors
The local stack isn't running. Check with `.\scripts\mode.ps1 status`, and start it with `.\scripts\mode.ps1 monitor`.

### An incident appears with no fault running
**Hit during the build.** Heavy work on the laptop can make a request fail. Two critical incidents opened this way during a browser test, from one database timeout at 0.02 errors/s. The cause was likely load, though this wasn't proven.
**Fix:** Partly handled: the database signal now needs at least 0.1 errors/s, so a stray failure no longer raises it. Upstream failures can still open a warning. Check the ranked causes: `host_resource_pressure` first points to the laptop, not the application. Avoid heavy work just before a demonstration.

### Evaluation shows "Internal server error" just after an analysis
**Hit during the build.** The page calls two endpoints at once, and both tried to save the same new score, which broke a unique constraint.
**Fix:** Already handled: `sync_scores` skips a score another request has just saved.

### A script gets `fetch failed` or `UND_ERR_SOCKET` during AI analysis
**Hit during the build.** One request dropped during analysis in the rehearsals, and the backend kept working. The cause is unconfirmed.
**Fix:** `scripts/rehearse_demo.mjs` retries read requests and records each retry.

### Status checks take over 2 seconds while Ollama is stopped
**Hit during the build.** Windows retries a refused connection for about 2 seconds, even on 127.0.0.1, so "Loading…" stayed on screen.
**Fix:** Already handled: the status check gives up connecting after 0.5 s. If Ollama is too slow to accept a connection under heavy load, it can briefly show as stopped.

### Everything is very slow
Check free memory with `.\scripts\mode.ps1 status`. Below about 500 MB, Windows is paging heavily. Close VS Code and browser tabs for demos and long experiments, and use `monitor` mode unless you need the LLM.

## AI analysis

### Analysis reports `Ollama request failed`
Ollama isn't running, so combined mode falls back to the rule result and says so. Start it with `.\scripts\mode.ps1 investigate`.

### No documents are retrieved
Run `python scripts\ingest_knowledge.py`. If it fails, the embedding model is missing: run `python scripts\download_tools.py embedding`.

### `Model output cut off at the output token limit`
**Hit during the build.** The model wrote more than `LLM_NUM_PREDICT` tokens, so its JSON ended mid-way. Raising the limit from 350 to 600 fixed most cases. On some incidents `llama3.2:1b` keeps generating anyway, and a higher limit only costs time. Combined mode falls back to the rule result and says so.

### Memory benchmark shows only 0.03 GB
**Hit during the build.** Ollama runs the model in a child process named `llama-server.exe`. Measuring only `ollama.exe` misses it. `scripts/benchmark_llm.py` now counts both.

### A model's output is rejected though it looks reasonable
**Hit during the build.** `qwen2.5:1.5b` often cites evidence with something other than an ID. The validator can't confirm such a citation, so it rejects it, and with no valid citation the hypothesis is dropped. This is intended. A valid evidence ID placed in the `documents` field is also rejected there, even if the same ID is accepted as evidence, so one ID can appear as both accepted and rejected.

### `Server disconnected without sending a response` from a script
**Hit during the build.** Likely cause: polling every 5 s reused a connection just as the web server closed it after 5 s idle. This wasn't confirmed. `run_evaluation.py` now opens a new connection per request and retries GET requests, never POST.

### An uploaded document was quarantined
It contained text that looks like instructions to an AI, such as "ignore previous instructions". Quarantined documents are stored but never retrieved. Reword it if it's a false match.

## Kubernetes

### `Refusing kube context`
This is the safety check working. The backend and fault lab accept only the `rootcause` context, which protects your `minikube` and `devops-multinode` profiles.
