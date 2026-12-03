"""Local runtime: runs the sample services as real processes, with Kubernetes-like behaviour.

Docker is not needed. This gives the same behaviours the platform watches for in
Kubernetes: restart with backoff, CrashLoopBackOff, liveness and readiness probes,
memory limits (OOMKilled), events and previous-container logs. The processes and
their failures are real, but this is NOT Kubernetes, and results from it are
always labelled runtime=local.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LOG_DIR = ROOT / ".local" / "logs" / "services"
LOG_DIR.mkdir(parents=True, exist_ok=True)
PORT = int(os.environ.get("SUPERVISOR_PORT", "7000"))
PG_BIN = Path(os.environ.get("PGBIN", r"C:\Program Files\PostgreSQL\17\bin"))
SHOP_DB_PORT = 5434


def now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class Service:
    name: str
    port: int | None
    command: list[str]
    memory_limit_mb: int = 180
    replicas: int = 1
    env_overrides: dict[str, str] = field(default_factory=dict)
    process: subprocess.Popen | None = None
    log_handle: object = None
    status: str = "Pending"
    ready: bool = False
    restart_count: int = 0
    consecutive_failures: int = 0
    backoff_until: float = 0.0
    started_at: float = 0.0
    started_iso: str | None = None
    last_exit: dict | None = None
    liveness_failures: int = 0
    next_probe: float = 0.0
    pending_reason: str | None = None


def uvicorn(module: str, port: int) -> list[str]:
    return [sys.executable, "-m", "uvicorn", f"{module}.app:app", "--host", "127.0.0.1",
            "--port", str(port), "--log-level", "warning", "--no-access-log"]


SERVICES = {
    "storefront": Service("storefront", 8101, uvicorn("storefront", 8101)),
    "inventory": Service("inventory", 8102, uvicorn("inventory", 8102)),
    "payment": Service("payment", 8103, uvicorn("payment", 8103)),
    "traffic-generator": Service("traffic-generator", None, [sys.executable, "traffic.py"], memory_limit_mb=60),
}
events: deque[dict] = deque(maxlen=500)
lock = threading.RLock()


def event(service: str, kind: str, reason: str, message: str) -> None:
    events.append({"time": now(), "service": service, "type": kind, "reason": reason, "message": message})


def process_rss(pid: int) -> int:
    """Memory of a process and its children. A venv python.exe is a launcher with the real
    interpreter as its child, so the parent alone would report only a few MB."""
    try:
        parent = psutil.Process(pid)
        return sum(p.memory_info().rss for p in [parent, *parent.children(recursive=True)])
    except psutil.Error:
        return 0


def start(service: Service) -> None:
    current = LOG_DIR / f"{service.name}.log"
    if current.exists():
        current.replace(LOG_DIR / f"{service.name}.previous.log")
    service.log_handle = open(current, "w", encoding="utf-8")
    env = {**os.environ, "FAULTS_ENABLED": "true", "MEMORY_LIMIT_MB": str(service.memory_limit_mb),
           "PYTHONUNBUFFERED": "1", "PYTHONPATH": str(HERE), **service.env_overrides}
    service.process = subprocess.Popen(
        service.command, cwd=HERE, env=env, stdout=service.log_handle, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    service.status, service.ready = "Running", service.port is None
    service.started_at, service.started_iso = time.time(), now()
    service.liveness_failures = 0
    service.next_probe = time.time() + 6  # like initialDelaySeconds
    service.pending_reason = None
    event(service.name, "Normal", "Started", f"Started process {service.process.pid}")


def stop_process(service: Service) -> None:
    process = service.process
    if process and process.poll() is None:
        try:
            children = psutil.Process(process.pid).children(recursive=True)
        except psutil.Error:
            children = []
        process.kill()
        for child in children:
            try:
                child.kill()
            except psutil.Error:
                pass
        process.wait(timeout=10)
    if service.log_handle:
        service.log_handle.close()
        service.log_handle = None
    service.process = None


def record_exit(service: Service, code: int, reason: str) -> None:
    finished = now()
    service.last_exit = {"exit_code": code, "reason": reason, "started_at": service.started_iso, "finished_at": finished}
    ran_for = time.time() - service.started_at
    service.consecutive_failures = 1 if ran_for > 60 else service.consecutive_failures + 1
    service.restart_count += 1
    delay = min(5 * 2 ** (service.consecutive_failures - 1), 40)
    service.backoff_until = time.time() + delay
    service.ready = False
    service.status = "CrashLoopBackOff" if service.consecutive_failures >= 2 else "Restarting"
    event(service.name, "Warning", "BackOff" if service.consecutive_failures >= 2 else reason,
          f"Container exited with code {code} ({reason}); restarting in {delay}s")


def probe(service: Service) -> None:
    def get(path: str) -> int:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{service.port}{path}", timeout=2) as response:
                return response.status
        except urllib.error.HTTPError as exc:
            return exc.code
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            return 0

    if get("/health") == 200:
        service.liveness_failures = 0
    else:
        service.liveness_failures += 1
        event(service.name, "Warning", "Unhealthy", "Liveness probe failed")
        if service.liveness_failures >= 3:
            event(service.name, "Warning", "Killing", "Liveness probe failed 3 times; restarting")
            stop_process(service)
            record_exit(service, 137, "LivenessFailed")
            return
    code = get("/ready")
    ready = code == 200
    if ready != service.ready:
        if not ready:
            event(service.name, "Warning", "Unhealthy", f"Readiness probe failed: HTTP status {code}")
        else:
            event(service.name, "Normal", "Ready", "Readiness probe succeeded")
    service.ready = ready


def tick() -> None:
    current = time.time()
    with lock:
        for service in SERVICES.values():
            if service.replicas == 0:
                if service.process:
                    stop_process(service)
                service.status, service.ready = "ScaledToZero", False
                continue
            if service.process is None:
                if current >= service.backoff_until:
                    start(service)
                continue
            code = service.process.poll()
            if code is not None:
                stop_process(service)
                record_exit(service, code, "Error" if code else "Completed")
                continue
            rss = process_rss(service.process.pid)
            if rss > service.memory_limit_mb * 1024 * 1024:
                event(service.name, "Warning", "OOMKilling",
                      f"Memory {rss // 1048576} MiB exceeded limit {service.memory_limit_mb} MiB; container killed")
                stop_process(service)
                record_exit(service, 137, "OOMKilled")
                continue
            if time.time() - service.started_at > 60:
                service.consecutive_failures = 0
            if service.port and current >= service.next_probe:
                service.next_probe = current + 5
                probe(service)


def database_up() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", SHOP_DB_PORT), timeout=1):
            return True
    except OSError:
        return False


def database_action(action: str) -> dict:
    data = ROOT / ".local" / "pgdata-shop"
    log = ROOT / ".local" / "logs" / "pgdata-shop.log"
    if action == "stop":
        command = [str(PG_BIN / "pg_ctl.exe"), "-D", str(data), "-m", "fast", "-w", "-t", "30", "stop"]
    else:
        command = [str(PG_BIN / "pg_ctl.exe"), "-D", str(data), "-l", str(log), "-w", "-t", "30", "start"]
    # No captured output: the server inherits pipes from pg_ctl and would keep them open forever.
    done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45, check=False)
    if done.returncode == 0:
        event("shop-db", "Warning" if action == "stop" else "Normal",
              "Killing" if action == "stop" else "Started",
              "Database process stopped" if action == "stop" else "Database process started")
    return {"ok": done.returncode == 0, "exit_code": done.returncode}


host_load_processes: list[subprocess.Popen] = []
HOST_LOAD_CODE = "import time\nend = time.time() + 300\nwhile time.time() < end:\n    sum(i * i for i in range(20000))\n"


def host_load(enabled: bool) -> dict:
    """Busy the whole machine from outside the services, like a compile job would.
    Used by a control experiment: the services are healthy, the laptop is just slow.
    The burners exit by themselves after five minutes even if nobody stops them."""
    for process in host_load_processes:
        if process.poll() is None:
            process.kill()
    host_load_processes.clear()
    if enabled:
        for _ in range(psutil.cpu_count() or 2):
            host_load_processes.append(subprocess.Popen(
                [sys.executable, "-c", HOST_LOAD_CODE], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            ))
    return {"ok": True, "burners": len(host_load_processes)}


def state() -> dict:
    with lock:
        pods = []
        for service in SERVICES.values():
            rss = process_rss(service.process.pid) if service.process else None
            pods.append({
                "name": service.name, "service": service.name, "status": service.status,
                "ready": service.ready, "restart_count": service.restart_count,
                "last_exit": service.last_exit, "started_at": service.started_iso,
                "replicas": service.replicas, "ready_replicas": 1 if service.ready else 0,
                "memory_bytes": rss, "memory_limit_mb": service.memory_limit_mb,
                "reason": service.pending_reason,
            })
        up = database_up()
        pods.append({
            "name": "shop-db", "service": "shop-db", "status": "Running" if up else "Stopped", "ready": up,
            "restart_count": 0, "last_exit": None, "started_at": None, "replicas": 1,
            "ready_replicas": 1 if up else 0, "memory_bytes": None, "memory_limit_mb": None, "reason": None,
        })
        return {"pods": pods, "events": list(events), "time": now()}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:
        pass

    def reply(self, body: dict | str, status: int = 200) -> None:
        payload = (json.dumps(body) if isinstance(body, dict) else body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json" if isinstance(body, dict) else "text/plain")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        parts = url.path.strip("/").split("/")
        if parts == ["state"]:
            return self.reply(state())
        if len(parts) == 2 and parts[0] == "logs" and parts[1] in SERVICES:
            query = parse_qs(url.query)
            previous = query.get("previous", ["0"])[0] == "1"
            tail = int(query.get("tail", ["200"])[0])
            suffix = ".previous.log" if previous else ".log"
            path = LOG_DIR / f"{parts[1]}{suffix}"
            text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
            return self.reply("\n".join(text.splitlines()[-tail:]))
        return self.reply({"error": "not found"}, 404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}") if length else {}
        parts = self.path.strip("/").split("/")
        if parts[:2] == ["actions", "database"] and len(parts) == 3 and parts[2] in ("stop", "start"):
            return self.reply(database_action(parts[2]))
        if parts[:2] == ["actions", "host-load"] and len(parts) == 3 and parts[2] in ("start", "stop"):
            return self.reply(host_load(parts[2] == "start"))
        if len(parts) != 3 or parts[0] != "actions" or parts[2] not in SERVICES:
            return self.reply({"error": "not found"}, 404)
        action, service = parts[1], SERVICES[parts[2]]
        with lock:
            if action == "kill":
                # An external termination, like a deleted pod: one restart, no crash loop.
                if service.process:
                    event(service.name, "Warning", "Killing", "Container terminated by external signal")
                    stop_process(service)
                    record_exit(service, 137, "Terminated")
                    service.backoff_until = time.time() + 2
            elif action == "restart":
                event(service.name, "Normal", "Killing", "Restart requested")
                stop_process(service)
                service.backoff_until = 0.0
                service.consecutive_failures = 0
                service.restart_count += 1
            elif action == "scale":
                try:
                    requested = int(body.get("replicas", 1))
                except (TypeError, ValueError):
                    return self.reply({"ok": False, "error": "replicas must be an integer"}, 400)
                if requested != 1:
                    return self.reply({"ok": False, "error": f"Unsupported replica count {requested}; local runtime supports only 1 replica"}, 400)
                service.replicas = requested
                event(service.name, "Normal", "ScalingReplicaSet", f"Scaled to {service.replicas}")
            elif action == "env":
                service.env_overrides = {str(k): str(v) for k, v in body.get("env", {}).items()}
                stop_process(service)
                service.backoff_until = 0.0
                service.consecutive_failures = 0
                event(service.name, "Normal", "RolloutRestart", "Configuration changed; restarting")
            else:
                return self.reply({"error": "unknown action"}, 404)
        return self.reply({"ok": True})


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    signal.signal(signal.SIGINT, lambda *_: stopping.set())
    print(f"supervisor listening on 127.0.0.1:{PORT}", flush=True)
    while not stopping.wait(2):
        tick()
    host_load(False)
    with lock:
        for service in SERVICES.values():
            stop_process(service)


if __name__ == "__main__":
    main()
