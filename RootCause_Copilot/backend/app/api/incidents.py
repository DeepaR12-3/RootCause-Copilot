"""Incidents, evidence and diagnoses."""
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_

from app.api.deps import DB, Engineer, Viewer
from app.collectors.evidence import EvidenceCollector
from app.collectors.registry import get_gateway, get_metrics, get_traces
from app.core.responses import ok
from app.diagnosis.taxonomy import CAUSES
from app.llm.prompts import cause_description
from app.models import DiagnosisResult, Incident, IncidentEvidence, RemediationAction
from app.rag.service import ingest_document, related_section
from app.remediation.service import audit
from app.schemas import DiagnoseRequest, IncidentCreate

logger = logging.getLogger(__name__)
router = APIRouter(tags=["incidents"])


def incident_dict(incident: Incident) -> dict:
    return {
        "id": incident.id, "title": incident.title, "type": incident.type, "severity": incident.severity,
        "status": incident.status, "service_name": incident.service_name,
        "affected_services": incident.affected_services, "signals": incident.signals,
        "detected_at": incident.detected_at, "last_seen_at": incident.last_seen_at,
        "resolved_at": incident.resolved_at, "evidence_collected_at": incident.evidence_collected_at,
        "validated_for_kb": incident.validated_for_kb,
    }


def evidence_dict(item: IncidentEvidence) -> dict:
    return {
        "id": item.id, "incident_id": item.incident_id, "source": item.source, "evidence_type": item.evidence_type,
        "service_name": item.service_name, "observed_at": item.observed_at, "severity": item.severity,
        "description": item.description, "content": item.content, "metadata": item.extra,
    }


def action_dict(action: RemediationAction) -> dict:
    return {
        "id": action.id, "incident_id": action.incident_id, "hypothesis_id": action.hypothesis_id,
        "action_type": action.action_type, "target": action.target, "parameters": action.parameters,
        "risk": action.risk, "explanation": action.explanation, "status": action.status,
        "approved_at": action.approved_at, "executed_at": action.executed_at, "result": action.result,
    }


def _related_guide_section(db, diagnosis: DiagnosisResult) -> dict | None:
    """Worked out when an analysis is opened, so saved analyses get one without changing stored rows.
    A cause only the model suggested gets none: a guide beside it would look like support for it."""
    retrieved = (diagnosis.validator_report or {}).get("retrieved")
    ranked = sorted(diagnosis.hypotheses, key=lambda h: h.rank)
    if not retrieved or not ranked or ranked[0].origin == "llm":
        return None
    try:
        return related_section(db, cause_description(ranked[0].cause_category), retrieved)
    except Exception as exc:
        logger.warning("Could not choose a related guide section: %s", exc)
        return None


def diagnosis_dict(diagnosis: DiagnosisResult, full: bool = True, db=None) -> dict:
    data = {
        "id": diagnosis.id, "incident_id": diagnosis.incident_id, "mode": diagnosis.mode, "status": diagnosis.status,
        "model_name": diagnosis.model_name, "prompt_version": diagnosis.prompt_version,
        "undetermined": diagnosis.undetermined, "summary": diagnosis.summary, "llm_status": diagnosis.llm_status,
        "duration_ms": diagnosis.duration_ms, "created_at": diagnosis.created_at, "finished_at": diagnosis.finished_at,
        "error": diagnosis.error,
    }
    if not full:
        return data
    hypotheses = []
    for hypothesis in sorted(diagnosis.hypotheses, key=lambda h: h.rank):
        hypotheses.append(
            {
                "id": hypothesis.id, "rank": hypothesis.rank, "cause_category": hypothesis.cause_category,
                "cause_label": CAUSES.get(hypothesis.cause_category), "title": hypothesis.title,
                "explanation": hypothesis.explanation, "support_level": hypothesis.support_level, "origin": hypothesis.origin,
                "supporting_evidence": [evidence_dict(c.evidence) for c in hypothesis.citations if c.relation == "supports" and c.evidence],
                "conflicting_evidence": [evidence_dict(c.evidence) for c in hypothesis.citations if c.relation == "conflicts" and c.evidence],
                "documents": [
                    {"chunk_id": c.chunk.id, "title": c.chunk.document.title, "source": c.chunk.document.source, "heading": c.chunk.heading, "text": c.chunk.text}
                    for c in hypothesis.citations if c.relation == "references" and c.chunk
                ],
                "actions": [action_dict(a) for a in hypothesis.actions],
            }
        )
    related = _related_guide_section(db, diagnosis) if db is not None else None
    return {**data, "facts": diagnosis.facts, "inferences": diagnosis.inferences, "hypotheses": hypotheses, "validator_report": diagnosis.validator_report, "related_guide_section": related}


