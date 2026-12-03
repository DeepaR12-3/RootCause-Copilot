"""Rule-based diagnosis: deterministic candidates, each tied to the evidence that triggered it.

A rule reads evidence only. It cannot see the fault lab or the expected answer.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.collectors.base import dependencies_of
from app.models import IncidentEvidence

RULES_VERSION = "rules-v2"
RECENT = timedelta(minutes=2)  # Same as the evidence window; older exits belong to earlier failures.
MIN_WEIGHT = 50  # Below this, a candidate is only a guess, and "undetermined" is the honest answer.
HOST_CPU_BUSY = 90.0
HOST_MEMORY_LOW = 200 * 1048576


@dataclass
class Candidate:
    cause: str
    title: str
    explanation: str
    weight: int
    supporting: list = field(default_factory=list)
    conflicting: list = field(default_factory=list)
    origin: str = "rules"
    decisive: bool = False  # True when the evidence states the cause directly, e.g. an OOMKilled exit.


def _unique(items: list) -> list:
    seen, result = set(), []
    for item in items:
        if item.id not in seen:
            seen.add(item.id)
            result.append(item)
    return result


class EvidenceView:
    """Small query helpers over one incident's frozen evidence."""

    def __init__(self, evidence: list[IncidentEvidence], detected_at: datetime) -> None:
        self.items = evidence
        self.detected_at = detected_at

    def of_type(self, evidence_type: str, service: str | None = None) -> list:
        return [
            e for e in self.items
            if e.evidence_type == evidence_type and (service is None or e.service_name == service)
        ]

    def logs_matching(self, pattern: str) -> list:
        regex = re.compile(pattern, re.IGNORECASE)
        return [e for e in self.of_type("error_logs") if regex.search(e.content)]

    def events(self, reason_pattern: str = ".*", message_pattern: str = ".*") -> list:
        reason, message = re.compile(reason_pattern, re.IGNORECASE), re.compile(message_pattern, re.IGNORECASE)
        return [
            e for e in self.of_type("event")
            if reason.search(e.extra.get("reason", "")) and message.search(e.extra.get("message", ""))
        ]

    def recent_exit_pods(self, reason: str | None = None) -> list:
        result = []
        for pod in self.of_type("pod_status"):
            last_exit = pod.extra.get("last_exit")
            if not last_exit or (reason and last_exit.get("reason") != reason):
                continue
            finished = last_exit.get("finished_at")
            try:
                when = datetime.fromisoformat(finished.replace("Z", "+00:00"))
            except (AttributeError, ValueError):
                continue
            if abs(self.detected_at - when) <= RECENT:
                result.append(pod)
        return result

    def pods_with_status(self, *statuses: str) -> list:
        return [p for p in self.of_type("pod_status") if p.extra.get("status") in statuses]

    def not_ready_running_pods(self) -> list:
        return [p for p in self.of_type("pod_status") if p.extra.get("status") == "Running" and not p.extra.get("ready")]

    def metrics(self, predicate) -> list:
        return [m for m in self.of_type("metric_snapshot") if predicate(m.extra)]

    def metric(self, service: str) -> dict:
        found = self.of_type("metric_snapshot", service)
        return found[0].extra if found else {}


def _memory(view: EvidenceView) -> Candidate | None:
    pods = view.recent_exit_pods("OOMKilled")
    events = view.events("OOM")
    if not pods and not events:
        return None
    service = (pods or events)[0].service_name
    high = view.metrics(lambda m: m.get("memory_limit_bytes") and m.get("memory_bytes", 0) / m["memory_limit_bytes"] > 0.8)
    return Candidate(
        "memory_exhaustion", f"{service} exceeded its memory limit",
        f"{service} was killed for exceeding its memory limit, so it restarted and lost in-flight work.",
        100, _unique(pods + events + high), decisive=bool(pods),
    )


def _invalid_config(view: EvidenceView) -> Candidate | None:
    logs = view.logs_matching(r"invalid configuration|configuration error|config.*(invalid|not an integer)")
    if not logs:
        return None
    service = logs[0].service_name
    pods = view.pods_with_status("CrashLoopBackOff", "Restarting") + view.recent_exit_pods()
    return Candidate(
        "invalid_config", f"{service} has an invalid configuration value",
        f"{service} logs a configuration error at startup and exits, so restarting alone will not fix it.",
        96, _unique(logs + [p for p in pods if p.service_name == service]), decisive=True,
    )


def _app_crash(view: EvidenceView) -> Candidate | None:
    pods = view.pods_with_status("CrashLoopBackOff")
    pods += [p for p in view.recent_exit_pods("Error")]
    if not pods:
        return None
    service = pods[0].service_name
    logs = [e for e in view.logs_matching(r"Traceback|RuntimeError|unrecoverable|fatal|panic") if e.service_name == service]
    events = [e for e in view.events("BackOff|Error") if e.service_name == service]
    return Candidate(
        "app_crash", f"{service} process keeps crashing",
        f"{service} exits with an error soon after starting, and Kubernetes-style backoff delays each restart.",
        82 if logs else 60, _unique(pods + logs + events),
    )


