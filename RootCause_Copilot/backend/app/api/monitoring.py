"""Read-only views of the runtime: cluster, metrics, logs, traces, overall status."""
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, text

from app.api.deps import DB, Viewer
from app.collectors.base import TOPOLOGY
from app.collectors.metrics import CHARTS
from app.collectors.registry import get_gateway, get_metrics, get_traces
from app.core.config import get_settings
from app.core.responses import UpstreamUnavailable, ok
from app.llm.client import OllamaClient
from app.models import DiagnosisResult, Incident, KnowledgeDocument
from app.rag.service import get_store
from app.services.runtime_state import state

router = APIRouter(tags=["monitoring"])


@router.get("/cluster/overview")
def cluster_overview(_: Viewer) -> dict:
    gateway = get_gateway()
    pods = gateway.pods()
    try:
        metrics = {k: v.to_dict() for k, v in get_metrics().snapshot().items()}
        metrics_error = None
    except UpstreamUnavailable as exc:
        metrics, metrics_error = {}, str(exc)
    return ok(
        {
            "runtime": gateway.runtime,
            "nodes": [n.to_dict() for n in gateway.nodes()],
            "namespaces": gateway.namespaces(),
            "pods": [p.to_dict() for p in pods],
            "deployments": [d.to_dict() for d in gateway.deployments()],
            "metrics": metrics,
            "metrics_error": metrics_error,
            "topology": TOPOLOGY,
            "healthy_pods": sum(1 for p in pods if p.ready),
            "total_pods": len(pods),
        }
    )


@router.get("/cluster/events")
def cluster_events(_: Viewer, service: str | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> dict:
    events = get_gateway().events()
    if service:
        events = [e for e in events if e.service == service]
    return ok([e.to_dict() for e in reversed(events[-limit:])])


@router.get("/metrics/services")
def service_metrics(_: Viewer) -> dict:
    return ok({k: v.to_dict() for k, v in get_metrics().snapshot().items()})


@router.get("/metrics/chart")
def metric_chart(
    _: Viewer,
    name: Literal["request_rate", "error_ratio", "latency_p95", "cpu_percent", "memory_mb"],
    minutes: Annotated[int, Query(ge=1, le=360)] = 15,
) -> dict:
    step = max(15, minutes * 60 // 120)
    return ok({"name": name, "query": CHARTS[name], "points": get_metrics().chart(name, minutes, step)})


@router.get("/logs/{service}")
def service_logs(
    service: str,
    _: Viewer,
    previous: bool = False,
    tail: Annotated[int, Query(ge=1, le=2000)] = 200,
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> dict:
    if service not in TOPOLOGY and service != "traffic-generator":
        raise HTTPException(404, "Unknown service")
    lines = [line for line in get_gateway().logs(service, previous=previous, tail=tail).splitlines() if line.strip()]
    if search:
        lines = [line for line in lines if search.lower() in line.lower()]
    return ok({"service": service, "previous": previous, "lines": lines})


@router.get("/traces")
def list_traces(
    _: Viewer,
    service: str | None = None,
    minutes: Annotated[int, Query(ge=1, le=360)] = 15,
    errors_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    end = time.time()
    traces = get_traces().traces(service, end - minutes * 60, end, limit=limit * 4 if errors_only else limit)
    if errors_only:
        traces = [t for t in traces if t.error][:limit]
    return ok([{k: v for k, v in t.to_dict().items() if k != "spans"} | {"span_count": len(t.spans)} for t in traces])


@router.get("/traces/{trace_id}")
def get_trace(trace_id: str, _: Viewer) -> dict:
    end = time.time()
    for trace in get_traces().traces(None, end - 6 * 3600, end, limit=5000):
        if trace.trace_id == trace_id:
            return ok(trace.to_dict())
    raise HTTPException(404, "Trace not found (it may have aged out)")


@router.get("/system/status")
def system_status(_: Viewer, db: DB) -> dict:
    settings = get_settings()
    db_ok = db.execute(text("SELECT 1")).scalar() == 1
    gateway = get_gateway()
    try:
        vectors = get_store().count()
    except Exception:
        vectors = None
    return ok(
        {
            "runtime": settings.runtime,
            "kube_context": settings.kube_context if settings.runtime == "kubernetes" else None,
            "components": {
                "database": db_ok,
                "runtime": gateway.is_available(),
                "prometheus": get_metrics().is_available(),
                "traces": get_traces().is_available(),
            },
            "llm": OllamaClient().status(),
            "detection": {"enabled": settings.detection_enabled, "interval_seconds": settings.detection_interval_seconds, "last_poll": state.last_poll, "paused_for_analysis": state.analysis_active},
            "knowledge": {"vectors": vectors, "documents": db.query(KnowledgeDocument).count()},
        }
    )


@router.get("/stats/overview")
def overview_stats(_: Viewer, db: DB) -> dict:
    now = datetime.now(UTC)
    open_rows = db.query(Incident.severity, func.count()).filter(Incident.status == "open").group_by(Incident.severity).all()
    resolved = (
        db.query(Incident.detected_at, Incident.resolved_at)
        .filter(Incident.status == "resolved", Incident.resolved_at.isnot(None), Incident.detected_at >= now - timedelta(days=7))
        .all()
    )
    durations = [(r - d).total_seconds() for d, r in resolved]
    trend_since = now - timedelta(days=7)
    trend_rows = (
        db.query(func.date_trunc("day", Incident.detected_at).label("day"), Incident.severity, func.count())
        .filter(Incident.detected_at >= trend_since)
        .group_by("day", Incident.severity)
        .order_by("day")
        .all()
    )
    trend: dict[str, dict] = {}
    for day, severity, count in trend_rows:
        trend.setdefault(day.date().isoformat(), {"day": day.date().isoformat()})[severity] = count
    type_rows = db.query(Incident.type, func.count()).filter(Incident.detected_at >= trend_since).group_by(Incident.type).order_by(func.count().desc()).all()
    return ok(
        {
            "open_by_severity": dict(open_rows),
            "open_total": sum(count for _, count in open_rows),
            "resolved_7d": len(resolved),
            "mean_time_to_resolve_seconds": round(sum(durations) / len(durations), 1) if durations else None,
            "trend": list(trend.values()),
            "by_type": [{"type": t, "count": c} for t, c in type_rows],
            "queued_analyses": db.query(DiagnosisResult).filter(DiagnosisResult.status.in_(("queued", "running"))).count(),
        }
    )
