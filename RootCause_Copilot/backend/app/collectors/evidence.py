"""Evidence collection: freeze what the system looked like when an incident was detected."""
import json
import logging
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.collectors.base import TOPOLOGY, dependencies_of
from app.core.responses import UpstreamUnavailable
from app.models import Incident, IncidentEvidence

logger = logging.getLogger(__name__)

# Only what happened around this incident counts. Older events, exits and logs belong to
# earlier failures and would otherwise be mistaken for the current cause.
WINDOW = timedelta(minutes=2)
MAX_LOG_LINES = 12
ERROR_WORDS = ("ERROR", "CRITICAL", "Traceback", "Error:", "WARNING")


def scope_services(incident: Incident) -> list[str]:
    """The incident's services plus everything they depend on."""
    services = {incident.service_name, *incident.affected_services}
    for service in list(services):
        services |= dependencies_of(service)
    return sorted(services)


def _line_time(line: str) -> datetime | None:
    try:
        return _parse_time(json.loads(line).get("ts"))
    except (json.JSONDecodeError, AttributeError):
        return None


def interesting_log_lines(text: str, since: datetime | None = None) -> list[str]:
    lines = [line for line in text.splitlines() if line.strip()]
    errors = [line for line in lines if any(word in line for word in ERROR_WORDS)]
    if since:
        # Lines with no timestamp (tracebacks) are kept; the caller already chose a recent container.
        errors = [line for line in errors if (_line_time(line) or since) >= since]
    # Repeated lines add nothing: keep the most recent copy of each.
    seen, unique = set(), []
    for line in reversed(errors):
        key = _log_key(line)
        if key not in seen:
            seen.add(key)
            unique.append(line)
    return list(reversed(unique))[-MAX_LOG_LINES:]


def _log_key(line: str) -> str:
    try:
        return json.loads(line).get("message", line)
    except (json.JSONDecodeError, AttributeError):
        return line


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


