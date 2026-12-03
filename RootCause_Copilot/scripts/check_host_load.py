"""Did the busy-laptop control really stress the machine? A clean result means nothing otherwise.

Reads Prometheus for each control_host_load run: host CPU, and whether p95 latency crossed the alarm
threshold. Writes reports/evaluations/host_load_control.json.
"""
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.session import SessionLocal  # noqa: E402
from app.models import FaultInjectionRun  # noqa: E402

PROMETHEUS = "http://127.0.0.1:9090/api/v1/query_range"
LATENCY = "histogram_quantile(0.95, sum by (service, le) (rate(http_request_duration_seconds_bucket[1m])))"


def series(query: str, start: float, end: float) -> dict[str, list[float]]:
    data = httpx.get(PROMETHEUS, params={"query": query, "start": start, "end": end, "step": 10}, timeout=20).json()["data"]["result"]
    return {i["metric"].get("service", "?"): [float(v) for _, v in i["values"] if v not in ("NaN", "+Inf")] for i in data}


rows = []
with SessionLocal() as db:
    for run in db.query(FaultInjectionRun).filter(FaultInjectionRun.scenario.in_(("control", "control_host_load")), FaultInjectionRun.cleared_at.isnot(None)).order_by(FaultInjectionRun.injected_at):
        start, end = run.injected_at.timestamp(), run.cleared_at.timestamp()
        cpu = series("host_cpu_percent", start, end)
        latency = series(LATENCY, start, end)
        all_cpu = [v for values in cpu.values() for v in values]
        rows.append(
            {
                "scenario": run.scenario,
                "injected_at": run.injected_at.isoformat(),
                "status": run.status,
                "seconds": round(end - start),
                "host_cpu_mean": round(sum(all_cpu) / len(all_cpu), 1) if all_cpu else None,
                "host_cpu_max": max(all_cpu, default=None),
                "peak_p95_latency_s": {k: round(max(v), 3) for k, v in latency.items() if v},
                "services_over_500ms": sorted(k for k, v in latency.items() if v and max(v) > 0.5),
            }
        )
out = ROOT / "reports" / "evaluations" / "host_load_control.json"
out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
print(json.dumps(rows, indent=1))
