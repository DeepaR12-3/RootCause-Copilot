"""Detection rules: a pure function from observed state to signals. No I/O, so it is easy to test."""
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

from app.collectors.base import ClusterEvent, DeploymentInfo, PodInfo
from app.collectors.metrics import ServiceMetrics

IGNORED_SERVICES = {"traffic-generator"}
RECENT_EXIT = timedelta(seconds=120)

# Most specific first: the highest-priority signal names the incident.
SIGNAL_PRIORITY = [
    "oom_killed",
    "image_pull_failure",
    "scheduling_failure",
    "rollout_failure",
    "crash_loop",
    "db_connection_failure",
    "service_unavailable",
    "readiness_failure",
    "restart_spike",
    "http_5xx_spike",
    "service_connectivity_failure",
    "high_memory",
    "high_cpu",
    "high_latency",
]

TITLES = {
    "oom_killed": "Container OOMKilled",
    "image_pull_failure": "Image pull failure",
    "scheduling_failure": "Pod cannot be scheduled",
    "rollout_failure": "Deployment rollout failed",
    "crash_loop": "CrashLoopBackOff",
    "db_connection_failure": "Database connection failures",
    "service_unavailable": "Service unavailable",
    "readiness_failure": "Readiness probe failing",
    "restart_spike": "Container restart spike",
    "http_5xx_spike": "HTTP 5xx error spike",
    "service_connectivity_failure": "Service connectivity failures",
    "high_memory": "High memory usage",
    "high_cpu": "High CPU usage",
    "high_latency": "High response latency",
}

CRITICAL = {
    "oom_killed", "crash_loop", "image_pull_failure", "scheduling_failure", "rollout_failure",
    "db_connection_failure", "service_unavailable",
}

# Errors per second, about 6 failures a minute. Measured: a lone timeout on a busy laptop read 0.02;
# a stopped database read 0.18 and 0.22 at first signal. Based on those 4 incidents only.
DB_ERROR_RATE_MIN = 0.1


@dataclass(frozen=True)
class Thresholds:
    cpu_percent: float = 70.0
    memory_percent: float = 85.0
    error_ratio: float = 0.2
    latency_seconds: float = 0.5
    restart_delta: int = 1
    host_cpu_percent: float = 90.0
    host_memory_min_mb: float = 200.0


@dataclass
class Signal:
    type: str
    service: str
    severity: str
    message: str
    value: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def host_pressure(metrics: dict[str, ServiceMetrics], thresholds: Thresholds) -> str | None:
    """Why the whole machine is too busy for service latency to mean anything, if it is."""
    cpu = max((m.host_cpu_percent for m in metrics.values() if m.host_cpu_percent is not None), default=None)
    memory = min((m.host_memory_available_bytes for m in metrics.values() if m.host_memory_available_bytes is not None), default=None)
    if cpu is not None and cpu >= thresholds.host_cpu_percent:
        return f"host CPU reached {cpu:.0f}%"
    if memory is not None and memory / 1048576 < thresholds.host_memory_min_mb:
        return f"host has only {memory / 1048576:.0f} MB memory available"
    return None


def _signal(kind: str, service: str, message: str, value: float | None = None) -> Signal:
    return Signal(kind, service, "critical" if kind in CRITICAL else "warning", message, value)


def _recent(iso_time: str | None, now: datetime) -> bool:
    if not iso_time:
        return False
    try:
        return now - datetime.fromisoformat(iso_time.replace("Z", "+00:00")) < RECENT_EXIT
    except ValueError:
        return False


