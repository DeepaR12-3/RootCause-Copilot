"""Audit stored experiments: per-run diagnosis, incidents outside any experiment, and data consistency.
Read-only. Prints the audit and saves it to reports/evaluations/experiment-audit.json.

  python scripts/audit_experiments.py [batch_id]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.session import SessionLocal  # noqa: E402
from app.models import DiagnosisResult, FaultInjectionRun, Incident, IncidentEvidence  # noqa: E402

batch = sys.argv[1] if len(sys.argv) > 1 else None
audit = {"runs": [], "incidents_outside_experiments": []}

with SessionLocal() as db:
    query = db.query(FaultInjectionRun).order_by(FaultInjectionRun.injected_at)
    if batch:
        query = query.filter(FaultInjectionRun.batch_id == batch)
    runs = query.all()
    linked = {run.incident_id for run in db.query(FaultInjectionRun).all() if run.incident_id}
    for run in runs:
        row = {
            "batch": str(run.batch_id)[:8],
            "scenario": run.scenario,
            "runtime": run.runtime,
            "status": run.status,
            "expected": run.expected_cause,
            "injected_at": run.injected_at.isoformat(),
            "cleared_at": run.cleared_at.isoformat() if run.cleared_at else None,
            "detection_delay_s": round((run.detected_at - run.injected_at).total_seconds(), 1) if run.detected_at else None,
            "notes": run.notes,
        }
        if run.incident_id:
            incident = db.get(Incident, run.incident_id)
            diagnosis = db.query(DiagnosisResult).filter_by(incident_id=incident.id, mode="rules").order_by(DiagnosisResult.created_at).first()
            ranked = sorted(diagnosis.hypotheses, key=lambda h: h.rank) if diagnosis else []
            causes = [h.cause_category for h in ranked]
            row |= {
                "incident": incident.title,
                "incident_status": incident.status,
                "incident_duration_s": round((incident.resolved_at - incident.detected_at).total_seconds()) if incident.resolved_at else None,
                "signals": sorted({f"{s['type']}@{s['service']}" for s in incident.signals}),
                "evidence_items": db.query(IncidentEvidence).filter_by(incident_id=incident.id).count(),
                "evidence_sources": sorted({e.source for e in incident.evidence}),
                "diagnosis_status": diagnosis.status if diagnosis else None,
                "predicted": causes,
                "support": [h.support_level for h in ranked],
                "citations_top": len(ranked[0].citations) if ranked else 0,
                "top1_correct": bool(causes) and causes[0] == run.expected_cause,
                "top3_correct": run.expected_cause in causes[:3],
            }
        audit["runs"].append(row)

    for incident in db.query(Incident).order_by(Incident.detected_at).all():
        if incident.id not in linked:
            diagnosis = db.query(DiagnosisResult).filter_by(incident_id=incident.id, mode="rules").first()
            audit["incidents_outside_experiments"].append(
                {
                    "title": incident.title,
                    "status": incident.status,
                    "detected_at": incident.detected_at.isoformat(),
                    "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
                    "signals": [f"{s['type']}@{s['service']} {s['message']}" for s in incident.signals],
                    "predicted": [h.cause_category for h in sorted(diagnosis.hypotheses, key=lambda h: h.rank)] if diagnosis else [],
                }
            )

    audit["diagnosis_counts"] = {}
    for diagnosis in db.query(DiagnosisResult).all():
        key = f"{diagnosis.mode}:{diagnosis.status}"
        audit["diagnosis_counts"][key] = audit["diagnosis_counts"].get(key, 0) + 1

folder = ROOT / "reports" / "evaluations"
folder.mkdir(parents=True, exist_ok=True)
(folder / "experiment-audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
print(json.dumps(audit, indent=1))
