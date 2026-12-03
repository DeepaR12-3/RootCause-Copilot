"""Prometheus client. The services expose the same metrics on every runtime, so the
PromQL here works unchanged locally and in Kubernetes."""
from dataclasses import asdict, dataclass

import httpx

from app.core.responses import UpstreamUnavailable

QUERIES = {
    "up": "up",
    "cpu_percent": "avg_over_time(service_cpu_percent[1m])",
    "memory_bytes": "service_memory_bytes",
    "memory_limit_bytes": "service_memory_limit_bytes",
    "request_rate": "sum by (service) (rate(http_requests_total[1m]))",
    "error_ratio": (
        'sum by (service) (rate(http_requests_total{status=~"5.."}[1m]))'
        " / sum by (service) (rate(http_requests_total[1m]))"
    ),
    "latency_p95": (
        "histogram_quantile(0.95, sum by (service, le) (rate(http_request_duration_seconds_bucket[1m])))"
    ),
    "db_error_rate": "sum by (service) (rate(db_errors_total[1m]))",
    "upstream_timeout_rate": 'sum by (service) (rate(upstream_errors_total{kind="timeout"}[1m]))',
    "upstream_connection_rate": 'sum by (service) (rate(upstream_errors_total{kind="connection"}[1m]))',
    "upstream_5xx_rate": 'sum by (service) (rate(upstream_errors_total{kind="http_5xx"}[1m]))',
    "upstream_latency_p95": (
        "histogram_quantile(0.95, sum by (service, le) (rate(upstream_request_duration_seconds_bucket[1m])))"
    ),
    # Worst value in the window, because p95 latency also looks back one minute.
    "host_cpu_percent": "max_over_time(host_cpu_percent[1m])",
    "host_memory_available_bytes": "min_over_time(host_memory_available_bytes[1m])",
}

CHARTS = {
    "request_rate": QUERIES["request_rate"],
    "error_ratio": QUERIES["error_ratio"],
    "latency_p95": QUERIES["latency_p95"],
    "cpu_percent": "service_cpu_percent",
    "memory_mb": "service_memory_bytes / 1048576",
}


@dataclass
class ServiceMetrics:
    service: str
    up: float | None = None
    cpu_percent: float | None = None
    memory_bytes: float | None = None
    memory_limit_bytes: float | None = None
    request_rate: float | None = None
    error_ratio: float | None = None
    latency_p95: float | None = None
    db_error_rate: float | None = None
    upstream_timeout_rate: float | None = None
    upstream_connection_rate: float | None = None
    upstream_5xx_rate: float | None = None
    upstream_latency_p95: float | None = None
    host_cpu_percent: float | None = None
    host_memory_available_bytes: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _number(text: str) -> float | None:
    value = float(text)
    return None if value != value or value in (float("inf"), float("-inf")) else value


class PrometheusClient:
    def __init__(self, base_url: str) -> None:
        self.client = httpx.Client(base_url=base_url, timeout=5)

    def _get(self, path: str, params: dict) -> list:
        try:
            response = self.client.get(path, params=params)
            response.raise_for_status()
            return response.json()["data"]["result"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise UpstreamUnavailable("prometheus", str(exc)) from exc

    def is_available(self) -> bool:
        try:
            self._get("/api/v1/query", {"query": "up"})
            return True
        except UpstreamUnavailable:
            return False

    def query(self, promql: str) -> dict[str, float | None]:
        return {
            item["metric"].get("service", "unknown"): _number(item["value"][1])
            for item in self._get("/api/v1/query", {"query": promql})
        }

    def snapshot(self) -> dict[str, ServiceMetrics]:
        result: dict[str, ServiceMetrics] = {}
        for field_name, promql in QUERIES.items():
            for service, value in self.query(promql).items():
                setattr(result.setdefault(service, ServiceMetrics(service)), field_name, value)
        return result

    def chart(self, name: str, minutes: int, step_seconds: int = 15) -> list[dict]:
        """Range query shaped for charting: one row per timestamp, one key per service."""
        import time

        end = time.time()
        series = self._get(
            "/api/v1/query_range",
            {"query": CHARTS[name], "start": end - minutes * 60, "end": end, "step": step_seconds},
        )
        rows: dict[float, dict] = {}
        for item in series:
            service = item["metric"].get("service", "unknown")
            for stamp, value in item["values"]:
                rows.setdefault(stamp, {"time": stamp})[service] = _number(value)
        return [rows[key] for key in sorted(rows)]