class EvidenceCollector:
    def __init__(self, gateway, metrics, traces) -> None:
        self.gateway, self.metrics, self.traces = gateway, metrics, traces

    def collect(self, db: Session, incident: Incident) -> list[IncidentEvidence]:
        """Collect from every source. A failing source becomes evidence of that gap, not a crash."""
        services = scope_services(incident)
        items: list[IncidentEvidence] = []

        def add(source, evidence_type, service, description, content="", severity="info", extra=None, at=None):
            items.append(
                IncidentEvidence(
                    incident_id=incident.id,
                    source=source,
                    evidence_type=evidence_type,
                    service_name=service,
                    description=description[:2000],
                    content=content[:4000],
                    severity=severity,
                    extra=extra or {},
                    observed_at=at or datetime.now(UTC),
                )
            )

        for label, step in (
            ("cluster state", lambda: self._cluster(services, incident, add)),
            ("logs", lambda: self._logs(services, incident, add)),
            ("metrics", lambda: self._metrics(services, add)),
            ("traces", lambda: self._traces(services, incident, add)),
        ):
            try:
                step()
            except UpstreamUnavailable as exc:
                logger.warning("Evidence source failed: %s: %s", label, exc)
                add("collector", "source_unavailable", incident.service_name, f"Could not read {label}: {exc}", severity="warning")

        self._topology(services, add)
        self._history(db, incident, add)
        db.add_all(items)
        incident.evidence_collected_at = datetime.now(UTC)
        db.flush()
        return items

    def _cluster(self, services, incident, add) -> None:
        since = incident.detected_at - WINDOW
        for pod in self.gateway.pods():
            if pod.service not in services:
                continue
            problem = not pod.ready or pod.status not in ("Running",)
            # A restart count never resets, and a last exit may be from an old, unrelated failure.
            # Only an exit inside the window says anything about this incident.
            finished = _parse_time(pod.last_exit.get("finished_at")) if pod.last_exit else None
            recent_exit = bool(finished and finished >= since)
            exit_text = ""
            if recent_exit:
                exit_text = (
                    f"; last exit: code {pod.last_exit.get('exit_code')}, "
                    f"reason {pod.last_exit.get('reason')}, at {pod.last_exit.get('finished_at')}"
                )
            add(
                "kubernetes",
                "pod_status",
                pod.service,
                f"Pod {pod.name}: status {pod.status}, ready={pod.ready}, restarts={pod.restart_count}{exit_text}",
                severity="warning" if problem or recent_exit else "info",
                extra=pod.to_dict(),
            )
        for deployment in self.gateway.deployments():
            if deployment.name not in services:
                continue
            add(
                "kubernetes",
                "deployment_status",
                deployment.name,
                f"Deployment {deployment.name}: {deployment.ready_replicas}/{deployment.replicas} replicas ready",
                severity="warning" if deployment.ready_replicas < deployment.replicas else "info",
                extra=deployment.to_dict(),
            )
        since = incident.detected_at - WINDOW
        for event in self.gateway.events():
            stamp = _parse_time(event.time)
            if event.service not in services or (stamp and stamp < since):
                continue
            add(
                "kubernetes",
                "event",
                event.service,
                f"{event.reason}: {event.message}",
                severity="warning" if event.type == "Warning" else "info",
                extra=event.to_dict(),
                at=stamp,
            )

    def _logs(self, services, incident, add) -> None:
        since = incident.detected_at - WINDOW
        recently_exited = {
            pod.service
            for pod in self.gateway.pods()
            if pod.last_exit and (_parse_time(pod.last_exit.get("finished_at")) or since) > since
        }
        for service in services:
            if service not in TOPOLOGY or service == "shop-db":
                continue
            for previous in (False, True):
                if previous and service not in recently_exited:
                    continue
                lines = interesting_log_lines(self.gateway.logs(service, previous=previous, tail=400), since)
                if not lines:
                    continue
                label = "previous container" if previous else "current container"
                add(
                    "logs",
                    "error_logs",
                    service,
                    f"{len(lines)} distinct warning/error log lines from {service} ({label})",
                    content="\n".join(lines),
                    severity="warning",
                    extra={"previous": previous},
                )

    def _metrics(self, services, add) -> None:
        snapshot = self.metrics.snapshot()
        for service in services:
            metric = snapshot.get(service)
            if metric is None:
                continue
            values = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in metric.to_dict().items() if v is not None}
            values.pop("service", None)
            add(
                "prometheus",
                "metric_snapshot",
                service,
                f"Metrics for {service}: " + ", ".join(f"{k}={v}" for k, v in values.items()),
                severity="info",
                extra=values,
            )

    def _traces(self, services, incident, add) -> None:
        end = time.time()
        start = end - 180
        for service in services:
            if service not in TOPOLOGY or service == "shop-db":
                continue
            traces = self.traces.traces(service, start, end, limit=100)
            failed = [t for t in traces if t.error]
            slowest = max(traces, key=lambda t: t.duration_ms, default=None)
            if not traces:
                continue
            failing_spans = sorted({s["name"] + " @ " + str(s.get("service")) for t in failed for s in t.spans if s.get("error")})
            add(
                "traces",
                "trace_summary",
                service,
                f"Traces through {service}: {len(traces)} recent, {len(failed)} failed, "
                f"slowest {slowest.duration_ms:.0f} ms ({slowest.root})",
                content="\n".join(failing_spans[:10]),
                severity="warning" if failed else "info",
                extra={
                    "total": len(traces),
                    "failed": len(failed),
                    "slowest_ms": slowest.duration_ms,
                    "sample_trace_id": (failed[0] if failed else slowest).trace_id,
                },
            )

    @staticmethod
    def _topology(services, add) -> None:
        for service in services:
            deps = TOPOLOGY.get(service, [])
            add(
                "topology",
                "dependencies",
                service,
                f"{service} depends on: {', '.join(deps) if deps else 'nothing'}",
                extra={"depends_on": deps},
            )

    @staticmethod
    def _history(db: Session, incident: Incident, add) -> None:
        previous = (
            db.query(Incident)
            .filter(Incident.status == "resolved", Incident.service_name == incident.service_name, Incident.id != incident.id)
            .order_by(Incident.detected_at.desc())
            .limit(3)
            .all()
        )
        for past in previous:
            add(
                "history",
                "previous_incident",
                past.service_name,
                f"Previous incident on {past.service_name}: {past.title} at {past.detected_at.isoformat()}",
                extra={"incident_id": str(past.id), "type": past.type},
                at=past.detected_at,
            )