def _get_incident(db, incident_id: uuid.UUID) -> Incident:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(404, "Incident not found")
    return incident


@router.get("/incidents")
def list_incidents(
    _: Viewer,
    db: DB,
    status: Annotated[str | None, Query(pattern="^(open|resolved)$")] = None,
    severity: Annotated[str | None, Query(pattern="^(info|warning|critical)$")] = None,
    service: str | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    query = db.query(Incident)
    if status:
        query = query.filter(Incident.status == status)
    if severity:
        query = query.filter(Incident.severity == severity)
    if service:
        query = query.filter(Incident.service_name == service)
    if q:
        query = query.filter(or_(Incident.title.ilike(f"%{q}%"), Incident.service_name.ilike(f"%{q}%")))
    total = query.count()
    rows = query.order_by(Incident.detected_at.desc()).offset(offset).limit(limit).all()
    return ok({"total": total, "items": [incident_dict(i) for i in rows]})


@router.post("/incidents", status_code=201)
def create_incident(body: IncidentCreate, user: Engineer, db: DB) -> dict:
    """Open an incident by hand, for something a person noticed and detection did not."""
    now = datetime.now(UTC)
    incident = Incident(
        service_name=body.service_name, title=body.title, severity=body.severity, type="manual",
        affected_services=[body.service_name], signals=[], detected_at=now, last_seen_at=now,
    )
    db.add(incident)
    db.flush()
    EvidenceCollector(get_gateway(), get_metrics(), get_traces()).collect(db, incident)
    db.add(DiagnosisResult(incident_id=incident.id, mode="rules", status="queued"))
    audit(db, user.username, "incident.created", str(incident.id), {"title": body.title})
    db.commit()
    return ok(incident_dict(incident))


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: uuid.UUID, _: Viewer, db: DB) -> dict:
    incident = _get_incident(db, incident_id)
    count = db.query(IncidentEvidence).filter(IncidentEvidence.incident_id == incident_id).count()
    latest = db.query(DiagnosisResult).filter(DiagnosisResult.incident_id == incident_id).order_by(DiagnosisResult.created_at.desc()).all()
    return ok({**incident_dict(incident), "evidence_count": count, "diagnoses": [diagnosis_dict(d, full=False) for d in latest]})


@router.post("/incidents/{incident_id}/resolve")
def resolve_incident(incident_id: uuid.UUID, user: Engineer, db: DB) -> dict:
    incident = _get_incident(db, incident_id)
    if incident.status != "resolved":
        incident.status, incident.resolved_at = "resolved", datetime.now(UTC)
        audit(db, user.username, "incident.resolved", str(incident.id))
        db.commit()
    return ok(incident_dict(incident))


@router.get("/incidents/{incident_id}/timeline")
def incident_timeline(incident_id: uuid.UUID, _: Viewer, db: DB) -> dict:
    """Everything that happened, in order: signals, events, evidence capture, analyses, actions."""
    incident = _get_incident(db, incident_id)
    entries = [{"time": incident.detected_at, "kind": "detected", "text": f"Incident detected: {incident.title}"}]
    for signal in incident.signals:
        entries.append({"time": signal.get("first_seen"), "kind": "signal", "text": signal.get("message")})
    events = db.query(IncidentEvidence).filter(IncidentEvidence.incident_id == incident_id, IncidentEvidence.evidence_type == "event").all()
    entries.extend({"time": e.observed_at, "kind": "event", "text": f"{e.service_name}: {e.description}"} for e in events)
    if incident.evidence_collected_at:
        entries.append({"time": incident.evidence_collected_at, "kind": "evidence", "text": "Evidence frozen"})
    for diagnosis in incident.diagnoses:
        if diagnosis.finished_at:
            entries.append({"time": diagnosis.finished_at, "kind": "diagnosis", "text": f"{diagnosis.mode} analysis finished: {diagnosis.status}"})
    for action in db.query(RemediationAction).filter(RemediationAction.incident_id == incident_id, RemediationAction.status != "proposed").all():
        entries.append({"time": action.executed_at or action.approved_at or action.created_at, "kind": "action", "text": f"{action.action_type} on {action.target}: {action.status}"})
    if incident.resolved_at:
        entries.append({"time": incident.resolved_at, "kind": "resolved", "text": "Incident resolved"})
    entries.sort(key=lambda e: e["time"].isoformat() if isinstance(e["time"], datetime) else str(e["time"]))
    return ok(entries)