def _terminated(view: EvidenceView) -> Candidate | None:
    pods = view.recent_exit_pods("Terminated")
    events = view.events("Killing", "external|terminated|Stopping container")
    if not pods and not events:
        return None
    service = (pods or events)[0].service_name
    conflicting = view.pods_with_status("CrashLoopBackOff")
    return Candidate(
        "pod_terminated", f"{service} container was terminated externally",
        f"{service} was stopped from outside, not by its own error, and restarted once.",
        88, _unique(pods + events), _unique(conflicting), decisive=bool(pods),
    )


def _database(view: EvidenceView) -> Candidate | None:
    logs = view.logs_matching(r"database connection failed|connection refused.*5432|could not connect to server")
    metrics = view.metrics(lambda m: (m.get("db_error_rate") or 0) > 0)
    down = [p for p in view.of_type("pod_status", "shop-db") if not p.extra.get("ready")]
    if not logs and not metrics and not down:
        return None
    conflicting = [p for p in view.of_type("pod_status", "shop-db") if p.extra.get("ready")]
    return Candidate(
        "db_unavailable", "The shop database is unavailable",
        "Services that depend on the database report failed connections; their errors and any "
        "storefront failures follow from that.",
        100 if down else 72, _unique(down + logs + metrics), _unique(conflicting), decisive=bool(down),
    )


def _busy_host(view: EvidenceView) -> list:
    def busy(metric: dict) -> bool:
        memory = metric.get("host_memory_available_bytes")
        return (metric.get("host_cpu_percent") or 0) >= HOST_CPU_BUSY or (memory is not None and memory < HOST_MEMORY_LOW)

    return view.metrics(busy)


def _host_pressure(view: EvidenceView) -> Candidate | None:
    busy = _busy_host(view)
    if not busy:
        return None
    slow = view.metrics(lambda m: (m.get("latency_p95") or 0) > 0.3 or (m.get("upstream_latency_p95") or 0) > 0.3)
    return Candidate(
        "host_resource_pressure", "The host machine is short of CPU or memory",
        "The whole machine was busy when this was observed, so services can be slow without being faulty. "
        "Look for what else is using the machine before changing the services.",
        75, _unique(busy + slow),
    )


def _cpu(view: EvidenceView) -> Candidate | None:
    high = view.metrics(lambda m: (m.get("cpu_percent") or 0) > 60)
    if not high:
        return None
    service = high[0].service_name
    return Candidate(
        "cpu_saturation", f"{service} is CPU saturated",
        f"{service} is using most of a CPU core, which slows every request it handles.",
        80, high,
    )


def _dependent_healthy(view: EvidenceView, service: str) -> tuple[list, list]:
    """Split a service's direct dependencies into healthy and unhealthy pod evidence."""
    healthy, unhealthy = [], []
    deps = dependencies_of(service)
    recently_restarted = {pod.id for pod in view.recent_exit_pods()}
    for pod in view.of_type("pod_status"):
        if pod.service_name in deps:
            # A dependency that just restarted looks ready now, but it explains timeouts seen a moment ago.
            (healthy if pod.extra.get("ready") and pod.id not in recently_restarted else unhealthy).append(pod)
    return healthy, unhealthy


def _packet_loss(view: EvidenceView) -> Candidate | None:
    metrics = view.metrics(lambda m: (m.get("upstream_timeout_rate") or 0) > 0)
    if not metrics:
        return None
    service = metrics[0].service_name
    healthy, unhealthy = _dependent_healthy(view, service)
    logs = [e for e in view.logs_matching(r"timed out") if e.service_name == service]
    return Candidate(
        "packet_loss", f"Requests from {service} are intermittently lost",
        f"{service} sees timeouts on some upstream calls while the upstream services stay healthy, "
        "which points at the network path, not the services.",
        78 if not unhealthy else 40, _unique(metrics + logs + healthy), _unique(unhealthy + _busy_host(view)),
    )


def _latency(view: EvidenceView) -> Candidate | None:
    metrics = view.metrics(lambda m: (m.get("upstream_latency_p95") or 0) > 0.4)
    if not metrics:
        return None
    service = metrics[0].service_name
    deps = dependencies_of(service)
    slow_deps = [m for m in view.of_type("metric_snapshot") if m.service_name in deps and (m.extra.get("latency_p95") or 0) > 0.3]
    timeouts = view.metrics(lambda m: (m.get("upstream_timeout_rate") or 0) > 0)
    _, unhealthy = _dependent_healthy(view, service)
    busy = _busy_host(view)
    # Each of these offers a better explanation for slow upstream calls than the network.
    against = _unique(slow_deps + unhealthy + busy)
    return Candidate(
        "network_latency", f"Slow network between {service} and its upstreams",
        f"{service} waits a long time for upstream calls while the upstream services answer quickly "
        "themselves, so the delay sits between them.",
        76 if not against else 35, metrics, _unique(against + timeouts),
    )


