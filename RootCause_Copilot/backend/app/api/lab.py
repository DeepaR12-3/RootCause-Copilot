"""Fault lab, evaluation results, and settings."""
import uuid
from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from app.api.deps import DB, Engineer, Viewer
from app.core.config import get_settings
from app.core.responses import ok
from app.diagnosis.pipeline import ANALYSIS_VERSIONS
from app.diagnosis.rules import RULES_VERSION
from app.models import DiagnosisResult, EvaluationRun, FaultInjectionRun
from app.remediation.service import audit
from app.schemas import BatchRequest, ReanalyseRequest, ThresholdsUpdate
from app.services.evaluation import summarise, sync_scores
from app.services.faultlab import SCENARIOS, LabBusy, lab
from app.services.settings_store import load_thresholds, save_thresholds

router = APIRouter(tags=["lab"])


@router.get("/faults/scenarios")
def scenarios(_: Viewer) -> dict:
    return ok([{"id": s.id, "label": s.label, "description": s.description, "target": s.target, "expected_cause": s.expected_cause} for s in SCENARIOS.values()])


@router.post("/faults/run", status_code=202)
def run_batch(body: BatchRequest, user: Engineer, db: DB) -> dict:
    try:
        batch_id = lab.start_batch(body.scenarios, body.repeats)
    except KeyError as exc:
        raise HTTPException(422, f"Unknown scenario: {exc}") from exc
    except LabBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    audit(db, user.username, "fault.batch_started", str(batch_id), {"scenarios": body.scenarios, "repeats": body.repeats})
    db.commit()
    return ok({"batch_id": batch_id})


@router.post("/faults/stop")
def stop(user: Engineer, db: DB) -> dict:
    lab.stop()
    audit(db, user.username, "fault.stop_requested", None)
    db.commit()
    return ok({"stopping": True})


@router.get("/faults/status")
def status(_: Viewer) -> dict:
    return ok(lab.status())


@router.get("/faults/runs")
def runs(_: Viewer, db: DB, limit: int = 100) -> dict:
    rows = db.query(FaultInjectionRun).order_by(FaultInjectionRun.injected_at.desc()).limit(min(limit, 500))
    return ok(
        [
            {
                "id": r.id, "batch_id": r.batch_id, "scenario": r.scenario, "runtime": r.runtime, "target_service": r.target_service,
                "expected_cause": r.expected_cause, "status": r.status, "injected_at": r.injected_at, "cleared_at": r.cleared_at,
                "detected_at": r.detected_at, "incident_id": r.incident_id, "notes": r.notes,
                "detection_delay_s": (r.detected_at - r.injected_at).total_seconds() if r.detected_at else None,
            }
            for r in rows
        ]
    )


@router.get("/evaluation/summary")
def evaluation_summary(_: Viewer, db: DB, batch_id: uuid.UUID | None = None) -> dict:
    sync_scores(db)
    db.commit()
    return ok(summarise(db, batch_id))


@router.get("/evaluation/results")
def evaluation_results(_: Viewer, db: DB, limit: int = 200) -> dict:
    sync_scores(db)
    db.commit()
    rows = (
        db.query(EvaluationRun, FaultInjectionRun.scenario)
        .join(FaultInjectionRun, EvaluationRun.fault_run_id == FaultInjectionRun.id)
        .order_by(EvaluationRun.created_at.desc())
        .limit(min(limit, 1000))
    )
    return ok(
        [
            {
                "id": e.id, "scenario": scenario, "mode": e.mode, "model": e.model_name, "expected_cause": e.expected_cause,
                "predicted_causes": e.predicted_causes, "top1_correct": e.top1_correct, "top3_correct": e.top3_correct,
                "evidence_relevance": e.evidence_relevance, "detection_delay_s": e.detection_delay_s, "diagnosis_time_s": e.diagnosis_time_s,
            }
            for e, scenario in rows
        ]
    )


@router.post("/evaluation/reanalyse", status_code=202)
def reanalyse(body: ReanalyseRequest, user: Engineer, db: DB) -> dict:
    """Run the slower modes over saved evidence. No fault is injected again."""
    query = db.query(FaultInjectionRun).filter(FaultInjectionRun.incident_id.isnot(None), FaultInjectionRun.expected_cause.isnot(None))
    if body.batch_id:
        query = query.filter(FaultInjectionRun.batch_id == uuid.UUID(body.batch_id))
    if body.scenarios:
        query = query.filter(FaultInjectionRun.scenario.in_(body.scenarios))
    per_scenario: dict[str, int] = {}
    queued = 0
    for run in query.order_by(FaultInjectionRun.injected_at).all():
        if per_scenario.get(run.scenario, 0) >= body.limit_per_scenario:
            continue
        per_scenario[run.scenario] = per_scenario.get(run.scenario, 0) + 1
        for mode in body.modes:
            # Each rule version or model is a separate result, so old and new can be compared.
            model = RULES_VERSION if mode == "rules" else body.model or get_settings().ollama_model
            version = ANALYSIS_VERSIONS[mode]
            existing = db.query(DiagnosisResult).filter(
                DiagnosisResult.incident_id == run.incident_id, DiagnosisResult.mode == mode, DiagnosisResult.model_name == model,
                DiagnosisResult.prompt_version.is_not_distinct_from(version), DiagnosisResult.status.in_(("queued", "running", "done")),
            ).first()
            if not existing:
                db.add(DiagnosisResult(incident_id=run.incident_id, mode=mode, model_name=model, prompt_version=version, status="queued"))
                queued += 1
    audit(db, user.username, "evaluation.reanalyse", None, {"modes": body.modes, "queued": queued})
    db.commit()
    return ok({"queued": queued})


@router.get("/settings/thresholds")
def get_thresholds(_: Viewer, db: DB) -> dict:
    return ok(asdict(load_thresholds(db)))


@router.put("/settings/thresholds")
def put_thresholds(body: ThresholdsUpdate, user: Engineer, db: DB) -> dict:
    values = body.model_dump(exclude_none=True)
    saved = save_thresholds(db, values)
    audit(db, user.username, "settings.thresholds_updated", None, values)
    db.commit()
    return ok(asdict(saved))
