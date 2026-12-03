"""Follow a running fault-lab batch without affecting it. Polling only; it can't stop or change anything.

Prints one line per finished experiment and per connection problem, and exits when the batch ends.
Also appends each line, with free memory, to reports/evaluations/experiment-progress.log.
"""
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000/api/v1"
LOG = ROOT / "reports" / "evaluations" / "experiment-progress.log"
POLL_SECONDS = 15
GIVE_UP_AFTER = 300  # Seconds of continuous failure before reporting the backend as lost.


def emit(text: str) -> None:
    line = f"{datetime.now(UTC):%H:%M:%S}Z free_ram={psutil.virtual_memory().available / 1e9:.2f}GB {text}"
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    print(line, flush=True)


def login() -> dict:
    values = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if "=" in line and not line.startswith("#"))
    response = httpx.post(f"{BASE}/auth/login", data={"username": values.get("ADMIN_USERNAME", "admin"), "password": values["ADMIN_PASSWORD"]}, timeout=30)
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def main() -> int:
    headers = None
    seen: set[str] = set()
    first_pass = True
    failing_since = None
    while True:
        try:
            headers = headers or login()
            status = httpx.get(f"{BASE}/faults/status", headers=headers, timeout=30).json()["data"]
            runs = httpx.get(f"{BASE}/faults/runs", params={"limit": 30}, headers=headers, timeout=30).json()["data"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            failing_since = failing_since or time.monotonic()
            emit(f"POLL_ERROR {type(exc).__name__}: {exc}")
            if time.monotonic() - failing_since > GIVE_UP_AFTER:
                emit("BACKEND_LOST no answer for 5 minutes; the batch state is unknown")
                return 2
            time.sleep(POLL_SECONDS)
            continue
        failing_since = None
        for run in reversed(runs):
            finished = run["status"] != "running"
            if finished and run["id"] not in seen:
                seen.add(run["id"])
                if not first_pass:
                    emit(f"RUN scenario={run['scenario']} status={run['status']} delay_s={run['detection_delay_s']} notes={run['notes']}")
        if first_pass:
            emit(f"WATCHING {len(seen)} runs already finished; at {status.get('index')}/{status.get('total')} {status.get('current')}")
            first_pass = False
        if not status.get("running"):
            emit(f"BATCH_FINISHED {status}")
            return 0
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