def _pod_signals(pod: PodInfo, previous_restarts: dict[str, int], thresholds: Thresholds, now: datetime) -> list[Signal]:
    signals: list[Signal] = []
    service = pod.service
    if pod.status == "CrashLoopBackOff":
        signals.append(_signal("crash_loop", service, f"{pod.name} is in CrashLoopBackOff", pod.restart_count))
    if pod.status in ("ImagePullBackOff", "ErrImagePull"):
        signals.append(_signal("image_pull_failure", service, f"{pod.name}: {pod.status}"))
    if pod.last_exit and pod.last_exit.get("reason") == "OOMKilled" and _recent(pod.last_exit.get("finished_at"), now):
        signals.append(_signal("oom_killed", service, f"{pod.name} was OOMKilled"))
    if pod.status in ("Stopped", "ScaledToZero"):
        signals.append(_signal("service_unavailable", service, f"{pod.name} is {pod.status}"))
    if pod.status == "Running" and not pod.ready:
        signals.append(_signal("readiness_failure", service, f"{pod.name} is running but not ready"))
    baseline = previous_restarts.get(pod.name)
    if baseline is not None and pod.restart_count - baseline >= thresholds.restart_delta:
        delta = pod.restart_count - baseline
        signals.append(_signal("restart_spike", service, f"{pod.name} restarted {delta} time(s)", delta))
    return signals


def _metric_signals(metric: ServiceMetrics, thresholds: Thresholds) -> list[Signal]:
    signals: list[Signal] = []
    service = metric.service
    if metric.up == 0:
        signals.append(_signal("service_unavailable", service, f"{service} metrics target is down"))
    if metric.cpu_percent is not None and metric.cpu_percent > thresholds.cpu_percent:
        signals.append(_signal("high_cpu", service, f"{service} CPU at {metric.cpu_percent:.0f}% of one core", metric.cpu_percent))
    if metric.memory_bytes and metric.memory_limit_bytes:
        percent = 100 * metric.memory_bytes / metric.memory_limit_bytes
        if percent > thresholds.memory_percent:
            signals.append(_signal("high_memory", service, f"{service} memory at {percent:.0f}% of its limit", percent))
    if metric.error_ratio is not None and metric.error_ratio > thresholds.error_ratio and (metric.request_rate or 0) > 0.05:
        signals.append(_signal("http_5xx_spike", service, f"{service} 5xx ratio {metric.error_ratio:.0%}", metric.error_ratio))
    slowest = max(metric.latency_p95 or 0, metric.upstream_latency_p95 or 0)
    if slowest > thresholds.latency_seconds:
        signals.append(_signal("high_latency", service, f"{service} p95 latency {slowest:.2f}s", slowest))
    if (metric.db_error_rate or 0) >= DB_ERROR_RATE_MIN:
        signals.append(_signal("db_connection_failure", service, f"{service} is failing to reach its database", metric.db_error_rate))
    if (metric.upstream_timeout_rate or 0) > 0 or (metric.upstream_connection_rate or 0) > 0:
        rate = (metric.upstream_timeout_rate or 0) + (metric.upstream_connection_rate or 0)
        signals.append(_signal("service_connectivity_failure", service, f"{service} upstream calls are failing", rate))
    return signals


def evaluate(
    pods: list[PodInfo],
    deployments: list[DeploymentInfo],
    events: list[ClusterEvent],
    metrics: dict[str, ServiceMetrics],
    previous_restarts: dict[str, int],
    thresholds: Thresholds,
    now: datetime | None = None,
) -> list[Signal]:
    now = now or datetime.now(UTC)
    signals: list[Signal] = []
    for pod in pods:
        if pod.service in IGNORED_SERVICES:
            continue
        signals.extend(_pod_signals(pod, previous_restarts, thresholds, now))
    for event in events:
        if event.reason == "FailedScheduling" and _recent(event.time, now):
            signals.append(_signal("scheduling_failure", event.service, event.message))
    for deployment in deployments:
        for condition in deployment.conditions:
            if condition.get("reason") == "ProgressDeadlineExceeded":
                signals.append(_signal("rollout_failure", deployment.name, condition.get("message") or "Rollout stalled"))
    for metric in metrics.values():
        if metric.service not in IGNORED_SERVICES:
            signals.extend(_metric_signals(metric, thresholds))
    return signals