def _application_error(view: EvidenceView) -> Candidate | None:
    metrics = view.metrics(lambda m: (m.get("error_ratio") or 0) > 0.05)
    logs = view.logs_matching(r"unhandled exception|KeyError|TypeError|ValueError")
    if not logs or not metrics:
        return None
    service = logs[0].service_name
    db_errors = view.metrics(lambda m: (m.get("db_error_rate") or 0) > 0)
    return Candidate(
        "application_error", f"{service} is returning HTTP 500 errors",
        f"{service} throws unhandled exceptions while serving requests and its dependencies look healthy, "
        "which suggests a defect or bad input in the application.",
        84, _unique(logs + metrics), db_errors,
    )


def _readiness(view: EvidenceView) -> Candidate | None:
    pods = [p for p in view.not_ready_running_pods() if p.service_name != "shop-db"]
    events = view.events("Unhealthy", "Readiness")
    if not pods and not events:
        return None
    service = (pods or events)[0].service_name
    logs = [e for e in view.logs_matching(r"readiness check failing") if e.service_name == service]
    restarted = view.recent_exit_pods()
    return Candidate(
        "readiness_failure", f"{service} is failing its readiness probe",
        f"{service} is running but reports that it is not ready, so traffic is withheld from it.",
        86 if pods else 45, _unique(pods + events + logs), [p for p in restarted if p.service_name == service],
    )


def _dependency(view: EvidenceView) -> Candidate | None:
    metrics = view.metrics(lambda m: (m.get("upstream_connection_rate") or 0) > 0 or (m.get("upstream_5xx_rate") or 0) > 0)
    if not metrics:
        return None
    service = metrics[0].service_name
    _, unhealthy = _dependent_healthy(view, service)
    logs = [e for e in view.logs_matching(r"connection to .* failed|returned HTTP 5") if e.service_name == service]
    if not unhealthy and not logs:
        return None
    return Candidate(
        "dependency_failure", f"An upstream of {service} is failing",
        f"{service} cannot get good responses from an upstream service; its errors are a symptom.",
        55, _unique(metrics + logs + unhealthy),
    )


def _kubernetes_only(view: EvidenceView) -> list[Candidate]:
    found = []
    pull = view.pods_with_status("ImagePullBackOff", "ErrImagePull") + view.events("ErrImagePull|ImagePull|Failed", "pull")
    if pull:
        found.append(Candidate("image_pull_failure", f"{pull[0].service_name} image cannot be pulled",
                               "The container never starts because its image cannot be downloaded.", 100, _unique(pull), decisive=True))
    scheduling = view.events("FailedScheduling")
    if scheduling:
        found.append(Candidate("scheduling_failure", f"{scheduling[0].service_name} cannot be scheduled",
                               "No node can currently accept this pod.", 100, _unique(scheduling), decisive=True))
    rollout = [d for d in view.of_type("deployment_status")
               if any(c.get("reason") == "ProgressDeadlineExceeded" for c in d.extra.get("conditions", []))]
    if rollout:
        found.append(Candidate("rollout_failure", f"{rollout[0].service_name} rollout stalled",
                               "The new version did not become ready before the rollout deadline.", 90, rollout))
    return found


RULES = (_memory, _invalid_config, _app_crash, _terminated, _database, _host_pressure, _cpu, _packet_loss, _latency,
         _application_error, _readiness, _dependency)


def run_rules(evidence: list[IncidentEvidence], detected_at: datetime) -> list[Candidate]:
    view = EvidenceView(evidence, detected_at)
    candidates = [c for c in (rule(view) for rule in RULES) if c is not None]
    candidates.extend(_kubernetes_only(view))
    candidates = [c for c in candidates if c.weight >= MIN_WEIGHT]
    return sorted(candidates, key=lambda c: (-(c.weight - 10 * len(c.conflicting)), c.cause))


def support_level(supporting: list, conflicting: list, decisive: bool = False) -> str:
    """Calculated from evidence, never from model output. Not a probability.

    Strong means either a direct statement of the cause, or independent sources agreeing.
    Anything contradicted can't be strong."""
    sources = {item.source for item in supporting}
    if not conflicting and (decisive and supporting or len(sources) >= 2):
        return "strong"
    if len(sources) >= 2 or (len(supporting) >= 1 and not conflicting):
        return "moderate"
    return "weak"