@router.get("/evidence")
def search_evidence(
    _: Viewer,
    db: DB,
    incident_id: uuid.UUID | None = None,
    source: str | None = None,
    service: str | None = None,
    severity: str | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    query = db.query(IncidentEvidence)
    if incident_id:
        query = query.filter(IncidentEvidence.incident_id == incident_id)
    if source:
        query = query.filter(IncidentEvidence.source == source)
    if service:
        query = query.filter(IncidentEvidence.service_name == service)
    if severity:
        query = query.filter(IncidentEvidence.severity == severity)
    if q:
        query = query.filter(or_(IncidentEvidence.description.ilike(f"%{q}%"), IncidentEvidence.content.ilike(f"%{q}%")))
    return ok([evidence_dict(e) for e in query.order_by(IncidentEvidence.observed_at.desc()).limit(limit)])


@router.post("/incidents/{incident_id}/diagnose", status_code=202)
def request_diagnosis(incident_id: uuid.UUID, body: DiagnoseRequest, user: Engineer, db: DB) -> dict:
    incident = _get_incident(db, incident_id)
    if incident.evidence_collected_at is None:
        raise HTTPException(409, "Evidence has not been frozen yet")
    diagnosis = DiagnosisResult(incident_id=incident.id, mode=body.mode, status="queued")
    db.add(diagnosis)
    audit(db, user.username, "diagnosis.requested", str(incident.id), {"mode": body.mode})
    db.commit()
    return ok(diagnosis_dict(diagnosis, full=False))


@router.get("/diagnoses/{diagnosis_id}")
def get_diagnosis(diagnosis_id: uuid.UUID, _: Viewer, db: DB) -> dict:
    diagnosis = db.get(DiagnosisResult, diagnosis_id)
    if diagnosis is None:
        raise HTTPException(404, "Diagnosis not found")
    return ok(diagnosis_dict(diagnosis, db=db))


@router.post("/incidents/{incident_id}/add-to-knowledge", status_code=201)
def add_incident_to_knowledge(incident_id: uuid.UUID, user: Engineer, db: DB) -> dict:
    """After a person confirms a diagnosis, the incident becomes searchable knowledge."""
    incident = _get_incident(db, incident_id)
    if incident.status != "resolved":
        raise HTTPException(409, "Resolve the incident before adding it to the knowledge base")
    diagnosis = (
        db.query(DiagnosisResult)
        .filter(DiagnosisResult.incident_id == incident.id, DiagnosisResult.status == "done", DiagnosisResult.undetermined.is_(False))
        .order_by(DiagnosisResult.finished_at.desc())
        .first()
    )
    if diagnosis is None or not diagnosis.hypotheses:
        raise HTTPException(409, "This incident has no completed diagnosis")
    top = sorted(diagnosis.hypotheses, key=lambda h: h.rank)[0]
    facts = "\n".join(f"- {f['text']}" for f in diagnosis.facts[:8])
    text = (
        f"# Incident report: {incident.title}\n\n## Summary\nService {incident.service_name} had a {incident.severity} "
        f"incident detected at {incident.detected_at.isoformat()}.\n\n## Confirmed root cause\n{top.title}. {top.explanation}\n\n"
        f"## Observed facts\n{facts}\n"
    )
    document = ingest_document(db, f"Incident: {incident.title} ({incident.detected_at:%Y-%m-%d %H:%M})", f"incident:{incident.id}", "incident_report", "project-generated", text)
    incident.validated_for_kb = True
    audit(db, user.username, "knowledge.incident_added", str(incident.id))
    db.commit()
    return ok({"document_id": document.id, "status": document.status})
